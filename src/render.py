"""Step 4: generate the HTML page from paths.data and paths.aiCache, which it reads but never changes.

  paths.data (build sections) + paths.aiCache (LLM descriptions, short titles and tags)
      -> page data: the build sections, "ai" for the changelog's tickets, ticket titles replaced by the AI short titles
      -> paths.html (template with /*DATA*/null replaced by the page data; the "git" and "inputs" sections are left out)
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import config, path, log, capped, ai_coverage, load_doc, load_cache, valid_text
from enrich import title_issues, TITLE_MAX, TAGS

CFG = config()
doc = load_doc(CFG)
if "releases" not in doc:
    sys.exit(f"no releases in {CFG['paths']['data']}: run build first")
data = {k: doc[k] for k in ("meta", "releases", "entries", "review", "sources") if k in doc}
ai = load_cache(CFG)
log(f"changelog: {len(data['releases'])} releases, {len(data['entries'])} changes; AI descriptions on file: {len(ai)}")

ids = {t["id"] for r in data["releases"] for t in r["tickets"]}
# ticketless changes listed on the page (releases without tickets) carry AI tags under "commit:<sha>"
cids = {"commit:" + e["c"][0] for r in data["releases"] if not r["tickets"] for e in data["entries"]
        if e["v"] == r["v"] and not e["k"] and e["t"] in ("breaking", "feature", "fix", "improvement")}
# an invalid stored text (e.g. a safety-classifier verdict) is left out, as if the ticket had none;
# tags no longer in llm.changeTags are dropped
data["ai"] = {k: {f: [g for g in x if g in TAGS] if f == "tags" else x for f, x in v.items()
                  if f not in ("desc", "title") or valid_text(x)} for k, v in ai.items() if k in ids | cids}
# the configured tag list, in order: the page gives each tag its own color from its position
data.setdefault("meta", {})["tags"] = list(TAGS)
stale = sorted(k for k in set(ai) - ids - cids if not k.startswith("commit:"))
# AI short titles replace the ticket titles (llm.replaceTitles, default off: the page keeps the original titles and the hover card shows the AI one); the title they replace stays in "ti0"
n_title = 0
if CFG["llm"].get("replaceTitles", False):
    for r in data["releases"]:
        for t in r["tickets"]:
            new = (data["ai"].get(t["id"]) or {}).get("title")
            if new and new != t["ti"]:
                t["ti0"], t["ti"] = t["ti"], new; n_title += 1
log(f"AI short titles: {sum(1 for v in data['ai'].values() if v.get('title'))}/{len(ids)} tickets have one; "
    + (f"{n_title} ticket titles replaced" if CFG["llm"].get("replaceTitles", False) else "shown in the hover card only (llm.replaceTitles is false)"))

with open(path(CFG, "template"), encoding="utf-8") as f:
    tpl = f.read()
if "/*DATA*/null" not in tpl:
    sys.exit("template has no /*DATA*/null placeholder")
out = path(CFG, "html")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf-8") as f:
    f.write(tpl.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))
log(f"page data: {len(data['ai'])}/{len(ids)} tickets with an AI description"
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
    untagged = sorted(k for k in ids | cids if not (data["ai"].get(k) or {}).get("tags"))
    log(f"AI tags: {len(ids) - sum(k in ids for k in untagged)}/{len(ids)} tickets and "
        f"{len(cids) - sum(k in cids for k in untagged)}/{len(cids)} ticketless changes tagged"
        + ("; tag the rest: python changelog.py enrich && python changelog.py render" if untagged else ""))

bad = {k: title_issues(v["title"]) for k, v in sorted(data["ai"].items()) if v.get("title") and title_issues(v["title"])}
if bad:
    log(f"AI short titles to redo: {len(bad)} over llm.titleMaxChars ({TITLE_MAX}) or off the '<Keyword> <Module>: <what changed>' pattern")
    for k in capped(bad):
        log(f"  {k}: {', '.join(bad[k])}" if k in bad else f"  {k}")
    log("  redo them: python changelog.py enrich --force-titles " + " ".join(capped(bad, 15)) + " && python changelog.py render")
