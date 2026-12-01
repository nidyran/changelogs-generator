"""Step 1: read git tags, support/* branches and develop; update the "git" section of paths.data (deduplicated commit entries)."""
import subprocess, re, json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import config, log, detail, capped, eta, update_doc
from changes import Changes, Tickets, excluder
import time

CFG = config()
REPO = CFG["repo"]

def git(*a):
    return subprocess.run(["git", "-C", REPO, *a], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout

def vkey(t):
    return [int(x) for x in re.findall(r"\d+", t)]  # "v1.6.0" and "1.6.0" sort alike

VC, DD = CFG["versions"], CFG["dedup"]
tags = [t for t in git("tag", "-l", VC["tagGlob"]).split() if re.fullmatch(VC["tagRegex"], t)]
tags.sort(key=vkey)
log(f"repo {REPO}: {len(tags)} release tags" + (f" ({tags[0]} .. {tags[-1]})" if tags else ""))
log("reading tag dates")
tdate ={t: git("log", "-1", "--format=%cs", t).strip() for t in tags}

ranges = []  # (version, line, from, to, unreleased, hotfix)
prev = VC["firstFrom"]
for t in tags:
    line = ".".join(t.lstrip("v").split(".")[:2]) + ".x"
    ranges.append(dict(version=t, line=line, frm=prev, to=t, unreleased=False, hotfix=len(t.lstrip("v").split(".")) == 4, date=tdate[t]))
    prev = t
for sb in VC["supportBranches"]:
    line, br = sb["line"], sb["branch"]
    last = [t for t in tags if t.lstrip("v").startswith(line + ".")][-1]
    ranges.append(dict(version=f"{line}.x (unreleased)", line=line + ".x", frm=last, to=br, unreleased=True, hotfix=False,
                       date=git("log", "-1", "--format=%cs", br).strip()))
dv = VC["develop"]
ranges.append(dict(version=dv["version"], line=dv["line"], frm=dv["from"], to=dv["ref"], unreleased=True, hotfix=False,
                   date=git("log", "-1", "--format=%cs", dv["ref"]).strip()))
# environment branches (a test or QA branch that is no support line): one unreleased range each, in a column of its own
for env in VC.get("environments") or []:
    ranges.append(dict(version=env["version"], line=env["line"], frm=env["from"], to=env["ref"], unreleased=True, hotfix=False, env=True,
                       date=git("log", "-1", "--format=%cs", env["ref"]).strip()))
log(f"{len(ranges)} ranges: {len(tags)} releases, {len(VC['supportBranches'])} support branches, develop ({dv['ref']})"
    + "".join(f", {e['version']} ({e['ref']})" for e in VC.get("environments") or []))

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
    """Authors of a change: author keys, one per email, first-seen order; %aN/%aE apply the repo's .mailmap.
    build.py turns each key into a display name (config authors.aliases, best name used with that email)."""
    name, email = name.strip(), email.strip()
    key = (email or name).lower()
    p = people.setdefault(key, dict(email=email, names={}))
    p["names"][name] = p["names"].get(name, 0) + 1
    if key not in e["authors"]:
        e["authors"].append(key)

changes = Changes(TICKET, DD["subjectMinWords"], DD["subjectMaxDays"])
# an environment branch comes last: what its line shares with a support line or develop is listed there, only the rest in its own column
order = sorted(range(len(ranges)), key=lambda i: (ranges[i]["unreleased"], ranges[i].get("env", False), ranges[i]["date"], vkey(ranges[i]["version"].split(" ")[0].replace("x", "999"))))
stats = {}
excluded = {}  # pattern -> {sha: subject}
T_RANGES = time.monotonic()
for n, i in enumerate(order, 1):
    r = ranges[i]
    rng = f"{r['frm']}..{r['to']}"
    t0 = time.monotonic()
    raw = [ln for ln in git("log", "--no-merges", "--format=%H%x1f%cs%x1f%at%x1f%aN%x1f%aE%x1f%s", rng).split("\n") if ln]
    log(f"[{n}/{len(order)}] {r['version']}: {rng}, {len(raw)} commits")
    n_new = n_dup = n_excl = 0
    for ln in raw:
        h, d, at, an, ae, subj = ln.split("\x1f", 5)
        pat = excluded_by(subj)
        if pat:
            excluded.setdefault(pat, {})[h] = subj
            n_excl += 1; continue
        typ, title = classify(subj)
        e, new = changes.add(r["version"], h, d, int(at), subj, typ, title)
        add_author(e, an, ae)
        if new: n_new += 1
        else: n_dup += 1
    stats[r["version"]] = dict(new=n_new, dup=n_dup, excluded=n_excl)
    log(f"    {n_new} new, {n_dup} already seen, {n_excl} excluded "
        f"({time.monotonic() - t0:.1f}s); {len(changes.entries)} changes so far; {eta(n, len(order), T_RANGES)}")

for pat, hits in excluded.items():
    log(f"excluded by {pat if len(pat) <= 70 else pat[:67] + '...'!r}: {len(hits)} commits")
    for subj in sorted(set(hits.values())): detail(f"    {subj}")

# every commit reachable from each line (its tags and its branch): tells a ported commit from an inherited one
line_of = {r["version"]: r["line"] for r in ranges}
history = {l: set(git("rev-list", *sorted({r["to"] for r in ranges if r["line"] == l})).split()) for l in set(line_of.values())}
for e in changes.entries:
    e["backports"] = changes.backports(e, line_of, history)
log(f"backports: {sum(1 for e in changes.entries if e['backports'])} changes")

uniq = changes.entries
update_doc(CFG, git=dict(ranges=ranges, entries=uniq, stats=stats, people=people))
log(f"updated git in {CFG['paths']['data']}: {len(uniq)} changes, {len(people)} author emails, {sum(len(p['names']) for p in people.values())} author names")
for r in ranges: print(r["version"], r["date"], stats[r["version"]])
