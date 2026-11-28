"""Step 1: read git tags, support/* branches and develop; update the "git" section of paths.data (deduplicated commit entries)."""
import subprocess, re, json, sys, os
from datetime import date
from collections import OrderedDict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import config, path, log, update_doc
import time

CFG = config()
REPO = CFG["repo"]

def git(*a):
    return subprocess.run(["git", "-C", REPO, *a], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout

def vkey(t):
    return [int(x) for x in t.split(".")]

VC, DD = CFG["versions"], CFG["dedup"]
tags = [t for t in git("tag", "-l", VC["tagGlob"]).split() if re.fullmatch(VC["tagRegex"], t)]
tags.sort(key=vkey)
log(f"repo {REPO}: {len(tags)} release tags" + (f" ({tags[0]} .. {tags[-1]})" if tags else ""))
log("reading tag dates")
tdate ={t: git("log", "-1", "--format=%cs", t).strip() for t in tags}

ranges = []  # (version, line, from, to, unreleased, hotfix)
prev = VC["firstFrom"]
for t in tags:
    line = ".".join(t.split(".")[:2]) + ".x"
    ranges.append(dict(version=t, line=line, frm=prev, to=t, unreleased=False, hotfix=len(t.split(".")) == 4, date=tdate[t]))
    prev = t
for sb in VC["supportBranches"]:
    line, br = sb["line"], sb["branch"]
    last = [t for t in tags if t.startswith(line + ".")][-1]
    ranges.append(dict(version=f"{line}.x (unreleased)", line=line + ".x", frm=last, to=br, unreleased=True, hotfix=False,
                       date=git("log", "-1", "--format=%cs", br).strip()))
dv = VC["develop"]
ranges.append(dict(version=dv["version"], line=dv["line"], frm=dv["from"], to=dv["ref"], unreleased=True, hotfix=False,
                   date=git("log", "-1", "--format=%cs", dv["ref"]).strip()))
log(f"{len(ranges)} ranges: {len(tags)} releases, {len(VC['supportBranches'])} support branches, develop ({dv['ref']})")

NOISE = re.compile(DD["noiseRegex"], re.I)
TICKET = re.compile(DD["ticketRegex"])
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

def norm(s):
    s = re.sub(r"^\w+(\([^)]*\))?!?:\s*", "", s)
    s = TICKET.sub("", s)
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()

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

PROGRESS_SECONDS = 5

def patch_ids(rng, total):
    """commit -> stable patch-id, streamed from `git log -p | git patch-id`, with a progress line every few seconds."""
    lp = subprocess.Popen(["git", "-C", REPO, "log", "-p", "--no-merges", rng], stdout=subprocess.PIPE)
    pi = subprocess.Popen(["git", "-C", REPO, "patch-id", "--stable"], stdin=lp.stdout, stdout=subprocess.PIPE,
                          text=True, encoding="utf-8", errors="replace")
    lp.stdout.close()  # patch-id owns the pipe now, so log -p stops if patch-id exits
    pid, t0 = {}, time.monotonic()
    nxt = t0 + PROGRESS_SECONDS
    for ln in pi.stdout:
        a, b = ln.split()
        pid[b] = a
        if time.monotonic() >= nxt:
            log(f"    patch-ids: {len(pid)}/{total} commits ({time.monotonic() - t0:.0f}s)")
            nxt = time.monotonic() + PROGRESS_SECONDS
    if pi.wait() or lp.wait():
        sys.exit(f"git log -p | git patch-id failed for {rng} (exit {lp.returncode}/{pi.returncode})")
    return pid

entries = OrderedDict()  # key -> entry
order = sorted(range(len(ranges)), key=lambda i: (ranges[i]["unreleased"], ranges[i]["date"], vkey(ranges[i]["version"].split(" ")[0].replace("x", "999"))))
stats = {}
for n, i in enumerate(order, 1):
    r = ranges[i]
    rng = f"{r['frm']}..{r['to']}"
    t0 = time.monotonic()
    total = int(git("rev-list", "--no-merges", "--count", rng).strip() or 0)
    log(f"[{n}/{len(order)}] {r['version']}: {rng}, {total} commits")
    pid = patch_ids(rng, total)
    raw = git("log", "--no-merges", "--format=%H%x1f%cs%x1f%aN%x1f%aE%x1f%s", rng)
    n_new = n_dup = n_noise = 0
    for ln in raw.splitlines():
        h, d, an, ae, subj = ln.split("\x1f", 4)
        typ, title = classify(subj)
        # noise is checked on the subject and on it without its conventional-commit prefix ("feat(): release 4.0.2")
        if NOISE.search(subj.strip()) or NOISE.search(title.strip()):
            n_noise += 1; continue
        tks = sorted(set(TICKET.findall(subj)))
        ns = norm(subj)
        # subject match is only a fallback: ticketless commit, meaningful subject, shipped within dedup.subjectMaxDays
        skey = [f"S:{ns}"] if not tks and len(ns.split()) >= DD["subjectMinWords"] else []
        keys = [f"T:{t}" for t in tks] + ([f"P:{pid[h]}"] if h in pid else []) + skey
        hit = next((k for k in keys if k in entries and (not k.startswith("S:") or abs((date.fromisoformat(d) - date.fromisoformat(entries[k]["date"])).days) <= DD["subjectMaxDays"])), None)
        if hit:
            e = entries[hit]
            if r["version"] != e["version"] and r["version"] not in e["also"]:
                e["also"].append(r["version"])
            if h not in e["commits"]: e["commits"].append(h)
            add_author(e, an, ae)
            for k in keys: entries.setdefault(k, e)
            n_dup += 1; continue
        e = dict(version=r["version"], type=typ, tickets=tks, title=title.strip(), subjects=[subj], commits=[h], date=d, authors=[], also=[])
        add_author(e, an, ae)
        for k in keys: entries[k] = e
        n_new += 1
    stats[r["version"]] = dict(new=n_new, dup=n_dup, noise=n_noise)
    log(f"    {len(raw.splitlines())} commits: {n_new} new, {n_dup} already seen, {n_noise} noise, {len(pid)} patch-ids "
        f"({time.monotonic() - t0:.1f}s); {len(set(map(id, entries.values())))} changes so far")

uniq = []
seen = set()
for e in entries.values():
    if id(e) in seen: continue
    seen.add(id(e)); uniq.append(e)
# merge entries sharing a ticket title-wise: same ticket already handled via keys
update_doc(CFG, git=dict(ranges=ranges, entries=uniq, stats=stats, people=people))
log(f"updated git in {CFG['paths']['data']}: {len(uniq)} changes, {len(people)} author emails, {sum(len(p['names']) for p in people.values())} author names")
for r in ranges: print(r["version"], r["date"], stats[r["version"]])
