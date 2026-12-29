"""Shared helpers: project root, config, JSON I/O and progress logging."""
import json, re, tempfile, time
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_T0 = time.monotonic()


def log(*parts):
    """Progress line prefixed with the time elapsed in this step, flushed at once."""
    s = int(time.monotonic() - _T0)
    print(f"[{s // 60:02d}:{s % 60:02d}]", *parts, flush=True)


# chatty detail (one line per excluded commit, author alias or ticket) only with --verbose / CHANGELOG_VERBOSE=1
VERBOSE = os.environ.get("CHANGELOG_VERBOSE") == "1"


def detail(*parts):
    """log(), but only when verbose."""
    if VERBOSE:
        log(*parts)


def eta(n, total, t0):
    """'n/total (p%), ~Ns left' for a loop that started at monotonic time t0 and has done n of total."""
    left = (time.monotonic() - t0) / max(n, 1) * (total - n)
    return f"{n}/{total} ({100 * n // max(total, 1)}%)" + (f", ~{int(left)}s left" if n < total and left >= 2 else "")


def capped(items, n=10):
    """The first n items, then how many more were left out (all of them when verbose)."""
    items = list(items)
    return items if VERBOSE or len(items) <= n else items[:n] + [f"... {len(items) - n} more (--verbose lists all)"]


DEFAULT_TEMPERATURE, DEFAULT_MAX_TOKENS = 0.4, 2048
DEFAULT_SIMILARITY = 0.7  # dedup.similarity when the config has none: a flow that only passes its own settings needs no such key


def setting(value, name, kind, lo, hi, default, section="llm"):
    """llm.temperature / llm.maxTokens (or its command-line flag), dedup.similarity: the default when missing or null, else a number in [lo, hi]."""
    if value is None:
        return default
    try:
        if isinstance(value, bool) or (kind is int and isinstance(value, float) and not value.is_integer()):
            raise ValueError
        v = kind(value)
    except (TypeError, ValueError):
        v = None
    if v is None or not lo <= v <= hi:
        raise SystemExit(f"{section}.{name} must be a {'whole ' if kind is int else ''}number from {lo} to {hi}, got {value!r}")
    return v


def config_path():
    return os.path.abspath(os.environ.get("CHANGELOG_CONFIG") or os.path.join(ROOT, "config.json"))


def config():
    with open(config_path(), encoding="utf-8") as f:
        return json.load(f)


DEFAULT_PATHS = {"raw": "out/raw-data.json", "changes": "out/changes.json", "ai": "out/ai-data.jsonl",
                 "trackerCache": "out/tracker-data-cache.json"}


def path(cfg, key):
    """Paths in the config are relative to the config file's folder (or absolute); raw, changes, ai and trackerCache have defaults."""
    return os.path.join(os.path.dirname(config_path()), cfg["paths"].get(key) or DEFAULT_PATHS[key])


def load(p, default=None):
    if default is not None and not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save(p, data, indent=None):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    # a temp file of its own: parallel runs (Kestra executions of several projects) share the tracker cache, and a fixed
    # "<p>.tmp" let one run rename away the file another was still writing
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix=os.path.basename(p) + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)
    os.chmod(tmp, 0o644)  # mkstemp makes it owner-only; keep the mode open() gave before
    for attempt in range(10):  # Windows refuses the rename while another process (a reader, antivirus) has the file open
        try:
            os.replace(tmp, p); return
        except PermissionError:
            if attempt == 9: raise
            time.sleep(0.5)


def ticketless(data):
    """The ticketless changes the page lists, whatever their type or release: AI cache key "commit:<first sha>" -> entry."""
    versions = {r["v"] for r in data["releases"]}
    return {"commit:" + e["c"][0]: e for e in data["entries"] if not e["k"] and not versions.isdisjoint([e["v"], *e["a"]])}


def ai_coverage(releases, ai):
    """Which changelog tickets have an AI description: per release, the missing IDs in release order, unknown AI IDs."""
    ids, missing, per_release = set(), [], []
    for r in releases:
        miss = [t["id"] for t in r["tickets"] if not valid_text((ai.get(t["id"]) or {}).get("desc"))]
        ids.update(t["id"] for t in r["tickets"])
        missing += [i for i in miss if i not in missing]
        per_release.append((r["v"], len(r["tickets"]) - len(miss), len(r["tickets"])))
    return dict(total=len(ids), covered=len(ids) - len(missing), missing=missing,
                per_release=per_release, unknown=sorted(set(ai) - ids))


def kpis(data, ai):
    """The figures at the top of the page, from the process sections and the AI records (paths.ai, every record of the
    last enrich run): release tags, commits and changes listed, tickets, the share of listed commits linked to a ticket,
    the LLM requests enrich sent (None when no record carries the count: an older paths.ai, or no enrich run), the work
    not in any tag yet (changes and tickets only on unreleased lines, per unreleased version) and the noise process
    filtered out (meta.commits: distinct commits scanned and excluded by dedup.excludePatterns; None from an older process)."""
    versions = {r["v"] for r in data["releases"]}
    tagged = {r["v"] for r in data["releases"] if not r.get("un")}
    entries = [e for e in data["entries"] if not versions.isdisjoint([e["v"], *e.get("a", [])])]
    commits, linked = set(), set()
    for e in entries:
        commits.update(e["c"])
        if e["k"]:
            linked.update(e["c"])
    counted = [r for r in ai.values() if "calls" in r]
    return dict(tags=sum(1 for r in data["releases"] if not r.get("un")), lines=len({r["line"] for r in data["releases"]}),
                commits=len(commits), linked=len(linked), changes=len(entries),
                changesLinked=sum(1 for e in entries if e["k"]),
                tickets=len({t["id"] for r in data["releases"] for t in r["tickets"]}),
                llmCalls=sum(r["calls"] for r in counted) if counted else None,
                llmRetries=sum(r.get("retries", 0) for r in counted) if counted else None,
                llmChanges=len(counted), **unreleased(data, entries, tagged), **noise((data.get("meta") or {}).get("commits")))


def unreleased(data, entries, tagged):
    """Changes and tickets not shipped in any tag yet: on unreleased lines (develop snapshot, environment branches) only."""
    waiting = [e for e in entries if tagged.isdisjoint([e["v"], *e.get("a", [])])]
    shipped = {t["id"] for r in data["releases"] if r["v"] in tagged for t in r["tickets"]}
    return dict(unreleasedChanges=len(waiting),
                unreleasedTickets=len({t["id"] for r in data["releases"] if r["v"] not in tagged for t in r["tickets"]} - shipped),
                unreleasedLines=[[r["v"], sum(1 for e in waiting if r["v"] in (e["v"], *e.get("a", [])))]
                                 for r in data["releases"] if r["v"] not in tagged])


def noise(commits):
    """meta.commits ({scanned, excluded}: distinct commits) -> the page's noise figures; None when process did not count them."""
    commits = commits or {}
    return dict(scanned=commits.get("scanned"), excluded=commits.get("excluded"))


def newer_inputs(output, inputs):
    """Inputs modified after output (all existing inputs when output is missing); missing inputs are ignored."""
    have = [p for p in inputs if os.path.exists(p)]
    if not os.path.exists(output):
        return have
    t = os.path.getmtime(output)
    return [p for p in have if os.path.getmtime(p) > t]


# Three data files:
#   paths.raw (out/raw-data.json): what fetch read from git (ranges, commits, reachability); fetch rewrites it whole
#   paths.changes (out/changes.json): process -> meta, releases, entries, review, sources
#   paths.ai (out/ai-data.jsonl): enrich -> one JSON line per change, {"id": ticket ID or "commit:<sha>", "desc", "title",
#     "tags", ...}, appended as each change finishes; emptied when enrich starts, so it never survives a re-run
#     (the llm-cache-proxy caches the LLM replies); render merges it with paths.changes
def load_raw(cfg):
    return load(path(cfg, "raw"), {})


def load_doc(cfg):
    return load(path(cfg, "changes"), {})


def load_ai(cfg):
    """paths.ai -> {id: record}; a later line of the same id adds to (and overrides) the earlier one; an unreadable line
    (a run stopped while writing it) is skipped; {} when the file is missing."""
    ai = {}
    p = path(cfg, "ai")
    if not os.path.exists(p):
        return ai
    with open(p, encoding="utf-8") as f:
        for ln in f:
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            if isinstance(rec, dict) and rec.get("id"):
                ai.setdefault(rec.pop("id"), {}).update(rec)
    return ai


def update_doc(cfg, drop=(), **sections):
    """Replace the given top-level sections of the changes file, remove the dropped ones, keep the others; returns the
    whole document."""
    doc = load_doc(cfg)
    doc.update(sections)
    for k in drop:
        doc.pop(k, None)
    save(path(cfg, "changes"), doc)
    return doc


def valid_text(s):
    """An LLM description or title worth keeping: non-empty and not a JSON object, such as the verdict
    {"User Safety": "safe", "Response Safety": "safe"} a safety-classifier model returns instead of text."""
    s = (s or "").strip()
    if not s:
        return False
    if s.startswith("{"):
        try:
            return not isinstance(json.loads(s), dict)
        except ValueError:
            pass
    return '"User Safety"' not in s and '"Response Safety"' not in s


def vkey(v):
    """Sort key of a version or release tag: "4.3.4.23102025" -> [4, 3, 4, 23102025]."""
    return [int(x) for x in re.findall(r"\d+", v)]


def tag_masks(parents, tag_commits):
    """Which release tags (or branch heads) hold each commit in their history.
    parents: output of `git rev-list --topo-order --parents <tag commits>` (one "sha parent..." line per commit);
    tag_commits: the commit of each tag, in tag order. -> {sha: bit mask}, bit i set when tag i contains the commit.
    --topo-order lists every commit before its parents, so one pass hands each commit's mask down to its parents."""
    mask = {}
    for i, sha in enumerate(tag_commits):
        mask[sha] = mask.get(sha, 0) | 1 << i
    for line in parents.splitlines():
        sha, *ps = line.split()
        m = mask.get(sha, 0)
        if m:
            for p in ps:
                mask[p] = mask.get(p, 0) | m
    return mask


def spans(tags):
    """Release tags grouped by line (first two numbers) into "first – last" spans, in version order."""
    groups = {}
    for t in sorted(tags, key=vkey):
        groups.setdefault(".".join(t.lstrip("v").split(".")[:2]), []).append(t)
    return [g[0] if len(g) == 1 else f"{g[0]} – {g[-1]}" for g in groups.values()]


def lineage(git, frm, to, is_release, glob, excluded=lambda subject: False):
    """Where a release starts: `to` compared with the head before it, `frm`.
    git(*args) returns git's output (raises on failure); is_release(tag) keeps release tags only; excluded(subject)
    is true for commits matching config dedup.excludePatterns, which are not counted.
    -> sha/date of the fork point (merge-base), base = last release tag before the fork and after = commits from it,
       ahead = commits only in `to`, behind = commits of `frm` not in `to`, missing = releases of frm's line after the base
       and up to `frm` with commits not in `to`; None when the two have no common history."""
    try:
        sha = git("merge-base", frm, to).strip()
    except Exception:
        return None
    if not sha:
        return None
    left_out = lambda ref: [x for x in git("log", "--no-merges", "--format=%s", f"{to}..{ref}").splitlines() if not excluded(x)]
    try:
        desc = git("describe", "--tags", "--match", glob, "--exclude", "*-*", sha).strip()
    except Exception:
        desc = ""
    m = re.fullmatch(r"(.+)-(\d+)-g[0-9a-f]+", desc)
    base, after = (m.group(1), int(m.group(2))) if m else (desc or None, 0)
    line = frm.lstrip("v").split(".")[:2]
    tags = lambda *a: {t for t in git("tag", *a, "-l", glob).split() if is_release(t)}
    # releases of frm's line after the base and up to frm, ancestors of frm or not (e.g. 4.3.4 when 4.4.0 forked after 4.3.3),
    # with real commits outside to's history: a tag on a release commit that was never merged back is not reported
    older = {t for t in tags() if t.lstrip("v").split(".")[:2] == line and vkey(t) <= vkey(frm) and (not base or vkey(t) > vkey(base))}
    missing = [t for t in older - tags("--merged", to) if left_out(t)]
    return dict(sha=sha[:10], date=git("log", "-1", "--format=%cs", sha).strip(), base=base, after=after,
                ahead=int(git("rev-list", "--no-merges", "--count", f"{frm}..{to}").strip()), behind=len(left_out(frm)),
                missing=spans(missing))
