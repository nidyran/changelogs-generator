"""Step 3: write an AI description and title for each ticket into the AI cache (paths.aiCache, default out/ai-data-cache.json),
keyed by ticket ID. It reads the releases and entries sections of paths.data but never changes them; render.py merges
both into the page. Changes already in the cache are not sent to the LLM again (unless forced).

For each ticket it gathers three inputs:
  - the GitLab merge request(s) whose title or description mention the ID (glab, run in the repo), cached in "inputs"
  - the full commit messages (subject and body) of the ticket's commits (git log, truncated to llm.maxTextChars), same
  - the ticket's name and description from the issue tracker (tracker.py, when tracker.api is set), cached in paths.trackerCache
Then it calls an OpenAI-compatible chat completions endpoint (llm.baseUrl in config.json, key in the env
variable named by llm.apiKeyEnv) and stores {desc, model, at, inputs} under cache[<ID>], plus the short title (title) and the
component tags (tags: 1 to llm.maxTags names from llm.changeTags). The ticketless changes the page lists (releases without
tickets) get tags only, under cache["commit:<sha>"].

Usage:
  python src/enrich.py                 # every ticket without a description, title or tags (and untagged ticketless changes)
  python src/enrich.py ABC-123 ...     # only these tickets
  options: --force (redo existing), --force-titles, --force-tags, --no-titles, --no-tags,
           --limit N, --dry-run (gather inputs and print the prompt, no LLM call),
           --refresh-inputs (ignore the input and tracker caches), --workers N (parallel, default llm.workers, else 5), --model M, --base-url U,
           --temperature T (default llm.temperature, else 0.2), --max-tokens N (output tokens per reply, default llm.maxTokens, else 2048)
"""
import argparse, concurrent.futures, datetime, threading, json, os, re, subprocess, sys, time, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import config, path, save, load_doc, load_cache, save_cache, cache_path, valid_text
from tracker import Tracker

CFG = config()
LLM = CFG["llm"]
REPO = CFG["repo"]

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


TEMPERATURE = setting(LLM.get("temperature"), "temperature", float, 0, 2, DEFAULT_TEMPERATURE)
MAX_TOKENS = setting(LLM.get("maxTokens"), "maxTokens", int, 1, 1_000_000, DEFAULT_MAX_TOKENS)  # output tokens of one reply

SYSTEM = LLM["systemPrompt"]
TRACKER_NAME = (CFG.get("tracker") or {}).get("name") or "Tracker"


def run(args, cwd=REPO, timeout=60):
    try:
        p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return ""
    return p.stdout if p.returncode == 0 else ""


def mentions(tid, text):
    """True when text names the ticket ID as a whole: PTFM-12 is not found in PTFM-123 or SPTFM-12."""
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(tid) + r"(?![A-Za-z0-9])", text) is not None


def merge_requests(tid):
    # --per-page 100 (GitLab's maximum): the default page of 30 would hide the matching MRs of a ticket named in many
    out = run([CFG["glab"], "mr", "list", "--all", "--per-page", "100", "--search", tid, "-F", "json"])
    try:
        mrs = json.loads(out or "[]")
    except json.JSONDecodeError:
        return []
    keep = [m for m in mrs if mentions(tid, (m.get("title") or "") + "\n" + (m.get("description") or "") + "\n" + (m.get("source_branch") or ""))]
    return [dict(iid=m["iid"], title=m.get("title", ""), state=m.get("state", ""), url=m.get("web_url", ""),
                 description=(m.get("description") or "")[:LLM["maxTextChars"]]) for m in keep[:5]]


def messages(commits):
    if not commits:
        return ""
    s = run(["git", "log", "--no-walk=unsorted", "--format=%h %cs %s%n%b%n---", *commits]).strip()
    return s[:LLM["maxTextChars"]] + ("\n... [truncated]" if len(s) > LLM["maxTextChars"] else "")


LOCK = threading.Lock()  # guards DOC: workers add to it, save() serializes it


def inputs(doc, tid, commits, refresh):
    """Cached inputs of a ticket from doc["inputs"], fetched (and stored there) when missing or refreshed."""
    with LOCK:
        data = None if refresh else (doc.get("inputs") or {}).get(tid)
    if not data or "messages" not in data:  # older caches held a diff and no messages
        data = dict(id=tid, mrs=[] if tid.startswith("commit:") else merge_requests(tid), commits=commits, messages=messages(commits))
        with LOCK:
            doc.setdefault("inputs", {})[tid] = data
    return data


def tracker_data(trk, tid):
    """(tracker data or None, error or None). A tracker that is unreachable or refuses the ticket gives no data:
    the LLM then writes the text from the merge requests and commit messages alone."""
    try:
        return trk.get(tid), None
    except (RuntimeError, SystemExit) as e:
        return None, e


def tracker_part(inp, desc=True):
    """The ticket as written in the issue tracker (tracker.py): its name, and its description unless desc is False."""
    t = inp.get("tracker")
    if not t:
        return []
    return [f"{TRACKER_NAME} ticket: {t['name']}" + (f"\n{t['desc'] or '(no description)'}" if desc else "")]


def prompt(ticket, inp):
    p = [f"Current one-line title: {ticket['ti']}", f"Type: {ticket['t']}", *tracker_part(inp)]
    for m in inp.get("mrs") or []:
        p.append(f"Merge request !{m['iid']} ({m['state']}): {m['title']}\n{m['description'] or '(no description)'}")
    if inp.get("messages"):
        p.append("Commit messages:\n" + inp["messages"])
    return "\n\n".join(p)


# Titles follow one pattern, "<Keyword> <Module>: <what changed>", the keyword taken from llm.titleKeywords
TITLE_KEYWORDS = LLM.get("titleKeywords") or {"Add": "a new capability", "Fix": "a bug fix"}
TITLE_SYSTEM = (LLM.get("titleSystemPrompt") or (
    "You write the title of one release-note entry for a digital banking platform. "
    "Use the pattern '<Keyword> <Module>: <what changed>', the keyword being one of:\n{keywords}\n"
    "Reply with the title only, on one line. No ticket IDs, no quotes, no trailing period, no markdown.")).replace(
    "{keywords}", "\n".join(f"  - {k}: {v}" for k, v in TITLE_KEYWORDS.items()))
TITLE_MAX = LLM.get("titleMaxChars", 100)
TITLE_RE = re.compile(r"^(?:" + "|".join(map(re.escape, TITLE_KEYWORDS)) + r") [^:]{2,40}: \S")
RETRIES = LLM.get("retries", 3)


def title_ok(t):
    """The title follows '<Keyword> <Module>: <what changed>' with a keyword from llm.titleKeywords."""
    return bool(TITLE_RE.match(t or ""))


def title_prompt(ticket, inp, desc):
    p = [f"Current title: {ticket['ti']}", f"Type: {ticket['t']}", *tracker_part(inp)]
    if inp.get("messages"): p.append("Commit messages:\n" + inp["messages"])
    p += [f"Merge request title: {m['title']}" for m in inp.get("mrs") or []]
    if desc: p.append("Description of the change:\n" + desc)
    return "\n\n".join(p)


def clean_title(s):
    s = (s or "").strip().splitlines()[0].strip() if (s or "").strip() else ""
    s = s.strip("\"'`*# ").strip()
    s = re.sub(r"^(title\s*:\s*)", "", s, flags=re.I).strip().strip("\"'`*").strip()
    s = re.sub(r"\s*\(?\b[A-Z][A-Z0-9]+-\d+\b\)?:?\s*", " ", s).strip()
    return s.rstrip(".").strip()


def short_title(ticket, inp, desc, model, base):
    """-> (title, model): asks once more when the first is over llm.titleMaxChars or does not follow the pattern."""
    user = title_prompt(ticket, inp, desc)
    t, m = complete(user, model, base, TITLE_SYSTEM)
    t = clean_title(t)
    issues = ([f"it is too long ({len(t)} characters, at most {TITLE_MAX})"] if len(t) > TITLE_MAX else []) + \
             ([f"it does not follow '<Keyword> <Module>: <what changed>' with one of: {', '.join(TITLE_KEYWORDS)}"]
              if not title_ok(t) else [])
    if issues:
        t2, m2 = complete(user + f"\n\nYour previous title was: {t}\nRewrite it: " + "; ".join(issues) + ".",
                          model, base, TITLE_SYSTEM)
        t, m = best_title([(t, m), (clean_title(t2), m2)])
    return t, m


def best_title(candidates):
    """-> the best (title, model) of the LLM answers: on the pattern first, then within llm.titleMaxChars, then (both over
    the limit) the shortest; an empty title is never picked over a non-empty one; on a tie the later answer (the rewrite) wins."""
    ranked = [(bool(t), title_ok(t), len(t) <= TITLE_MAX, 0 if len(t) <= TITLE_MAX else -len(t), n)
              for n, (t, _) in enumerate(candidates)]
    return candidates[max(ranked)[-1]]


def title_issues(t):
    """-> what is wrong with a stored short title: too long and/or not on the pattern ([] when fine)."""
    return ([f"{len(t)} chars"] if len(t) > TITLE_MAX else []) + ([] if title_ok(t) else ["off pattern"])


# Component tags: each change gets 1 to llm.maxTags tags from llm.changeTags (tag -> hint for the LLM), guessed from its
# title, commit messages and merge request titles
TAGS = LLM.get("changeTags") or {}
MAX_TAGS = LLM.get("maxTags", 3)
TAGS_SYSTEM = (LLM.get("tagsSystemPrompt") or (
    "Pick the platform components this change touches, most affected first, from:\n{tags}\n"
    "Reply with the names only, separated by commas, at most {max}. No other text.")).replace(
    "{tags}", "\n".join(f"  - {k}: {v}" for k, v in TAGS.items())).replace("{max}", str(MAX_TAGS))


def parse_tags(text):
    """-> the llm.changeTags named in an LLM reply, in the reply's order, at most llm.maxTags; any other word is ignored."""
    s = (text or "").lower()
    found = [(m.start(), k) for k in TAGS for m in [re.search(r"(?<![\w.])" + re.escape(k.lower()) + r"(?!\w)", s)] if m]
    return [k for _, k in sorted(found)][:MAX_TAGS]


def tags_prompt(ticket, inp):
    p = [f"Title: {ticket['ti']}", f"Type: {ticket['t']}", *tracker_part(inp)]
    if inp.get("messages"): p.append("Commit messages:\n" + inp["messages"])
    p += [f"Merge request title: {m['title']}" for m in inp.get("mrs") or []]
    return "\n\n".join(p)


def change_tags(ticket, inp, model, base):
    """-> (tags, model): asks once more when the reply names none of llm.changeTags; [] when the second does not either."""
    user = tags_prompt(ticket, inp)
    t, m = complete(user, model, base, TAGS_SYSTEM)
    tags = parse_tags(t)
    if not tags:
        t, m = complete(user + f"\n\nYour previous answer was: {t}\nIt names none of the listed components. "
                        "Reply with names from the list only, separated by commas.", model, base, TAGS_SYSTEM)
        tags = parse_tags(t)
    return tags, m


def complete(user, model, base, system=SYSTEM):
    key = os.environ.get(LLM["apiKeyEnv"], "")
    body = json.dumps(dict(model=model, temperature=TEMPERATURE, max_tokens=MAX_TOKENS,
                           messages=[dict(role="system", content=system), dict(role="user", content=user)])).encode()
    base = re.sub(r"\$\{(\w+)(?::-([^}]*))?\}", lambda m: os.environ.get(m.group(1)) or (m.group(2) or ""), base)
    if "://" not in base: base = "http://" + base
    if "${" in base or base.startswith("http://:"): raise SystemExit(f"llm.baseUrl has an unset variable: {base}")
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=body, method="POST",
                                 headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})})
    err = ""
    for attempt in range(RETRIES + 1):  # every failure (HTTP error, network, bad or invalid reply) is retried llm.retries times
        wait = 5 * (attempt + 1)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                res = json.load(r)
            text, used = res["choices"][0]["message"]["content"].strip(), res.get("model", model)
            if valid_text(text):
                return text, used
            err = f"invalid reply from {used}: {text[:80]!r}"  # e.g. a safety classifier's {"User Safety": "safe", ...}
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code} {e.read().decode(errors='replace')[:200]}"
            wait = int(e.headers.get("Retry-After") or 0) or wait
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            err = f"{type(e).__name__}: {e}"
        if attempt < RETRIES:
            print(f"  {err}; retry {attempt + 1}/{RETRIES} in {wait}s", flush=True)
            time.sleep(wait)
    raise SystemExit(f"LLM call failed after {RETRIES} retries: {err}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--force", action="store_true", help="redo descriptions and titles")
    ap.add_argument("--force-titles", action="store_true", help="redo the short titles only")
    ap.add_argument("--no-titles", action="store_true", help="write no short titles")
    ap.add_argument("--force-tags", action="store_true", help="redo the component tags (llm.changeTags)")
    ap.add_argument("--no-tags", action="store_true", help="write no component tags")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--refresh-inputs", action="store_true")
    ap.add_argument("--model", default=LLM["model"])
    ap.add_argument("--base-url", default=LLM["baseUrl"])
    ap.add_argument("--workers", type=int, default=LLM.get("workers", 5), help="parallel LLM calls (default llm.workers, else 5)")
    ap.add_argument("--temperature", type=float, help=f"sampling temperature (default llm.temperature, else {DEFAULT_TEMPERATURE})")
    ap.add_argument("--max-tokens", type=int, help=f"output tokens per reply (default llm.maxTokens, else {DEFAULT_MAX_TOKENS})")
    a = ap.parse_args()
    global TEMPERATURE, MAX_TOKENS
    TEMPERATURE = setting(a.temperature, "temperature", float, 0, 2, TEMPERATURE)
    MAX_TOKENS = setting(a.max_tokens, "maxTokens", int, 1, 1_000_000, MAX_TOKENS)
    if not a.dry_run and not a.model:
        sys.exit("No model set: put one in config.json llm.model or pass --model")

    data = load_doc(CFG)
    if "releases" not in data:
        sys.exit(f"no releases in {CFG['paths']['data']}: run build first")
    ap_ = path(CFG, "data")
    ai = load_cache(CFG)
    commits = {}
    for e in data["entries"]:
        for k in e["k"]:
            commits.setdefault(k, []).extend(c for c in e["c"] if c not in commits.get(k, []))
    tickets = {}
    for r in data["releases"]:
        for t in r["tickets"]:
            tickets.setdefault(t["id"], t)
    # the ticketless changes the page lists (a release without tickets shows its commits) get tags only, keyed "commit:<sha>"
    for r in data["releases"]:
        if r["tickets"]: continue
        for e in data["entries"]:
            if e["v"] == r["v"] and not e["k"] and e["t"] in ("breaking", "feature", "fix", "improvement"):
                cid = "commit:" + e["c"][0]
                tickets.setdefault(cid, dict(id=cid, ti=e["ti"], t=e["t"])); commits[cid] = [e["c"][0]]
    want_title, want_tags = not a.no_titles, not a.no_tags and bool(TAGS)
    ticket = lambda i: not i.startswith("commit:")
    need_desc = lambda i: ticket(i) and (a.force or not valid_text((ai.get(i) or {}).get("desc")))
    need_title = lambda i: ticket(i) and want_title and (a.force or a.force_titles or not valid_text((ai.get(i) or {}).get("title")))
    need_tags = lambda i: want_tags and (a.force or a.force_tags or not (ai.get(i) or {}).get("tags"))
    todo = [t for i, t in tickets.items() if (not a.ids or i in a.ids) and (need_desc(i) or need_title(i) or need_tags(i))]
    if a.limit: todo = todo[:a.limit]
    print(f"{len(todo)} change(s) to do: {sum(need_desc(t['id']) for t in todo)} description(s), "
          f"{sum(need_title(t['id']) for t in todo)} short title(s), {sum(need_tags(t['id']) for t in todo)} tag set(s); "
          f"{len(ai)} change(s) with AI text in {os.path.relpath(cache_path(CFG))}", flush=True)

    lock = LOCK
    trk = Tracker(CFG, a.refresh_inputs)
    done = dict(desc=0, title=0, tags=0, failed=0, skipped=0)

    def one(n, t):
        i = t["id"]
        inp = inputs(data, i, commits.get(i, []), a.refresh_inputs)
        trk_data, trk_err = tracker_data(trk, i)
        if trk_err:
            with lock: print(f"  {i}: no tracker data, written from MRs and commits: {trk_err}", flush=True)
        inp = dict(inp, tracker=trk_data)
        nd, nt, ng = need_desc(i), need_title(i), need_tags(i)
        with lock:
            print(f"[{n}/{len(todo)}] {i}: {len(inp['mrs'])} MR, {len(inp['commits'])} commit(s)"
                  + (f", {TRACKER_NAME} ticket" if inp["tracker"] else "") + "; "
                  + " + ".join(w for w, on in (("description", nd), ("title", nt), ("tags", ng)) if on), flush=True)
            if a.dry_run:
                if nd: print(prompt(t, inp)[:2000])
                if nt: print("--- title prompt" + (" (uses the description written first)" if nd else "") + ":\n"
                             + title_prompt(t, inp, None if nd else ai[i]["desc"])[:2000])
                if ng: print("--- tags prompt" + (" (uses the short title written first)" if nt else "") + ":\n"
                             + tags_prompt(dict(t, ti=(ai.get(i) or {}).get("title") or t["ti"]), inp)[:2000])
        if a.dry_run: return
        if not inp["mrs"] and not inp.get("messages") and not inp["tracker"]:
            with lock: print(f"  {i}: no inputs, skipped", flush=True); done["skipped"] += 1
            return
        rec = dict(ai.get(i) or {})
        try:
            if nd:
                desc, model = complete(prompt(t, inp), a.model, a.base_url)
                rec.update(desc=desc, model=model, at=datetime.datetime.now().isoformat(timespec="seconds"),
                           inputs=dict(mrs=[m["iid"] for m in inp["mrs"]], commits=len(inp["commits"])))
            if nt:
                title, model = short_title(t, inp, rec.get("desc"), a.model, a.base_url)
                if title:
                    rec.update(title=title, titleModel=model, titleAt=datetime.datetime.now().isoformat(timespec="seconds"))
            if ng:  # the short title, when there is one, names the module: a good hint for the component
                tags, model = change_tags(dict(t, ti=rec.get("title") or t["ti"]), inp, a.model, a.base_url)
                if tags:
                    rec.update(tags=tags, tagsModel=model, tagsAt=datetime.datetime.now().isoformat(timespec="seconds"))
                else:
                    with lock: print(f"  {i}: the LLM named none of llm.changeTags; no tags written", flush=True)
        except BaseException as e:  # complete() exits on a hard failure; keep the other workers going
            with lock: print(f"  {i}: failed: {e}", flush=True); done["failed"] += 1
            if rec != (ai.get(i) or {}):  # keep what was written before the failed call
                with lock: ai[i] = rec; save_cache(CFG, ai); save(ap_, data)
            return
        with lock:
            ai[i] = rec
            save_cache(CFG, ai); save(ap_, data)  # after each ticket, so a stopped run keeps its progress (AI text, inputs)
            done["desc"] += nd; done["title"] += bool(nt and rec.get("title")); done["tags"] += bool(ng and rec.get("tags"))
            if nt: print(f"  {i}: {t['ti']!r}\n    -> {rec.get('title')!r} ({len(rec.get('title') or '')} chars)", flush=True)
            if ng and rec.get("tags"): print(f"  {i}: tags: {', '.join(rec['tags'])}", flush=True)
        time.sleep(LLM["delaySeconds"])

    with concurrent.futures.ThreadPoolExecutor(max_workers=1 if a.dry_run else max(1, a.workers)) as pool:
        list(pool.map(lambda x: one(*x), enumerate(todo, 1)))
    with lock: save(ap_, data)  # inputs fetched for skipped, failed or dry-run tickets
    print(f"done: {done['desc']} description(s), {done['title']} title(s), {done['tags']} tag set(s) written, "
          f"{done['failed']} failed, {done['skipped']} skipped; {sum(1 for v in ai.values() if v.get('desc'))} described, "
          f"{sum(1 for v in ai.values() if v.get('title'))} titled, {sum(1 for v in ai.values() if v.get('tags'))} tagged in total")


if __name__ == "__main__":
    main()
