"""Step 4: generate the HTML page from paths.changes and paths.ai, which it reads but never changes.

  paths.changes (process sections) + paths.ai (enrich: LLM descriptions, short titles and tags, one JSON line per change)
      -> page data: the process sections, "ai" for the changelog's tickets and ticketless changes, their titles replaced by
         the AI short titles, an "other" type replaced by the type of the AI title's keyword (KEYWORD_TYPES), and
         meta.generated (when the page was built) and meta.kpis (release tags, commits, ticket link rate, LLM requests, unreleased work, noise:
         common.kpis) for the page header
      -> paths.html (template with /*DATA*/null replaced by the page data)
"""
import datetime, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import config, path, log, capped, ai_coverage, load_doc, load_ai, valid_text, ticketless, kpis
from enrich import title_issues, TITLE_MAX, TAGS

CFG = config()
doc = load_doc(CFG)
if "releases" not in doc:
    sys.exit(f"no releases in {os.path.relpath(path(CFG, 'changes'))}: run process first")
data = {k: doc[k] for k in ("meta", "releases", "entries", "review", "sources") if k in doc}
ai = load_ai(CFG)
log(f"changelog: {len(data['releases'])} releases, {len(data['entries'])} changes; AI results in {os.path.relpath(path(CFG, 'ai'))}: {len(ai)}")

ids = {t["id"] for r in data["releases"] for t in r["tickets"]}
# ticketless changes have their AI results under "commit:<sha>"
cids = ticketless(data)
count = lambda keys, f: sum(1 for k in keys if (data["ai"].get(k) or {}).get(f))
# an invalid stored text (e.g. a safety-classifier verdict) is left out, as if the ticket had none;
# tags no longer in llm.changeTags are dropped
data["ai"] = {k: {f: [g for g in x if g in TAGS] if f == "tags" else x for f, x in v.items()
                  if f not in ("desc", "title") or valid_text(x)} for k, v in ai.items() if k in ids or k in cids}
# the configured tag list, in order: the page gives each tag its own color from its position
data.setdefault("meta", {})["tags"] = list(TAGS)
stale = sorted(k for k in set(ai) - ids if not k.startswith("commit:"))
# AI short titles replace the titles of tickets and ticketless changes (llm.replaceTitles, default off: the page keeps the original titles and the hover card shows the AI one); the title they replace stays in "ti0"
n_title = 0
LLM = CFG.get("llm") or {}
if LLM.get("replaceTitles", False):
    for k, t in [(t["id"], t) for r in data["releases"] for t in r["tickets"]] + list(cids.items()):
        new = (data["ai"].get(k) or {}).get("title")
        if new and new != t["ti"]:
            t["ti0"], t["ti"] = t["ti"], new; n_title += 1
# a change typed "other" (a subject with no known prefix or first word) takes the type of its AI title's keyword
KEYWORD_TYPES = {"Add": "feature", "Fix": "fix", "Revert": "fix", "Improve": "improvement", "Speed up": "improvement",
                 "Secure": "improvement", "Upgrade": "improvement", "Configure": "improvement", "Migrate": "improvement",
                 "Refactor": "improvement", "Remove": "improvement", "Document": "chore", "Test": "chore", "Build": "chore"}


def keyword_type(title):
    """The type of an AI title's keyword ("Fix Login: ..." -> "fix"), else None."""
    return next((t for k, t in KEYWORD_TYPES.items() if (title or "").startswith(k + " ")), None)


n_type = 0
for k, x in [(t["id"], t) for r in data["releases"] for t in r["tickets"]] + list(cids.items()):
    t = keyword_type((data["ai"].get(k) or {}).get("title"))
    if x.get("t") == "other" and t:
        x["t"] = t; n_type += 1
for e in data["entries"]:  # a ticket's entries follow the ticket
    if e["t"] == "other" and e["k"]:
        t = keyword_type((data["ai"].get(e["k"][0]) or {}).get("title"))
        if t: e["t"] = t; n_type += 1
# release tag lists (process "tg"): the changes share few distinct lists (platform: 70 for 4017 changes, 1 MB written out),
# so the page holds each list once in meta.tagSets and each change its index "tgi"; the page script puts "tg" back
sets = {}
for e in data["entries"]:
    if "tg" in e:
        e["tgi"] = sets.setdefault(tuple(e.pop("tg")), len(sets))
if sets:
    data["meta"]["tagSets"] = [list(s) for s in sets]
    log(f"release tags: {len(sets)} distinct tag lists for {len(data['entries'])} changes")
# full histories (process "h", the masks of a change's commits), for the page's Compare: meta.headSets holds each distinct mask once,
# as the indexes of the releases whose history holds such a commit, and each change the indexes "hs" of its masks
heads = {}
for e in data["entries"]:
    if "h" in e:
        e["hs"] = [heads.setdefault(m, len(heads)) for m in e.pop("h")]
if heads:
    data["meta"]["headSets"] = [[i for i in range(len(data["releases"])) if int(m, 16) >> i & 1] for m in heads]
k = data["meta"]["kpis"] = kpis(data, ai)
pct = lambda a, b: f"{100 * a / b:.0f}%" if b else "n/a"
log(f"KPIs: {k['tags']} release tags on {k['lines']} lines, {k['commits']} commits in {k['changes']} changes, {k['tickets']} tickets; "
    f"{pct(k['linked'], k['commits'])} of commits ({k['linked']}/{k['commits']}) and {pct(k['changesLinked'], k['changes'])} of changes linked to a ticket; "
    + (f"{k['llmCalls']} LLM requests ({k['llmRetries']} retried) for {k['llmChanges']} changes" if k["llmCalls"] is not None
       else "LLM requests unknown (no count in the AI results: run enrich)")
    + f"; {k['unreleasedChanges']} changes ({k['unreleasedTickets']} tickets) not in any tag yet; "
    + (f"{pct(k['excluded'], k['scanned'])} of commits filtered as noise ({k['excluded']}/{k['scanned']})" if k["scanned"]
       else "noise unknown (no commit counts in the changes: run process)"))
data["meta"]["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
log(f"AI short titles: {count(ids, 'title')}/{len(ids)} tickets and {count(cids, 'title')}/{len(cids)} ticketless changes have one; "
    + (f"{n_title} titles replaced" if LLM.get("replaceTitles", False) else "shown in the hover card only (llm.replaceTitles is false)")
    + f"; {n_type} 'other' types set from the AI title keyword")

with open(path(CFG, "template"), encoding="utf-8") as f:
    tpl = f.read()
if "/*DATA*/null" not in tpl:
    sys.exit("template has no /*DATA*/null placeholder")
out = path(CFG, "html")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf-8") as f:
    f.write(tpl.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))
log(f"page data: {count(ids, 'desc')}/{len(ids)} tickets and {count(cids, 'desc')}/{len(cids)} ticketless changes with an AI description"
    + (f", {len(stale)} unknown IDs ignored" if stale else ""))
log(f"HTML: {CFG['paths']['html']} ({os.path.getsize(out) // 1024} KiB)")

cov = ai_coverage(data["releases"], ai)
log(f"AI coverage: {cov['covered']}/{cov['total']} tickets have a description, {len(cov['missing'])} missing")
for v, ok, n in cov["per_release"]:
    if ok < n:
        log(f"  {v}: {ok}/{n}")
if cov["missing"]:
    log("  missing: " + " ".join(capped(cov["missing"], 30))
        + "  (run: python changelog.py enrich)")

if TAGS:
    n, m = count(ids, "tags"), count(cids, "tags")
    log(f"AI tags: {n}/{len(ids)} tickets and {m}/{len(cids)} ticketless changes tagged"
        + ("; tag them: python changelog.py enrich && python changelog.py render" if n + m < len(ids) + len(cids) else ""))

bad = {k: title_issues(v["title"]) for k, v in sorted(data["ai"].items()) if v.get("title") and title_issues(v["title"])}
if bad:
    log(f"AI short titles to redo: {len(bad)} over llm.titleMaxChars ({TITLE_MAX}) or off the '<Keyword> <Module>: <what changed>' pattern")
    for k in capped(bad):
        log(f"  {k}: {', '.join(bad[k])}" if k in bad else f"  {k}")
    log("  redo them: python changelog.py enrich && python changelog.py render (enrich asks again about every change)")
