"""Step 1: read the local clone (release tags, support branches, develop and environment branches) and the issue tracker's
ticket titles; write paths.raw (out/raw-data.json). Every later step works from this file without calling git.

paths.raw holds:
  ranges        one per release tag, support branch, develop and environment branch: version, line, from, to, date,
                unreleased, hotfix, env, snap (snapshot label of an unreleased range), fk (lineage, see common.lineage)
  rangeCommits  version -> the shas of its range (git log --no-merges order, newest first)
  commits       sha -> d (commit day), at (author time, epoch s), an / ae (author name / email, .mailmap applied),
                s (subject), b (body)
  reach         line -> the range shas reachable from that line's tags and branch (tells a ported commit from an inherited one)
  tags          the release tags, in version order
  inTags        sha -> hex bit mask of the release tags whose history holds that range commit (bit i = tags[i]); absent = none
  inHeads       the same for every range's head, unreleased branches included (bit i = ranges[i]): the page compares full histories
Every non-merge commit is kept: dedup.excludePatterns are applied by process, so changing them needs no new fetch
(except for the lineage counts in fk, which leave out the commits they match when fetch runs).
Ticket titles go to paths.trackerCache (tracker.py), for the tickets named by the subjects of the commits process keeps.
"""
import subprocess, re, sys, os, time, functools
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import config, path, save, log, eta, lineage, vkey, tag_masks
from changes import Tickets, excluder
from tracker import fetch_titles

CFG = config()
REPO = CFG["repo"]


@functools.lru_cache(maxsize=None)
def git(*a):
    return subprocess.run(["git", "-C", REPO, *a], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout


VC, DD = CFG["versions"], CFG["dedup"]
try:
    TICKET = Tickets(DD.get("ticketPatterns"))
except ValueError as e:
    sys.exit(str(e))
excluded_by = excluder(DD, TICKET)


def pom_version(ref):
    """The project's own version in the pom.xml of ref (${revision} resolved, else the parent's); None without a readable pom."""
    pom = subprocess.run(["git", "-C", REPO, "show", ref + ":pom.xml"], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    try:
        root = ET.fromstring(pom)
    except ET.ParseError:
        return None
    v = root.findtext("{*}version") or root.findtext("{*}parent/{*}version") or ""
    return (root.findtext("{*}properties/{*}revision") or "" if v.strip() == "${revision}" else v).strip() or None


def foreign_snapshot(tag):
    """The pom version of a tag set on another version's snapshot (tag 1.4.5 on 1.4.4-SNAPSHOT), else None."""
    v = pom_version(tag) or ""
    m = re.fullmatch(r"(\d+(?:\.\d+)+)[-.]SNAPSHOT", v)
    return v if m and m.group(1) != tag.lstrip("v") else None


tags = [t for t in git("tag", "-l", VC["tagGlob"]).split() if re.fullmatch(VC["tagRegex"], t)]
# A tag of one component (tag 1.4.5 for a gateway image, cut from support/1.4.x while its pom is at 1.4.4-SNAPSHOT) is
# no release of the product: no support branch nor develop holds it, and its pom is at the snapshot of another version. Both
# are needed: real releases are tagged off the branches too, or on a branch whose pom has already moved to the next snapshot.
off_branch = git("tag", "-l", VC["tagGlob"], *[a for b in [*VC["supportBranches"], {"branch": VC["develop"]["ref"]}] for a in ("--no-merged", b["branch"])]).split()
skipped = {t: v for t in off_branch if t in tags and (v := foreign_snapshot(t))}
tags = sorted((t for t in tags if t not in skipped), key=vkey)
for t, v in skipped.items():
    log(f"WARNING: tag {t} is not listed as a release: its pom.xml is at {v} and no support branch or develop holds it")
log(f"repo {REPO}: {len(tags)} release tags" + (f" ({tags[0]} .. {tags[-1]})" if tags else ""))
log("reading tag dates")
day = lambda ref: git("log", "-1", "--format=%cs", ref).strip()

ranges = []
prev = ""  # the first release starts at the project's first commit: its range is the whole history up to its tag
if VC.get("firstFrom"):
    log(f"versions.firstFrom ({VC['firstFrom']}) is no longer read: the first release starts at the first commit of the history")
for t in tags:
    line = ".".join(t.lstrip("v").split(".")[:2]) + ".x"
    ranges.append(dict(version=t, line=line, frm=prev, to=t, unreleased=False, hotfix=len(t.lstrip("v").split(".")) == 4, date=day(t)))
    prev = t
for sb in VC["supportBranches"]:
    line, br = sb["line"], sb["branch"]
    last = [t for t in tags if t.lstrip("v").startswith(line + ".")]
    if not last:
        sys.exit(f"versions.supportBranches: line {line} ({br}) has no release tag yet ({VC['tagGlob']} / {VC['tagRegex']}): "
                 "its unreleased range starts at the line's last tag; remove the branch until the line is tagged")
    last = last[-1]
    ranges.append(dict(version=f"{line}.x (unreleased)", line=line + ".x", frm=last, to=br, unreleased=True, hotfix=False, date=day(br)))
dv = VC["develop"]
ranges.append(dict(version=dv["version"], line=dv["line"], frm=dv["from"], to=dv["ref"], unreleased=True, hotfix=False, date=day(dv["ref"])))
# environment branches (a test or QA branch that is no support line): one unreleased range each, in a column of its own
for env in VC.get("environments") or []:
    ranges.append(dict(version=env["version"], line=env["line"], frm=env["from"], to=env["ref"], unreleased=True, hotfix=False, env=True,
                       date=day(env["ref"])))
log(f"{len(ranges)} ranges: {len(tags)} releases, {len(VC['supportBranches'])} support branches, develop ({dv['ref']})"
    + "".join(f", {e['version']} ({e['ref']})" for e in VC.get("environments") or []))


def snapshot(r):
    """The label of an unreleased range: the SNAPSHOT version of its branch's pom.xml, else the next patch of its base."""
    if r.get("env"): return r["version"]  # an environment branch has no version of its own: its label is the name
    pom = subprocess.run(["git", "-C", REPO, "show", r["to"] + ":pom.xml"], capture_output=True, text=True, encoding="utf-8").stdout
    # a CI-friendly pom (<version>${revision}</version>) keeps its version in <revision>; otherwise the first literal <version>; "1.2.1.SNAPSHOT" counts like "1.2.1-SNAPSHOT"
    m = re.search(r"<revision>(\d+\.\d+\.\d+)[-.]SNAPSHOT</revision>", pom) or re.search(r"<version>(\d+\.\d+\.\d+)[-.]SNAPSHOT</version>", pom)
    if m and m.group(1).startswith(r["line"][:-2] + "."): return m.group(1) + "-SNAPSHOT"
    b = [int(x) for x in r["frm"].lstrip("v").split(".")[:3]]
    return f"{b[0]}.{b[1]}.{b[2]+1}-SNAPSHOT"


commits, range_commits = {}, {}
is_release = set(tags).__contains__
T_RANGES = time.monotonic()
for n, r in enumerate(ranges, 1):
    rng = f"{r['frm']}..{r['to']}" if r["frm"] else r["to"]
    t0 = time.monotonic()
    raw = [x.lstrip("\n") for x in git("log", "--no-merges", "--format=%H%x1f%cs%x1f%at%x1f%aN%x1f%aE%x1f%s%x1f%b%x1e", rng).split("\x1e")]
    shas = []
    for rec in (x for x in raw if x.strip()):
        h, d, at, an, ae, s, b = rec.split("\x1f", 6)
        commits.setdefault(h, dict(d=d, at=int(at), an=an, ae=ae, s=s, b=b.strip()))
        shas.append(h)
    range_commits[r["version"]] = shas
    if r["unreleased"]: r["snap"] = snapshot(r)
    r["fk"] = lineage(git, r["frm"], r["to"], is_release, VC["tagGlob"], lambda s: excluded_by(s) is not None) if r["frm"] else None
    log(f"[{n}/{len(ranges)}] {r['version']}: {rng}, {len(shas)} commits ({time.monotonic() - t0:.1f}s); {eta(n, len(ranges), T_RANGES)}")

# every range commit reachable from each line (its tags and its branch): tells a ported commit from an inherited one
lines = sorted({r["line"] for r in ranges})
reach = {l: sorted(set(git("rev-list", *sorted({r["to"] for r in ranges if r["line"] == l})).split()) & commits.keys()) for l in lines}

# releases and branches holding each range commit: the whole graph in one rev-list, not one call per tag (44 tags took 77 s).
# The ranges start with the tags, in the same order, so the low bits of a mask are the tags
t0 = time.monotonic()
heads = git("rev-parse", *[r["to"] + "^{commit}" for r in ranges]).split()
masks = tag_masks(git("rev-list", "--topo-order", "--parents", *heads), heads)
in_heads = {h: format(masks[h], "x") for h in commits}
in_tags = {h: format(m, "x") for h in commits if (m := masks[h] & (1 << len(tags)) - 1)}
log(f"release tags: {len(in_tags)}/{len(commits)} commits are in at least one tag ({time.monotonic() - t0:.1f}s)")

save(path(CFG, "raw"), dict(ranges=ranges, rangeCommits=range_commits, commits=commits, reach=reach, tags=tags, inTags=in_tags, inHeads=in_heads))
log(f"wrote {os.path.relpath(path(CFG, 'raw'))}: {len(ranges)} ranges, {len(commits)} commits, {len(lines)} lines")

ids = [t for c in commits.values() if not excluded_by(c["s"]) for t in TICKET.findall(c["s"])]
done = fetch_titles(CFG, ids)
if done["loaded"] or done["notFound"] or done["failed"] or done["stopped"]:
    log(f"tracker: {done['loaded']} loaded, {done['notFound']} not found, {done['failed']} failed"
        + (", stopped" if done["stopped"] else "")
        + (" (their changes are enriched without a ticket title; run fetch again to retry)" if done["failed"] or done["stopped"] else ""))
