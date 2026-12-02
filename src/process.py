"""Step 2: turn paths.raw (fetch) into the list of changes; update the meta, releases, entries, review and sources sections
of paths.changes (out/changes.json). The "ai" section written by enrich.py is kept as it is. No git or network call.

  - commits matching dedup.excludePatterns are left out
  - commits are grouped into changes by ticket, else by the same or a similar message (changes.Changes, dedup.similarity)
  - a change lives at its first version, the other versions it shipped in go to "also"; backports are marked per version
  - optional issue-tracker release notes (paths.trackerNotes, a local file) add titles, types and tracker-only tickets
"""
import os, re, sys
from collections import Counter, defaultdict, OrderedDict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import config, path, load, log, detail, load_raw, update_doc, vkey
from changes import Changes, Tickets, excluder

CFG = config()
RAW = load_raw(CFG)
if "ranges" not in RAW:
    sys.exit(f"no ranges in {CFG['paths'].get('raw') or 'out/raw-data.json'}: run fetch first")
VC, DD = CFG["versions"], CFG["dedup"]
ranges, COMMITS = RAW["ranges"], RAW["commits"]
log(f"raw data: {len(ranges)} ranges, {len(COMMITS)} commits")

excluded_by = excluder(DD)
try:
    TICKET = Tickets(DD.get("ticketPatterns"))
except ValueError as e:
    sys.exit(str(e))
CC = re.compile(r"^(\w+)(\([^)]*\))?(!)?:\s*(.*)$")
TYPEMAP = DD["commitTypes"]


def classify(subj):
    m = CC.match(subj)
    if m:
        typ = TYPEMAP.get(m.group(1).lower(), "other")
        if m.group(3) or "BREAKING" in subj: typ = "breaking"
        return typ, m.group(4)
    s = subj.lower()
    if re.match(r"(fix|fixed|fixes|correct|resolve)", s): return "fix", subj
    if re.match(r"(add|added|implement|support|new|create)", s): return "feature", subj
    if re.match(r"(improve|update|upgrade|refactor|optimi[sz]e|enhance|migrate)", s): return "improvement", subj
    return "other", subj


people = {}  # author key (lower-case email, else name) -> {email, names: {name as written: commits}}


def add_author(e, name, email):
    """Authors of a change: author keys, one per email, first-seen order; %aN/%aE apply the repo's .mailmap."""
    name, email = name.strip(), email.strip()
    key = (email or name).lower()
    p = people.setdefault(key, dict(email=email, names={}))
    p["names"][name] = p["names"].get(name, 0) + 1
    if key not in e["authors"]:
        e["authors"].append(key)


# ---- commits -> changes ---------------------------------------------------------------------------------------------
changes = Changes(TICKET, DD["subjectMinWords"], DD["subjectMaxDays"], DD.get("similarity", 1.0))
# released ranges first, oldest first; an environment branch comes last: what its line shares with a support line or
# develop is listed there, only the rest in its own column
order = sorted(range(len(ranges)), key=lambda i: (ranges[i]["unreleased"], ranges[i].get("env", False), ranges[i]["date"], vkey(ranges[i]["version"].split(" ")[0].replace("x", "999"))))
stats, excluded = {}, {}  # excluded: pattern -> {sha: subject}
for i in order:
    r = ranges[i]
    n_new = n_dup = n_excl = 0
    for h in RAW["rangeCommits"][r["version"]]:
        c = COMMITS[h]
        pat = excluded_by(c["s"])
        if pat:
            excluded.setdefault(pat, {})[h] = c["s"]
            n_excl += 1; continue
        typ, title = classify(c["s"])
        e, new = changes.add(r["version"], h, c["d"], c["at"], c["s"], typ, title)
        add_author(e, c["an"], c["ae"])
        if new: n_new += 1
        else: n_dup += 1
    stats[r["version"]] = dict(new=n_new, dup=n_dup, excluded=n_excl)
    log(f"  {r['version']:<22} {n_new} new, {n_dup} already seen, {n_excl} excluded; {len(changes.entries)} changes so far")

for pat, hits in excluded.items():
    log(f"excluded by {pat if len(pat) <= 70 else pat[:67] + '...'!r}: {len(hits)} commits")
    for subj in sorted(set(hits.values())): detail(f"    {subj}")

line_of = {r["version"]: r["line"] for r in ranges}
history = {l: set(v) for l, v in RAW["reach"].items()}
for e in changes.entries:
    e["backports"] = changes.backports(e, line_of, history)
log(f"backports: {sum(1 for e in changes.entries if e['backports'])} changes")

# ---- changes -> page data ---------------------------------------------------------------------------------------------
TRK = CFG.get("tracker") or {}
notes = path(CFG, "trackerNotes") if CFG["paths"].get("trackerNotes") else None
c = load(notes, {"tickets": [], "sources": []}) if notes else {"tickets": [], "sources": []}
log(f"{TRK.get('name') or 'tracker'} release notes: {len(c['tickets'])} tickets")  # optional local file
ck = {t["id"]: t for t in c["tickets"]}
URL = lambda i: "" if not TRK.get("taskUrl") or i.startswith(tuple(TRK.get("exemptPrefixes") or ())) else TRK["taskUrl"].format(id=i)
TT = {"bug": "fix"}

# authors: each keyed by lower-case email (people[key].names = every name written with it and its commit count)
AC = CFG.get("authors", {})
ALIAS = {k.strip().lower(): v.strip() for k, v in AC.get("aliases", {}).items() if (v or "").strip()}  # "" = still to fill in
VALID = re.compile(AC.get("validNameRegex", r"^[^\W\d_]+(?:['-][^\W\d_]+)*(?: [^\W\d_]+(?:['-][^\W\d_]+)*)+$"))
PEOPLE = people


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
for e in changes.entries:
    au = list(OrderedDict.fromkeys(DISP[k] for k in e["authors"]))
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

tagged = {r["version"] for r in ranges}
def home(v):  # tracker version without a git tag -> its line's unreleased entry
    return v if v in tagged else ".".join(v.lstrip("v").split(".")[:2]) + ".x (unreleased)"
def vk(s):
    return [int(p) for p in s.split(" ")[0].replace("x", "999").lstrip("v").split(".")]

rel = []
for r in ranges:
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
    rel.append(dict(snap=r.get("snap") if r["unreleased"] else None, v=r["version"], line=r["line"], date=r["date"], un=r["unreleased"],
                    hf=r["hotfix"], frm=r["frm"], to=r["to"], fk=r.get("fk"), n=dict(cnt), st=stats.get(r["version"]), tickets=list(cu.values())))
    fk = rel[-1]["fk"] or {}
    log(f"  {r['version']:<22} {len(es):>4} changes, {len(cu):>4} tickets" + (f"  snapshot {rel[-1]['snap']}" if r["unreleased"] else "")
        + (f"  forked {fk['sha'][:7]} ({fk['base']} +{fk['after']}), {fk['behind']} commits of {r['frm']} not included" if fk.get("behind") else ""))

own = defaultdict(int)
for e in entries:
    for tk in e["k"]: own[tk] += 1
dups = {k: v for k, v in own.items() if v > 1}

data = dict(meta=dict(title=CFG.get("title") or "Changelog", gitlabUrl=CFG["gitlabUrl"], tracker=TRK.get("name") or "",
                      firstFrom=VC.get("firstFrom") or "", topics=CFG.get("topics") or {}, closedLines=VC["closedLines"],
                      excludePatterns=DD.get("excludePatterns") or []),
            releases=rel, entries=entries,
            review=dict(trackerOnly=only_cu, versionMismatch=mism, duplicateTickets=dups, invalidAuthors=invalid_authors), sources=c["sources"])
update_doc(CFG, **data)
log(f"updated {', '.join(data)} in {os.path.relpath(path(CFG, 'changes'))}; {sum(1 for e in entries if e['au'])}/{len(entries)} changes have authors")
print("entries", len(entries), "tickets", sum(len(r["tickets"]) for r in rel), "trackerOnly", len(only_cu), "mismatch", len(mism), "dupTickets", len(dups))
