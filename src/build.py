"""Step 2: from the "git" section and optional issue-tracker release notes (a local file, never fetched), update the
meta, releases, entries, review and sources sections of paths.data. The "inputs" section written by enrich.py is
kept as it is; its AI results live in the AI cache (paths.aiCache), which build never touches.
"""
import functools, os, re, subprocess, sys
from collections import Counter, defaultdict, OrderedDict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import config, path, load, log, detail, load_doc, update_doc, lineage
from changes import excluder

CFG = config()
g = load_doc(CFG)["git"]
log(f"git: {len(g['entries'])} changes in {len(g['ranges'])} ranges ({CFG['paths']['data']})")
TRK = CFG.get("tracker") or {}
c = load(path(CFG, "trackerNotes"), {"tickets": [], "sources": []}) if CFG["paths"].get("trackerNotes") else {"tickets": [], "sources": []}
log(f"{TRK.get('name') or 'tracker'} release data: {len(c['tickets'])} tickets")  # optional; the tracker is only linked

ck = {t["id"]: t for t in c["tickets"]}
URL = lambda i: "" if not TRK.get("taskUrl") or i.startswith(tuple(TRK.get("exemptPrefixes") or ())) else TRK["taskUrl"].format(id=i)
TT = {"bug": "fix"}

# authors: git.json keys each author by lower-case email (people[key].names = every name written with it and its commit count)
AC = CFG.get("authors", {})
ALIAS = {k.strip().lower(): v.strip() for k, v in AC.get("aliases", {}).items() if (v or "").strip()}  # "" = still to fill in
VALID = re.compile(AC.get("validNameRegex", r"^[^\W\d_]+(?:['-][^\W\d_]+)*(?: [^\W\d_]+(?:['-][^\W\d_]+)*)+$"))
PEOPLE = g.get("people", {})
for e in g["entries"]:  # an older git.json stores names, not keys: treat each as a person of its own
    for k in e.get("authors") or ([e["author"]] if e.get("author") else []):
        PEOPLE.setdefault(k, dict(email="", names={k: 1}))

def resolve(key):
    """-> (display name, how): an alias of the email or of a name, else the most used valid name of that email."""
    names = PEOPLE[key]["names"]
    ordered = sorted(names, key=lambda n: -names[n])
    for k in [key, *(n.lower() for n in ordered)]:
        if k in ALIAS: return ALIAS[k], "alias"
    ok = [n for n in ordered if VALID.match(n)]
    return (ok[0], "name") if ok else (ordered[0], "invalid")

RES = {k: resolve(k) for k in PEOPLE}
weight = Counter()
for k, (n, _) in RES.items(): weight[n] += sum(PEOPLE[k]["names"].values())
same = {}  # names differing only in case are one person: keep the most used spelling
for n in sorted(weight, key=lambda n: -weight[n]): same.setdefault(n.casefold(), n)
DISP = {k: same[n.casefold()] for k, (n, _) in RES.items()}

log(f"authors: {len(PEOPLE)} emails -> {len(set(DISP.values()))} people ({len(ALIAS)} aliases in config authors.aliases)")
for k in sorted(PEOPLE, key=lambda k: DISP[k].casefold()):
    for raw, cnt in sorted(PEOPLE[k]["names"].items(), key=lambda x: -x[1]):
        if raw != DISP[k]:
            how = "alias" if RES[k][1] == "alias" else "same email" if RES[k][0] == DISP[k] else "same name, other case"
            detail(f"  {raw!r:<34} -> {DISP[k]!r} ({how}, {cnt} commits)")
bad = [(k, raw, cnt) for k in PEOPLE if RES[k][1] == "invalid" for raw, cnt in PEOPLE[k]["names"].items()]
if bad:
    log(f"WARNING: {len(bad)} author name(s) are not a full name and have no alias; they are shown as written."
        f" Map each one in config authors.aliases (key: the name or the email):")
    for k, raw, cnt in sorted(bad, key=lambda x: -x[2]):
        log(f"  {raw!r:<34} <{PEOPLE[k]['email']}>  {cnt} commits")
invalid_authors = [dict(name=raw, commits=cnt) for k, raw, cnt in sorted(bad, key=lambda x: -x[2])]

used, mism, entries = set(), [], []
for e in g["entries"]:
    au = list(OrderedDict.fromkeys(DISP[k] for k in (e.get("authors") or ([e["author"]] if e.get("author") else []))))
    x = dict(v=e["version"], t=e["type"], k=e["tickets"], ti=e["title"], c=[h[:10] for h in e["commits"]], d=e["date"], a=e["also"], au=au)
    x["s"] = e["subjects"]  # every distinct commit subject: the page search matches them
    if e.get("backports"): x["bp"] = e["backports"]  # {version: [versions of newer lines it was ported from]}
    for tk in e["tickets"]:
        if tk in ck:
            cu = ck[tk]; used.add(tk)
            x["ti"] = cu["title"]; x["u"] = cu["url"]
            if x["t"] in ("other", "chore") and cu["type"] in ("feature", "bug", "improvement"):
                x["t"] = TT.get(cu["type"], cu["type"])
            shipped = {e["version"], *e["also"]}
            extra = [v for v in cu["versions"] if v not in shipped]
            if extra: mism.append(dict(ticket=tk, git=sorted(shipped), tracker=cu["versions"]))
    entries.append(x)
only_cu = [dict(ticket=t["id"], title=t["title"], versions=t["versions"], url=t["url"]) for t in c["tickets"] if t["id"] not in used]

tagged = {r["version"] for r in g["ranges"]}
def home(v):  # tracker version without a git tag -> its line's unreleased entry
    return v if v in tagged else ".".join(v.lstrip("v").split(".")[:2]) + ".x (unreleased)"
def vk(s):
    return [int(p) for p in s.split(" ")[0].replace("x", "999").lstrip("v").split(".")]

def snapshot(r):
    if r.get("env"): return r["version"]  # an environment branch has no version of its own: its label is the name
    pom = subprocess.run(["git", "-C", CFG["repo"], "show", r["to"] + ":pom.xml"], capture_output=True, text=True, encoding="utf-8").stdout
    # a CI-friendly pom (<version>${revision}</version>) keeps its version in <revision>; otherwise the first literal <version>; "1.2.1.SNAPSHOT" counts like "1.2.1-SNAPSHOT"
    m = re.search(r"<revision>(\d+\.\d+\.\d+)[-.]SNAPSHOT</revision>", pom) or re.search(r"<version>(\d+\.\d+\.\d+)[-.]SNAPSHOT</version>", pom)
    if m and m.group(1).startswith(r["line"][:-2] + "."): return m.group(1) + "-SNAPSHOT"
    b = [int(x) for x in r["frm"].lstrip("v").split(".")[:3]]
    return f"{b[0]}.{b[1]}.{b[2]+1}-SNAPSHOT"

@functools.lru_cache(maxsize=None)
def git(*a):
    return subprocess.run(["git", "-C", CFG["repo"], *a], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout

VC = CFG["versions"]
is_release = lambda t: re.fullmatch(VC["tagRegex"], t) is not None
excluded = excluder(CFG["dedup"])  # same rule as extract.py

rel = []
log("lineage: fork point of each release with the head before it")
for r in g["ranges"]:
    es = [e for e in entries if e["v"] == r["version"]]
    cnt = Counter(e["t"] for e in es)
    cu = OrderedDict()
    for e in es:
        for tk in e["k"]:
            t = ck.get(tk) or {}
            cu.setdefault(tk, dict(id=tk, ti=t.get("title", e["ti"]), u=t.get("url") or URL(tk), t=TT.get(t.get("type"), t.get("type") or e["t"]),
                                   src="git+cu" if t else "git", vs=[e["v"], *e["a"]], d=e["d"]))
    for t in c["tickets"]:
        if t["id"] not in used and min((home(v) for v in t["versions"]), key=vk) == r["version"]:
            cu.setdefault(t["id"], dict(id=t["id"], ti=t["title"], u=t["url"], t=TT.get(t["type"], t["type"]), src="cu", d=r["date"],
                                        vs=list(OrderedDict.fromkeys(home(v) for v in t["versions"]))))
    for x in cu.values():
        x["u"] = x["u"] or URL(x["id"])
    rel.append(dict(snap=snapshot(r) if r["unreleased"] else None, v=r["version"], line=r["line"], date=r["date"], un=r["unreleased"],
                    hf=r["hotfix"], frm=r["frm"], to=r["to"], fk=lineage(git, r["frm"], r["to"], is_release, VC["tagGlob"], excluded),
                    n=dict(cnt), st=(g.get("stats") or {}).get(r["version"]), tickets=list(cu.values())))
    fk = rel[-1]["fk"] or {}
    log(f"  {r['version']:<22} {len(es):>4} changes, {len(cu):>4} tickets" + (f"  snapshot {rel[-1]['snap']}" if r["unreleased"] else "")
        + (f"  forked {fk['sha'][:7]} ({fk['base']} +{fk['after']}), {fk['behind']} commits of {r['frm']} not included" if fk.get("behind") else ""))

own = defaultdict(int)
for e in entries:
    for tk in e["k"]: own[tk] += 1
dups = {k: v for k, v in own.items() if v > 1}

data = dict(meta=dict(title=CFG.get("title") or "Changelog", gitlabUrl=CFG["gitlabUrl"], tracker=TRK.get("name") or "",
                      firstFrom=VC.get("firstFrom") or "", topics=CFG.get("topics") or {}, closedLines=VC["closedLines"],
                      excludePatterns=CFG["dedup"].get("excludePatterns") or []),
            releases=rel, entries=entries,
            review=dict(trackerOnly=only_cu, versionMismatch=mism, duplicateTickets=dups, invalidAuthors=invalid_authors), sources=c["sources"])
update_doc(CFG, **data)
log(f"updated {', '.join(data)} in {CFG['paths']['data']}; {sum(1 for e in entries if e['au'])}/{len(entries)} changes have authors")
print("entries", len(entries), "tickets", sum(len(r["tickets"]) for r in rel), "trackerOnly", len(only_cu), "mismatch", len(mism), "dupTickets", len(dups))
