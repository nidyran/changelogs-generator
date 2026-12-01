"""Shared helpers: project root, config, JSON I/O and progress logging."""
import json, re, time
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


DEFAULT_TEMPERATURE, DEFAULT_MAX_TOKENS = 0.2, 2048


def setting(value, name, kind, lo, hi, default):
    """llm.temperature / llm.maxTokens (or its command-line flag): the default when missing or null, else a number in [lo, hi]."""
    if value is None:
        return default
    try:
        if isinstance(value, bool) or (kind is int and isinstance(value, float) and not value.is_integer()):
            raise ValueError
        v = kind(value)
    except (TypeError, ValueError):
        v = None
    if v is None or not lo <= v <= hi:
        raise SystemExit(f"llm.{name} must be a {'whole ' if kind is int else ''}number from {lo} to {hi}, got {value!r}")
    return v


def config_path():
    return os.path.abspath(os.environ.get("CHANGELOG_CONFIG") or os.path.join(ROOT, "config.json"))


def config():
    with open(config_path(), encoding="utf-8") as f:
        return json.load(f)


def path(cfg, key):
    """Paths in the config are relative to the config file's folder (or absolute)."""
    return os.path.join(os.path.dirname(config_path()), cfg["paths"][key])


def load(p, default=None):
    if default is not None and not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save(p, data, indent=None):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)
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


def newer_inputs(output, inputs):
    """Inputs modified after output (all existing inputs when output is missing); missing inputs are ignored."""
    have = [p for p in inputs if os.path.exists(p)]
    if not os.path.exists(output):
        return have
    t = os.path.getmtime(output)
    return [p for p in have if os.path.getmtime(p) > t]


# One data file (paths.data) holds every step's output, each under its own top-level keys:
#   extract -> git; build -> meta, releases, entries, review, sources; enrich -> inputs
# The AI results (description, short title, tags per change) live apart, in the AI cache (paths.aiCache): rebuilding or
# deleting the data file keeps them, and enrich asks the LLM only about changes the cache does not cover.
# A step updates only its keys and keeps the rest of the file.
def load_doc(cfg):
    return load(path(cfg, "data"), {})


def update_doc(cfg, **sections):
    """Replace the given top-level sections of the data file, keep the others; returns the whole document."""
    doc = load_doc(cfg)
    doc.update(sections)
    save(path(cfg, "data"), doc)
    return doc


def cache_path(cfg):
    """The AI results file: paths.aiCache, else out/ai-data-cache.json, relative to the config file's folder."""
    return os.path.join(os.path.dirname(config_path()), cfg["paths"].get("aiCache", "out/ai-data-cache.json"))


def load_cache(cfg):
    """AI results keyed by ticket ID (or "commit:<sha>"): {desc, title, tags, models, dates}; {} when there is no cache yet."""
    return load(cache_path(cfg), {})


def save_cache(cfg, ai):
    save(cache_path(cfg), ai)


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
