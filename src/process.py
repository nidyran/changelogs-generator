"""Step 2: turn paths.raw (fetch) into the list of changes; update the meta, releases, entries, review and sources sections
of paths.changes (out/changes.json); an "ai" section left there by an older version is removed (enrich writes the AI
results to paths.ai). No git or network call.

  - commits matching dedup.excludePatterns are left out
  - commits are grouped into changes by ticket, else by the same or a similar message (changes.Changes, dedup.similarity)
  - a change lives at its first version, the other versions it shipped in go to "also"; backports are marked per version
  - each change lists the release tags whose history holds at least one of its commits ("tg", version order)
  - optional issue-tracker release notes (paths.trackerNotes, a local file) add titles, types and tracker-only tickets
"""
import os, re, sys
from collections import Counter, defaultdict, OrderedDict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import config, path, load, log, detail, load_raw, update_doc, vkey, setting, DEFAULT_SIMILARITY
from changes import Changes, Tickets, excluder

CFG = config()
RAW = load_raw(CFG)
if "ranges" not in RAW:
    sys.exit(f"no ranges in {CFG['paths'].get('raw') or 'out/raw-data.json'}: run fetch first")
VC, DD = CFG["versions"], CFG["dedup"]
ranges, COMMITS = RAW["ranges"], RAW["commits"]
log(f"raw data: {len(ranges)} ranges, {len(COMMITS)} commits")

try:
    TICKET = Tickets(DD.get("ticketPatterns"))
except ValueError as e:
    sys.exit(str(e))
excluded_by = excluder(DD, TICKET)
CC = re.compile(r"^(\w+)(\([^)]*\))?(!)?:\s*(.*)$")
BRANCH = re.compile(r"^(\w+)/")  # a branch-style subject: "Feature/gw-device", "bugfix/login"
SQUASH = re.compile(r"^Merge (?:remote-tracking )?branch(?:es)? '")  # a squash commit (one parent) named like a merge
TYPEMAP = DD["commitTypes"]


def classify(subj):
    m = CC.match(subj)
    if m:
        typ = TYPEMAP.get(m.group(1).lower(), "other")
        if m.group(3) or "BREAKING" in subj: typ = "breaking"
        return typ, m.group(4)
    m = BRANCH.match(subj)
    if m and m.group(1).lower() in TYPEMAP:
        return TYPEMAP[m.group(1).lower()], subj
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
changes = Changes(TICKET, DD["subjectMinWords"], DD["subjectMaxDays"],
                  setting(DD.get("similarity"), "similarity", float, 0, 1, DEFAULT_SIMILARITY, "dedup"))
# released ranges first, oldest first; an environment branch comes last: what its line shares with a support line or
# develop is listed there, only the rest in its own column
order = sorted(range(len(ranges)), key=lambda i: (ranges[i]["unreleased"], ranges[i].get("env", False), ranges[i]["date"], vkey(ranges[i]["version"].split(" ")[0].replace("x", "999"))))
stats, excluded = {}, {}  # excluded: pattern -> {sha: subject}
scanned = set()  # every distinct commit of the ranges (ranges overlap: a commit is often in several), for the page's noise figure
for i in order:
    r = ranges[i]
    n_new = n_dup = n_excl = 0
    for h in RAW["rangeCommits"][r["version"]]:
        c = COMMITS[h]
        scanned.add(h)
        pat = excluded_by(c["s"])
        if pat:
            excluded.setdefault(pat, {})[h] = c["s"]
            n_excl += 1; continue
        # a squash commit's subject only names the branches: its title and type come from the first line of its body
        first = (c.get("b") or "").strip().split("\n")[0].strip() if SQUASH.match(c["s"]) else ""
        typ, title = classify(first or c["s"])
        e, new = changes.add(r["version"], h, c["d"], c["at"], c["s"], typ, title)
        detail(f"    grouping {e['why'][-1]}")  # why this commit joined a change or started one (also on the page: "Copy reasoning")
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
    e["backports"] = changes.backports(e, line_of, history, e["why"])
    if len({line_of[v] for v in (e["version"], *e["also"])}) > 1:  # only changes on several lines have a backport verdict to explain
        detail(f"  backport check of {e['commits'][0][:9]} {e['title']!r} (versions {', '.join([e['version'], *e['also']])}):")
        for w in e["why"]:
            if not re.match(r"^[0-9a-f]{9} in ", w): detail(f"    {w}")
n_multi = sum(1 for e in changes.entries if len({line_of[v] for v in (e["version"], *e["also"])}) > 1)
log(f"backports: {sum(1 for e in changes.entries if e['backports'])} changes ({n_multi} changes ship in several lines and were checked; --verbose lists every verdict and reason)")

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

# release tags holding each change: the union over its commits of fetch's inTags masks (git ancestry, no diff)
TAG_LIST, IN_TAGS = RAW.get("tags"), RAW.get("inTags")
if IN_TAGS is None:
    log(f"WARNING: {CFG['paths'].get('raw') or 'out/raw-data.json'} has no inTags (written by an older fetch): "
        "the changes get no release tag list; run fetch again")
IN_HEADS = RAW.get("inHeads")  # the same for every release and unreleased branch: bit i = ranges[i], the order of "releases"
if IN_HEADS is None:
    log(f"WARNING: {CFG['paths'].get('raw') or 'out/raw-data.json'} has no inHeads (written by an older fetch): "
        "the page has no Compare button; run fetch again")


def tags_of(shas):
    m = 0
    for h in shas:
        m |= int(IN_TAGS.get(h, "0"), 16)
    return [t for i, t in enumerate(TAG_LIST) if m >> i & 1]


used, mism, entries = set(), [], []
for e in changes.entries:
    au = list(OrderedDict.fromkeys(DISP[k] for k in e["authors"]))
    dv = {}  # version -> the day the change was added there: the earliest commit date among its commits shipped in that version
    for h in e["commits"]:
        for v in changes.where[h]:
            dv[v] = min(COMMITS[h]["d"], dv.get(v, "9999"))
    x = dict(v=e["version"], t=e["type"], k=e["tickets"], ti=e["title"], c=[h[:10] for h in e["commits"]], d=dv.get(e["version"], e["date"]), a=e["also"], au=au)
    if len(dv) > 1: x["dv"] = dv
    x["s"] = e["subjects"]  # every distinct commit subject: the page search matches them
    if IN_TAGS is not None: x["tg"] = tags_of(e["commits"])  # release tags that contain the change; [] = not released yet
    if IN_HEADS is not None: x["h"] = list(OrderedDict.fromkeys(IN_HEADS[h] for h in e["commits"]))  # distinct masks of its commits
    if e.get("backports"): x["bp"] = e["backports"]  # {version: [versions of newer lines it was ported from]}
    if DD.get("explain", True):  # the page's "Copy reasoning" button; dedup.explain false leaves it out (smaller page)
        x["why"] = [f"versions: {', '.join(f'{v} (line {line_of[v]})' for v in [e['version'], *e['also']])}", *e["why"]]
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
            row = cu.setdefault(tk, dict(id=tk, ti=t.get("title", e["ti"]), u=t.get("url") or URL(tk), t=TT.get(t.get("type"), t.get("type") or e["t"]),
                                         src="git+cu" if t else "git", vs=[e["v"], *e["a"]], d=e["d"]))
            for v, d in e.get("dv", {}).items():
                dvs = row.setdefault("dv", {})
                dvs[v] = min(d, dvs.get(v, d))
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
                      topics=CFG.get("topics") or {}, closedLines=VC["closedLines"], ticketPatterns=DD.get("ticketPatterns") or [],
                      excludePatterns=DD.get("excludePatterns") or [],
                      commits=dict(scanned=len(scanned), excluded=len({h for hits in excluded.values() for h in hits}))),
            releases=rel, entries=entries,
            review=dict(trackerOnly=only_cu, versionMismatch=mism, duplicateTickets=dups, invalidAuthors=invalid_authors), sources=c["sources"])
update_doc(CFG, drop=("ai",), **data)
log(f"updated {', '.join(data)} in {os.path.relpath(path(CFG, 'changes'))}; {sum(1 for e in entries if e['au'])}/{len(entries)} changes have authors")
if IN_TAGS is not None:
    log(f"release tags: {sum(1 for e in entries if e['tg'])}/{len(entries)} changes are in at least one tag")
print("entries", len(entries), "tickets", sum(len(r["tickets"]) for r in rel), "trackerOnly", len(only_cu), "mismatch", len(mism), "dupTickets", len(dups))
