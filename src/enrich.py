"""Step 3: write an AI description, title and component tags for each ticket and ticketless change to paths.ai
(out/ai-data.jsonl): one JSON line per change, {"id": ticket ID or "commit:<sha>", "desc", "title", "tags", "calls" (LLM
requests sent for it), "retries" (those that failed and were sent again), ...}, appended as
each change finishes. The file is emptied when the step starts, so every run asks the LLM about every change again (the
llm-cache-proxy in front of the LLM answers repeated prompts); it never survives a re-run. paths.changes is only read;
render.py merges both into the page.

The prompt of a change is built from its commits only (paths.raw, written by fetch):
  - every distinct commit message (subject and body) of the change, in commit order, with the ticket IDs removed
    (dedup.ticketPatterns); a ticket's prompt holds the commits of every change naming it; truncated to llm.maxTextChars
  - the ticket's title from the issue tracker, when paths.trackerCache has one (fetch loads it)
Then it calls an OpenAI-compatible chat completions endpoint (llm.baseUrl, key in the env variable named by llm.apiKeyEnv)
three times: the description (llm.systemPrompt), the title (llm.titleSystemPrompt) and the tags (llm.tagsSystemPrompt,
1 to llm.maxTags names from llm.changeTags), all with the same prompt. A change without a tracker title (every ticketless
change, and a ticket the tracker did not return) has only commit messages: its description uses llm.commitOnlySystemPrompt
and its title and tags prompts end with llm.commitOnlyRule, so the LLM adds no causes, benefits or upgrade advice.
A change without commit messages is skipped.

Usage:
  python src/enrich.py   # every ticket and ticketless change of the changelog
  options: --model M, --base-url U, --workers N (parallel, default llm.workers, else 5),
           --temperature T (default llm.temperature, else 0.4), --max-tokens N (output tokens per reply, default llm.maxTokens, else 2048)
"""
import argparse, concurrent.futures, datetime, email.utils, threading, json, os, re, sys, time, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (config, path, load_doc, load_raw, valid_text, ticketless, setting, VERBOSE,
                    DEFAULT_TEMPERATURE, DEFAULT_MAX_TOKENS)
from changes import Tickets
from tracker import load_titles

CFG = config()
LLM = CFG.get("llm") or {}  # render imports this module: a config without an llm block still renders

TEMPERATURE = setting(LLM.get("temperature"), "temperature", float, 0, 2, DEFAULT_TEMPERATURE)
MAX_TOKENS = setting(LLM.get("maxTokens"), "maxTokens", int, 1, 1_000_000, DEFAULT_MAX_TOKENS)  # output tokens of one reply
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high")


def reasoning_effort(value):
    """llm.reasoningEffort: None when missing or null (the field is not sent), else one of REASONING_EFFORTS."""
    if value is None:
        return None
    if value not in REASONING_EFFORTS:
        raise SystemExit(f"llm.reasoningEffort must be one of {', '.join(REASONING_EFFORTS)}, got {value!r}")
    return value


REASONING_EFFORT = reasoning_effort(LLM.get("reasoningEffort"))  # sent as reasoning_effort; "none" turns reasoning off

SYSTEM = LLM.get("systemPrompt") or ""
COMMIT_SYSTEM = LLM.get("commitOnlySystemPrompt") or SYSTEM  # description of a change known only from its commit messages
COMMIT_RULE = LLM.get("commitOnlyRule") or ""  # added to the title and tags prompts of such a change
MAX_TEXT = LLM.get("maxTextChars", 4000)


def without_tickets(text, tickets):
    """A commit message with its ticket IDs removed: "fix(PTX-1): save" -> "fix: save", "PTX-1 - save" -> "save".
    Only the lines that named a ticket are tidied (a list of IDs with its separators, empty brackets, doubled spaces,
    leading separators); a line left empty, or holding only a reference word ("Refs", "Closes"), is dropped."""
    out = []
    for ln in text.split("\n"):
        new = tickets.sub("\x00", ln)
        if new != ln:
            new = re.sub(r"\b[A-Za-z]+-\x00", "\x00", new)  # a prefix the pattern only looks behind: "CU-" of "CU-869fmwng2"
            new = re.sub(r"\x00(?:\s*(?:[,;/&+|]|and)\s*\x00)*", "", new)
            new = re.sub(r"\(\s*\)|\[\s*\]", "", new)
            new = re.sub(r"[ \t]{2,}", " ", new)
            new = re.sub(r"^[\s:;,|/\-]+", "", new).rstrip(" -,;|/")
            new = re.sub(r"\s+:", ":", new)
            if not new.strip() or re.fullmatch(r"(?:refs?|references?|closes?|fix(?:es)?|resolves?|related(?: to)?|see|tickets?|issues?)\s*:?",
                                               new.strip(), re.I):
                continue
        out.append(new)
    return "\n".join(out).strip()


def messages(shas, commits, tickets):
    """The commit messages of the given commits (paths.raw "commits"), in the given order, without hash, date or ticket
    IDs, each distinct message once: a backport or a rebase (new sha, same message) leaves the prompt unchanged."""
    seen = []
    for h in shas:
        c = commits.get(h)
        if not c:
            continue
        m = without_tickets((c["s"] + ("\n" + c["b"] if c.get("b") else "")).strip(), tickets)
        if m and m not in seen:
            seen.append(m)
    s = "\n---\n".join(seen)
    return s[:MAX_TEXT] + ("\n... [truncated]" if len(s) > MAX_TEXT else "")


def prompt(inp):
    """The user prompt of every call: the ticket's tracker title when known, then the commit messages."""
    p = [f"Ticket title: {inp['title']}"] if inp.get("title") else []
    if inp.get("messages"):
        p.append("Commit messages:\n" + inp["messages"])
    return "\n\n".join(p)


LOCK = threading.Lock()  # guards the output file and the counters: workers append to it


# Titles follow one pattern, "<Keyword> <Module>: <what changed>", the keyword taken from llm.titleKeywords
TITLE_KEYWORDS = LLM.get("titleKeywords") or {"Add": "a new capability", "Fix": "a bug fix"}
TITLE_SYSTEM = (LLM.get("titleSystemPrompt") or (
    "You write the title of one release-note entry for a digital banking platform. "
    "Use the pattern '<Keyword> <Module>: <what changed>', the keyword being one of:\n{keywords}\n"
    "Reply with the title only, on one line. No ticket IDs, no quotes, no trailing period, no markdown.")).replace(
    "{keywords}", "\n".join(f"  - {k}: {v}" for k, v in TITLE_KEYWORDS.items()))
TITLE_MAX = LLM.get("titleMaxChars", 100)
TITLE_RE = re.compile(r"^(?:" + "|".join(map(re.escape, TITLE_KEYWORDS)) + r") [^:]{2,40}: \S")
MAX_WAIT = 60  # longest wait in seconds between two tries of an LLM call, unless the server asks for more (Retry-After)
MAX_RETRY_AFTER = 3600  # a longer Retry-After is cut to this: another key or model behind the endpoint may be free before
STOP = threading.Event()  # set on Ctrl+C: ends the waits of the LLM calls being retried
CALLS = threading.local()  # per worker: the requests complete() sent ("sent") and how many of them failed ("failed")


def title_ok(t):
    """The title follows '<Keyword> <Module>: <what changed>' with a keyword from llm.titleKeywords."""
    return bool(TITLE_RE.match(t or ""))


try:
    TICKETS = Tickets(CFG["dedup"].get("ticketPatterns"))
except (KeyError, ValueError):  # no ticket patterns: titles keep every word
    TICKETS = None


def clean_title(s):
    s = (s or "").strip().splitlines()[0].strip() if (s or "").strip() else ""
    s = s.strip("\"'`*# ").strip()
    s = re.sub(r"^(title\s*:\s*)", "", s, flags=re.I).strip().strip("\"'`*").strip()
    if TICKETS:  # only real ticket IDs (dedup.ticketPatterns): SHA-256 or UTF-8 stay
        s = re.sub(r"\s*\(?(?:[A-Za-z]+-)?\x00\)?:?\s*", " ", TICKETS.sub("\x00", s)).strip()
    return s.rstrip(".").strip()


def with_rule(system, inp):
    """A title or tags system prompt, with llm.commitOnlyRule added for a change known only from its commit messages."""
    return system + "\n" + COMMIT_RULE if COMMIT_RULE and not inp.get("title") else system


def short_title(inp, model, base):
    """-> (title, model): asks once more when the first is over llm.titleMaxChars or does not follow the pattern."""
    user, system = prompt(inp), with_rule(TITLE_SYSTEM, inp)
    t, m = complete(user, model, base, system)
    t = clean_title(t)
    issues = ([f"it is too long ({len(t)} characters, at most {TITLE_MAX})"] if len(t) > TITLE_MAX else []) + \
             ([f"it does not follow '<Keyword> <Module>: <what changed>' with one of: {', '.join(TITLE_KEYWORDS)}"]
              if not title_ok(t) else [])
    if issues:
        t2, m2 = complete(user + f"\n\nYour previous title was: {t}\nRewrite it: " + "; ".join(issues) + ".",
                          model, base, system)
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
# title, commit messages and merge request titles. llm.tags: false turns them off (no tag calls, no chips on the page).
def configured_tags(llm):
    """-> llm.changeTags, or {} when llm.tags is false (default true)."""
    return (llm.get("changeTags") or {}) if llm.get("tags", True) else {}


TAGS = configured_tags(LLM)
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


def change_tags(inp, model, base):
    """-> (tags, model): asks once more when the reply names none of llm.changeTags; [] when the second does not either."""
    user, system = prompt(inp), with_rule(TAGS_SYSTEM, inp)
    t, m = complete(user, model, base, system)
    tags = parse_tags(t)
    if not tags:
        t, m = complete(user + f"\n\nYour previous answer was: {t}\nIt names none of the listed components. "
                        "Reply with names from the list only, separated by commas.", model, base, system)
        tags = parse_tags(t)
    return tags, m


def retry_after(value):
    """Seconds a Retry-After header asks for (a number or an HTTP date), at most MAX_RETRY_AFTER; 0 when missing, past or unreadable."""
    try:
        s = int(value)
    except (TypeError, ValueError):
        try:
            s = int(email.utils.parsedate_to_datetime(value).timestamp() - time.time()) + 1
        except (TypeError, ValueError, OverflowError, OSError):
            return 0
    return min(max(s, 0), MAX_RETRY_AFTER)


def endpoint(base):
    """llm.baseUrl with its ${VAR} / ${VAR:-default} replaced and a scheme; stops when a variable is unset."""
    base = re.sub(r"\$\{(\w+)(?::-([^}]*))?\}", lambda m: os.environ.get(m.group(1)) or (m.group(2) or ""), base)
    if "://" not in base: base = "http://" + base
    if "${" in base or base.startswith("http://:"): raise SystemExit(f"llm.baseUrl has an unset variable: {base}")
    return base.rstrip("/")


def complete(user, model, base, system=SYSTEM):
    """-> (reply, model used). Any failure (rate limit or other HTTP error, network, bad or invalid reply) is retried until
    the call succeeds, with no limit: only Ctrl+C or killing the run ends it."""
    key = os.environ.get(LLM.get("apiKeyEnv") or "LLM_API_KEY", "")
    body = json.dumps(dict(model=model, temperature=TEMPERATURE, max_tokens=MAX_TOKENS,
                           **({"reasoning_effort": REASONING_EFFORT} if REASONING_EFFORT else {}),
                           messages=[dict(role="system", content=system), dict(role="user", content=user)])).encode()
    req = urllib.request.Request(endpoint(base) + "/chat/completions", data=body, method="POST",
                                 headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})})
    attempt = 0
    while True:
        attempt += 1
        wait = min(5 * attempt, MAX_WAIT)
        CALLS.sent = getattr(CALLS, "sent", 0) + 1
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                res = json.load(r)
            text, used = res["choices"][0]["message"]["content"].strip(), res.get("model", model)
            if valid_text(text):
                return text, used
            err = f"invalid reply from {used}: {text[:80]!r}"  # e.g. a safety classifier's {"User Safety": "safe", ...}
        except urllib.error.HTTPError as e:
            wait = retry_after(e.headers.get("Retry-After")) or wait
            try:
                err = f"HTTP {e.code} {e.read().decode(errors='replace')[:200]}"
            except Exception:  # the connection dropped while the error was read
                err = f"HTTP {e.code}"
        except Exception as e:  # network error, timeout, reply cut off or malformed
            err = f"{type(e).__name__}: {e}"
        CALLS.failed = getattr(CALLS, "failed", 0) + 1
        if VERBOSE: print(f"  {err}; retry {attempt} in {wait}s", flush=True)
        if STOP.wait(wait):
            raise SystemExit("stopped")


def work(data, raw, titles, tickets):
    """{key: {id, ti, title, messages, commits}} for every ticket and ticketless change of the changelog.
    key: the ticket ID (the commits of every change naming it), else "commit:<first sha>" (every commit of the change)."""
    full = {h[:10]: h for h in raw.get("commits") or {}}
    shas = {}
    for e in data["entries"]:
        for k in e["k"]:
            shas.setdefault(k, []).extend(c for c in e["c"] if c not in shas.get(k, []))
    out = {}
    for r in data["releases"]:
        for t in r["tickets"]:
            out.setdefault(t["id"], dict(id=t["id"], ti=t["ti"], title=titles.get(t["id"]), commits=shas.get(t["id"], [])))
    for cid, e in ticketless(data).items():
        out[cid] = dict(id=cid, ti=e["ti"], title=None, commits=list(e["c"]))
    for w in out.values():
        w["messages"] = messages([full.get(c, c) for c in w["commits"]], raw.get("commits") or {}, tickets)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=LLM.get("model"))
    ap.add_argument("--base-url", default=LLM.get("baseUrl"))
    ap.add_argument("--workers", type=int, default=LLM.get("workers", 5), help="parallel LLM calls (default llm.workers, else 5)")
    ap.add_argument("--temperature", type=float, help=f"sampling temperature (default llm.temperature, else {DEFAULT_TEMPERATURE})")
    ap.add_argument("--max-tokens", type=int, help=f"output tokens per reply (default llm.maxTokens, else {DEFAULT_MAX_TOKENS})")
    a = ap.parse_args()
    global TEMPERATURE, MAX_TOKENS
    TEMPERATURE = setting(a.temperature, "temperature", float, 0, 2, TEMPERATURE)
    MAX_TOKENS = setting(a.max_tokens, "maxTokens", int, 1, 1_000_000, MAX_TOKENS)
    if not a.model:
        sys.exit("No model set: put one in config.json llm.model or pass --model")

    data = load_doc(CFG)
    if "releases" not in data:
        sys.exit(f"no releases in {os.path.relpath(path(CFG, 'changes'))}: run process first")
    raw = load_raw(CFG)
    if "commits" not in raw:
        sys.exit(f"no commits in {os.path.relpath(path(CFG, 'raw'))}: run fetch first")
    try:
        tickets = Tickets(CFG["dedup"].get("ticketPatterns"))
    except ValueError as e:
        sys.exit(str(e))
    changes = work(data, raw, load_titles(CFG), tickets)
    want_tags = bool(TAGS)
    todo = list(changes.values())
    out_path = path(CFG, "ai")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out = open(out_path, "w", encoding="utf-8")  # emptied: the results of a previous run never survive
    print(f"{len(todo)} change(s) to do: description, short title{', tags' if want_tags else ''} each; "
          f"written to {os.path.relpath(out_path)} (rebuilt on every run)", flush=True)

    print(f"parameters: model={a.model} base_url={a.base_url} temperature={TEMPERATURE} max_tokens={MAX_TOKENS} reasoning_effort={REASONING_EFFORT or 'not sent'} workers={a.workers} "
          f"retries=until success tags={want_tags}", flush=True)
    lock = LOCK
    done = dict(changes=0, desc=0, title=0, tags=0, failed=0, skipped=0, calls=0, retries=0)
    errors = []

    def progress():
        """Call with the lock held, once a change is finished (written or skipped, not failed)."""
        done["changes"] += 1
        print(f"{done['changes']}/{len(todo)}", flush=True)

    def write(i, rec):
        """Call with the lock held: appends the change's record (one JSON line) to paths.ai."""
        out.write(json.dumps(dict(id=i, **rec), ensure_ascii=False) + "\n")
        out.flush()

    def one(w):
        i = w["id"]
        if VERBOSE:
            with lock:
                print(f"{i}: {len(w['commits'])} commit(s)" + (", ticket title" if w["title"] else ", commit messages only")
                      + "; description + title" + (" + tags" if want_tags else ""), flush=True)
        if not w["messages"]:
            with lock:
                if VERBOSE: print(f"  {i}: no commit messages, skipped", flush=True)
                done["skipped"] += 1
                progress()
            return
        rec = {}
        CALLS.sent = CALLS.failed = 0

        def calls():
            """Call with the lock held: the LLM requests this change took, kept in its record (render sums them for the page)."""
            rec.update(calls=CALLS.sent, retries=CALLS.failed)
            done["calls"] += CALLS.sent; done["retries"] += CALLS.failed
        now = lambda: datetime.datetime.now().isoformat(timespec="seconds")
        try:
            desc, model = complete(prompt(w), a.model, a.base_url, SYSTEM if w["title"] else COMMIT_SYSTEM)
            rec.update(desc=desc, model=model, at=now(), inputs=dict(commits=len(w["commits"]), ticketTitle=bool(w["title"])))
            title, model = short_title(w, a.model, a.base_url)
            if title:
                rec.update(title=title, titleModel=model, titleAt=now())
            if want_tags:
                tags, model = change_tags(w, a.model, a.base_url)
                if tags:
                    rec.update(tags=tags, tagsModel=model, tagsAt=now())
                elif VERBOSE:
                    with lock: print(f"  {i}: the LLM named none of llm.changeTags; no tags written", flush=True)
        except BaseException as e:  # LLM failures are retried in complete(), so this is another error (e.g. llm.baseUrl) or Ctrl+C
            with lock:
                if VERBOSE: print(f"  {i}: failed: {e}", flush=True)
                done["failed"] += 1
                errors.append(f"{i}: {e}")
                if rec: calls(); write(i, rec)  # keep what was written before the failed call
            return
        with lock:
            calls()
            write(i, rec)
            done["desc"] += 1
            done["title"] += bool(rec.get("title"))
            done["tags"] += bool(rec.get("tags"))
            if VERBOSE: print(f"  {i}: {w['ti']!r}\n    -> {rec.get('title')!r} ({len(rec.get('title') or '')} chars)", flush=True)
            if VERBOSE and rec.get("tags"): print(f"  {i}: tags: {', '.join(rec['tags'])}", flush=True)
            progress()
        time.sleep(LLM.get("delaySeconds", 0))

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        jobs = [pool.submit(one, w) for w in todo]
        try:
            while concurrent.futures.wait(jobs, timeout=1).not_done: pass  # short waits: Windows ignores Ctrl+C during a long one
        except KeyboardInterrupt:
            STOP.set()
            pool.shutdown(wait=False, cancel_futures=True)
            raise
        for j in jobs: j.result()  # raises what a worker did not handle
    out.close()
    print(f"done: {done['desc']} description(s), {done['title']} title(s), {done['tags']} tag set(s) written, "
          f"{done['failed']} failed{f' (first: {errors[0]})' if errors else ''}, {done['skipped']} skipped; "
          f"{done['calls']} LLM request(s) sent, {done['retries']} of them failed and retried")


if __name__ == "__main__":
    main()
