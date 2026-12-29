import json, os, re, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from changes import Changes, Tickets, excluder, DAY

PATTERN = r"\b((?:PTX|SHW)-\d+)\b"
TICKET = Tickets([PATTERN])
with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as _f:
    CONFIG = json.load(_f)
DEV = "1.1.0 (unreleased)"
QA = "QA (release/qa)"


# runs the whole page script on a stub DOM; c-* and t-* elements exist only when render() has drawn them
PAGE_JS = r"""
const els={},docOn={},winOn={},clicks={},log=[];let gap=0,over=null,out=null,tip=null;
// timers run at once; with timers=[] they wait for flush()
let timers=null;
globalThis.setTimeout=f=>timers?timers.push(f):(f(),0);globalThis.clearTimeout=id=>{if(timers&&id)timers[id-1]=null};
globalThis.requestAnimationFrame=f=>setTimeout(f);
const pending=()=>timers.filter(Boolean).length,flush=()=>{const t=timers;timers=[];t.forEach(f=>f&&f())};
function el(id){const t={id,value:"",innerHTML:"",textContent:"",hidden:false,attrs:{},style:{setProperty(){}},offsetHeight:50,offsetWidth:100};
 return new Proxy(t,{get(t,k){if(k in t)return t[k];
  if(k==="setAttribute")return(n,v)=>t.attrs[n]=String(v);
  if(k==="addEventListener")return(n,f)=>{if(n==="mouseover")over=f;if(n==="mouseout")out=f;if(n==="click")(clicks[id]=clicks[id]||[]).push(f)};
  if(k==="querySelectorAll")return()=>[];
  if(k==="querySelector"||k==="closest")return()=>null;
  if(k==="getBoundingClientRect")return()=>({left:0,right:0,height:0,top:String(id).startsWith("t-")?gap:0});
  if(k==="scrollIntoView")return o=>log.push([id,o.block,t.style.scrollMarginTop]);
  return typeof k==="symbol"||/^on/.test(k)?undefined:()=>{}},set(t,k,v){t[k]=v;return true}})}
const get=id=>els[id]||(els[id]=el(id));
globalThis.document={title:"",body:el("body"),documentElement:el("html"),createElement:()=>tip=el("tip"),querySelector:get,
 getElementById:id=>/^[ct]-/.test(id)&&!get("cols").innerHTML.includes(`id="${id}"`)?null:get(id),addEventListener:(n,f)=>docOn[n]=f};
globalThis.innerHeight=900;globalThis.innerWidth=1400;globalThis.addEventListener=(n,f)=>(winOn[n]=winOn[n]||[]).push(f);globalThis.matchMedia=()=>({matches:false});
globalThis.scrollX=0;globalThis.scrollY=0;globalThis.scrollTo=(x,y)=>{scrollX=x;scrollY=y};let selected="";globalThis.getSelection=()=>selected;
const search=q=>{get("q").value=q;get("q").oninput()};
const go=v=>{log.length=0;docOn.click({target:{closest:()=>({dataset:{go:v}})}});return log[0]||null};
"""


class ExcludeTest(unittest.TestCase):
    def test_agreed_patterns(self):
        ex = excluder(CONFIG["dedup"])
        for s in ("chore(release): publish new version", "chore(): release 4.3.0", "feat(): release 4.0.0-BETA2",
                  "chore: set version to 4.3.4-SNAPSHOT", "feat(PTFM-418): update version to 4.0.0-BETA1-SNAPSHOT",
                  "chore: update version from 4.3.6-SNAPSHOT to 4.3.6 in pom.xml", "Merge branch 'a' into 'develop'"):
            self.assertTrue(ex(s), s)
        for s in ("feat(): merge groups", "fix: wip fixing docker build", "fix: release script version commit",
                  "chore: set version to 4.3.0-SNAPSHOT and fix deploy.sh script", "backoffice", ""):
            self.assertIsNone(ex(s), s)

    def test_agreed_noise_patterns(self):
        """Versions, rebases and conflicts, CI, generic tests, generic sonar, patch releases, then nine wider groups (more of these
        wordings, docs, tests, review replies, cleanup, messages without details): each subject by its own pattern."""
        ex, pats = excluder(CONFIG["dedup"]), CONFIG["dedup"]["excludePatterns"]
        left_out = [
            ("chore: start 4.3.8-SNAPSHOT", "chore(): start Bankerise version 4.2.0", "chore(): continue 4.2.0-SNAPSHOT",
             "build: Release number for 4.0.0", "chore(): increment version snapshot 4.1.2", "chore(): push version 4.2.5-snaphot",
             "build: change versions to 4.0.0-BETA2 as the next version"),
            ("chore(): rebase from develop", "feat(): rebase with develop", "rebase develop into release 4.0.0-BETA1",
             "merge release branch into develop", "feat(): resolve conflict", "feat(): fix conflicts"),
            ("ci: restore rancher-qa tag", "ci(build): fix docker build bo"),
            ("fix(): fix integration test", "feat(PTFM-418): fix unit tests", "feat(): add tests"),
            ("feat(PTFM-418): bo sonar enhancement", "feat(): sonar Enhancement", "fix: fix sonar issues"),
            ("chore():  patch 4.1.9", "chore(): test QA release 4.1.5"),
            ("chore(): v 4.1.4", "chore: start version 4.2.8-SNAPSHOT", "chore(): start '4.2.6.SNAPSHOT'", "chore(): start support 4.2.x",
             "chore : upgrade version to 4.4.3", "chore(): 4.2.0-ALPHA1", "fix(): increment version", "build: update next version number"),
            ("chore: rebasing", "feat(): resolving conflicts", "fix after merge BE", "feat(): resolve application.yml conflict"),
            ("fix: pipeline", "fix pipes", "chore: refactor gitlab ci", "Update .gitlab-ci.yml file", "Update file .gitlab-ci.yml",
             "[CI] restore old ci", "cicd : update ci to use pnpm scripts", "fix ci : docker build", 'Revert "Update .gitlab-ci.yml file"'),
            ("docs: cache implementation guide", "docs: prepare release notes", "Doc:app_role:scuring access control to end points", "feat(): add guide docs",
             "feat(): add javadoc", "Update index.adoc", "Edit antora.yml", "docs(): enhancement"),
            ("test: mock audit ports", "fix: failing tests", "feat(): fix unit and integration tests", "fix: role test", "[ADD] Unit test", "test"),
            ("fix: code smells", "fix: sonar reports", "fix(): resolve sonar", "refactor: fix some sonar issues", "[FIX] fix sonar"),
            ("chore(): resolve gitlab comments", "chore(): review comment gitlab", "fix(): fix remarks", "feat(): response for git comment"),
            ("chore(agent-controller): remove unused imports", "delete unused files", "fix(): deleted unused files", "chore(Template.tsx): clean up"),
            ("fix", "feat(): enhancement", "feat():  enhancement", "fix: bugs fixing", "First commit", "chore: sync changes"),
            ("Version", "chore: set version 4.1.14-SNAPSHOT", "Update latest version in antora.yml", "feat(): update version", "chore: upgrade DS version",
             "chore: new Qa version", "fixing version number so that build can pass", "chore(deps): update @platform/web-bankerise-ui to version 1.0.15",
             "chore(mobile): bump @platform/react-native-bankerise-ui to 1.1.70"),
            ("change: branch for gitlab-ci", "Make sure build passes", "chore: fix build issues", "try to fix ci", "dummy commit", "test deploy",
             "Update .gitlab-ci.includes.yml", "fix(ci): change wget to curl", "chore(cicd): added nexus publish job", "ci : fix backend build"),
            ("Update docs - revert to latest", "chore: docs and whats new", "Doc release note", "Edit CHANGELOG.md", "fix(): fix changelog",
             "feat(docs): added antora documentation site", "chore(doc): add transaction workflow sequence diagram"),
            ("lint", "fix(lint): lint all applications", "fix lint"),
            ("chore: sync changes with develop", "chore: merge conflicts", "fix: rebase regression", "rebase issues"),
            ("release: corporate v1.3.7", "release: 1.1.10-SNAPSHOT", "release: corporate v1.4.1-ALPHA3")]
        self.assertEqual(len(pats), 3 + len(left_out))
        for pat, subjects in zip(pats[3:], left_out):
            for s in subjects:
                self.assertEqual(ex(s), pat, s)
        for s in ("fix: bankerise about controller keycloak version", "fix(): fix about controller from patch 4.2.2",
                  "chore: update Java version to 21", "chore: update Java version to 21 and increment version to 4.3.6-SNAPSHOT",
                  "fix(): version 4.1.2 and fix gate-way", "fix(chakra-react-select): upgrade version to 5.0.2",
                  "feat(): rebase with develop + correct unit test", "feat(): resolve conflict + fix unit test",
                  "feat(): resolve conflict and merge with develop branch PTFM-1725", "feat(): merge groups",
                  "feat(PTFM-2609): update ci configuration", "feat(): fix integration test PTFM-2370",
                  "chore: fix bo sonar conflicting with BE", "Feature/fix patch 4.2.3", "fix(): fix version", "Feature/ptfm 1537",
                  "style(otp-modal): better OTP Modal", "build: dependency upgrades. spring boot 3.1.2 and other",
                  # a ticket in the message keeps the commit
                  "docs: customer devices management concept PTFM-2854", "docs(release_note): file upload  ptfm-2932",
                  "test(PTFM-4019): add a one-command runner", "feat(PTFM-418): enhancement", "feat(): fix and enhancement PTFM-2381",
                  "feat(): resolve git comments  PTFM-2462", "feat(PTFM-3369): fixing tests",
                  # mixed messages, or ones that say what changed
                  "docs: fixing some docs and made some sonar fixes", "docs: removing passwords",
                  "docs: list database indices style: enhance code style", "test: evaluate segment parameters feat: prepare base cache module",
                  "test: remove unused dependency", "test: create and update policy", "chore: fix sonar security hotspot",
                  "fix(process): enhancements", "feat(): revert", "fix: undo sonar fixes causing regression",
                  "feat(): removes unused flowable remote idm implementation", "fix: remove unused process endpoints",
                  # product changes that only look like noise
                  "feat(): update version of the keycloak client PTFM-12", "fix: version of the api in the swagger page", "chore(deps): update spring-boot to 3.2.1",
                  "fix(docs-viewer): open the pdf in a new tab", "feat(ci-score): show the credit score", "fix: build the statement table",
                  "feat(lint): add a rule for unused variables in the editor", "fix: sync changes with develop PTFM-33", "feat(cicd): changelog generation PTFM-5",
                  "feat(docs): add guide PTFM-9", "fix: update docs table in the customer profile", "feat(): release notes screen"):
            self.assertIsNone(ex(s), s)

    def test_no_patterns_exclude_nothing(self):
        self.assertIsNone(excluder({})("chore: release 1.0.0"))

    def test_a_subject_naming_a_ticket_is_never_excluded(self):
        """EXC-14: the guard is in the code (dedup.ticketPatterns), not in each pattern: a squash commit named like a merge,
        or a docs commit, that names a ticket in any spelling is kept; the same subjects without a ticket are excluded."""
        ex = excluder({"excludePatterns": ["^Merge branch '", "^docs:"]}, Tickets([r"(?i)\b((?:ABC|XY)[-_ ]\d+)\b"]))
        for s in ("Merge branch 'feature/ABC-1653' into 'support/4.1.x'", "docs: guide abc 12", "docs(XY_3): api"):
            self.assertIsNone(ex(s), s)
        for s in ("Merge branch 'develop' into 'main'", "docs: guide", "docs: SHA-256 notes"):
            self.assertIsNotNone(ex(s), s)


class TicketsTest(unittest.TestCase):
    def test_only_the_projects_own_prefixes_are_tickets(self):
        t = Tickets([r"\b((?:PTFM|SHWRT)-\d+)\b"])
        self.assertEqual(t.findall("fix(PTFM-12): SHA-256 and SL-16 for SHWRT-3, PTFM-12 again"), ["PTFM-12", "SHWRT-3", "PTFM-12"])
        self.assertEqual(t.findall("feat: ECDSA P-256, ORA-02264 and SPTFM-3470"), [])

    def test_several_patterns_and_a_pattern_without_a_group(self):
        t = Tickets([r"(?<=\bCU-)[a-z0-9]+\b", r"\b(BKR-\d+)\b"])
        self.assertEqual(t.findall("CU-869fmwng2 fix BKR-7"), ["869fmwng2", "BKR-7"])
        self.assertEqual(t.sub("", "CU-869fmwng2 fix BKR-7").split(), ["CU-", "fix"])

    def test_one_spelling_per_ticket(self):
        """GRP-11: letters, a separator and digits in any case become LETTERS-digits; any other ID is kept as written."""
        t = Tickets([r"(?i)\b((?:PTFM|SHWRT)[-_ ]\d+)\b", r"(?<=\bCU-)[a-z0-9]+\b"])
        self.assertEqual(t.findall("Feature/ptfm 2416, feat(PTFM_428): ptfm-12 for SHWRT-3, CU-ab12 and CU-869fmwng2"),
                         ["PTFM-2416", "PTFM-428", "PTFM-12", "SHWRT-3", "ab12", "869fmwng2"])

    def test_patterns_are_required_and_checked(self):
        for bad in (None, [], [""], "PTFM-1", [r"(a)(b)"]):
            with self.assertRaises(ValueError, msg=bad):
                Tickets(bad)
        with self.assertRaisesRegex(ValueError, "dedup.ticketPatterns"):
            Tickets([])

    def test_generic_config_has_no_default_pattern(self):
        self.assertEqual(CONFIG["dedup"]["ticketPatterns"], [])
        self.assertNotIn("ticketRegex", CONFIG["dedup"])


class GroupingTest(unittest.TestCase):
    def setUp(self):
        self.c = Changes(TICKET, 3, 120)

    def add(self, sha, subject, day=0, version="1.0.0"):
        return self.c.add(version, sha, "2026-01-01", day * DAY, subject, "fix", subject)[0]

    def test_ticket_or_message(self):
        a = self.add("a", "fix: PTX-1 login page")
        self.assertIs(a, self.add("b", "another text PTX-1", 900))
        x = self.add("x", "fix: keep the session alive")
        self.assertIs(x, self.add("y", "keep the session alive", 100))
        self.assertIsNot(x, self.add("z", "keep the session alive", 400))

    def test_short_message_needs_the_same_author_time(self):
        a = self.add("a", "backoffice", 1)
        self.assertIsNot(a, self.add("b", "backoffice", 2))
        self.assertIs(a, self.add("c", "backoffice", 1, "1.1.0"))
        self.assertEqual(a["also"], ["1.1.0"])

    def test_every_change_is_kept(self):
        for i in range(3):
            self.add(f"s{i}", "fix the sonar issues", i * 300)
        self.add("e", "")
        self.add("f", "")
        self.assertEqual(len(self.c.entries), 5)
        self.assertEqual(self.c.entries[-1]["title"], "(no commit message)")

    def test_message_never_joins_two_tickets_but_adds_a_missing_one(self):
        a = self.add("a", "PTX-1 fix the login page")
        self.assertIsNot(a, self.add("b", "PTX-2 fix the login page"))
        x = self.add("x", "speed up the search index")
        self.assertIs(x, self.add("y", "PTX-3 speed up the search index"))
        self.assertEqual(x["tickets"], ["PTX-3"])

    def test_commit_naming_a_second_ticket_keeps_both(self):
        a = self.add("a", "PTX-1 fix the login page")
        self.assertIs(a, self.add("b", "PTX-1 PTX-2 fix the lockout", 5))
        self.assertEqual(a["tickets"], ["PTX-1", "PTX-2"])
        self.assertIs(a, self.add("c", "PTX-2 more lockout work", 6))  # the new ticket now finds the change
        self.assertEqual(len(self.c.entries), 1)

    def test_every_distinct_subject_is_kept(self):
        a = self.add("a", "fix: PTX-1 login page")
        self.add("b", "another text PTX-1")
        self.add("c", "another text PTX-1")
        self.assertEqual(a["subjects"], ["fix: PTX-1 login page", "another text PTX-1"])

    def test_same_commit_in_two_ranges(self):
        a = self.add("a", "wip")
        self.assertIs(a, self.add("a", "wip", 0, "1.1.0"))
        self.assertEqual((a["commits"], a["also"]), (["a"], ["1.1.0"]))

    def test_commit_reapplied_by_a_bad_merge_is_one_change(self):
        """GRP-10: a rebase or re-merge gives the same commit a new sha but keeps its message and author time: one change,
        whatever the message length, however late the copy lands, with similarity on or off."""
        for similarity in (1.0, 0.9):
            self.c = Changes(TICKET, 3, 120, similarity)
            for msg in ("fix: keep the user session alive while idle", "wip"):
                a = self.c.add("1.0.0", msg + "1", "2026-01-01", 5 * DAY, msg, "fix", msg)[0]
                b = self.c.add("1.0.0", msg + "2", "2026-09-01", 5 * DAY, msg, "fix", msg)[0]  # committed months later
                self.assertIs(a, b, (similarity, msg))
                self.assertEqual((a["commits"], a["also"]), ([msg + "1", msg + "2"], []))
            self.assertEqual(len(self.c.entries), 2)


class SimilarityTest(unittest.TestCase):
    """SIM-01..05: dedup.similarity groups ticketless commits whose messages are close, not only equal."""

    def changes(self, similarity):
        self.c = Changes(TICKET, 3, 120, similarity)

    def add(self, sha, subject, day=0, version="1.0.0"):
        return self.c.add(version, sha, "2026-01-01", day * DAY, subject, "fix", subject)[0]

    def test_similar_message_joins(self):
        self.changes(0.9)
        a = self.add("a", "fix: keep the user session alive while idle")
        self.assertIs(a, self.add("b", "keep the user session alive when idle", 3, "1.1.0"))  # ratio 0.96
        self.assertEqual((a["commits"], a["also"]), (["a", "b"], ["1.1.0"]))

    def test_exact_only_at_one(self):
        self.changes(1.0)
        a = self.add("a", "fix: keep the user session alive while idle")
        self.assertIsNot(a, self.add("b", "keep the user session alive when idle", 3))
        self.assertIs(a, self.add("c", "Keep the user session alive while idle.", 4))  # same message once normalized

    def test_different_message_or_too_late_stays_apart(self):
        self.changes(0.9)
        a = self.add("a", "fix: keep the user session alive while idle")
        self.assertIsNot(a, self.add("b", "fix: show the account balance on login", 1))
        self.assertIsNot(a, self.add("c", "keep the user session alive when idle", 121))  # past subjectMaxDays

    def test_never_joins_two_tickets(self):
        self.changes(0.5)
        a = self.add("a", "PTX-1 keep the user session alive while idle")
        self.assertIsNot(a, self.add("b", "PTX-2 keep the user session alive when idle"))

    def test_most_similar_wins(self):
        """Two candidate changes (kept apart by their tickets): the ticketless commit joins the closer one."""
        self.changes(0.8)
        far = self.add("a", "PTX-1 keep the user session open while idle")
        near = self.add("b", "PTX-2 keep the user session alive while idle", 1)
        self.assertIsNot(far, near)
        self.assertIs(near, self.add("c", "keep the user session alive when idle", 2))  # ratios 0.865 and 0.96


class PortWordingTest(unittest.TestCase):
    """PW-01..04: a port worded "backport X to 4.1.x" joins the ticketless change of X months later, in either order."""
    ORIG = "feat: add correlation reference and max executions limit to OTP challenge"
    PORT = "feat(PTX-4161): backport OTP correlation reference and max executions limit to 4.1.x"
    FIX = "fix(PTX-4161): drop {channel} from correlation template and record resends atomically like develop"

    def run_it(self, order):
        c = Changes(TICKET, 3, 120, 0.7)
        subjects = {"orig": (self.ORIG, 0), "fix": (self.FIX, 208), "port": (self.PORT, 208)}
        es = {k: c.add(v, k, "2026-01-01", subjects[k][1] * DAY, subjects[k][0], "feat", subjects[k][0])[0] for k, v in order}
        return c, es

    def test_ported_after_the_original(self):
        c, es = self.run_it([("orig", "4.3.8"), ("fix", "4.1.x"), ("port", "4.1.x")])
        self.assertIs(es["orig"], es["port"])
        self.assertEqual(len(c.entries), 1)  # the ticket joined the fix to the port; the two changes became one
        self.assertEqual(sorted(c.entries[0]["commits"]), ["fix", "orig", "port"])

    def test_ported_before_the_original(self):
        c, es = self.run_it([("fix", "4.1.x"), ("port", "4.1.x"), ("orig", "4.3.8")])
        self.assertEqual(len(c.entries), 1)

    def test_a_plain_message_past_the_window_still_stays_apart(self):
        c = Changes(TICKET, 3, 120, 0.7)
        a = c.add("4.3.8", "a", "2026-01-01", 0, "feat: add correlation reference and max executions limit", "feat", "t")[0]
        b = c.add("4.1.x", "b", "2026-01-01", 208 * DAY, "feat: add correlation reference and max executions limit again", "feat", "t")[0]
        self.assertIsNot(a, b)

    def test_every_message_of_a_change_counts(self):
        c = Changes(TICKET, 3, 120, 0.9)
        a = c.add("1", "a", "2026-01-01", 0, "fix: PTX-7 something completely different here", "fix", "t")[0]
        c.add("1", "b", "2026-01-01", DAY, "fix: PTX-7 keep the user session alive when idle", "fix", "t")
        z = c.add("1", "z", "2026-01-01", 2 * DAY, "keep the user session alive when idle", "fix", "t")[0]
        self.assertIs(a, z)


class BackportsTest(unittest.TestCase):
    """SBP-01..04: a change on two lines is a backport by ticket, else (a commit without ticket) by a similar message."""
    LINES = {"1.0.1": "1.0", "1.1.0": "1.1"}

    def build(self, similarity, *commits):
        """commits: (sha, subject, version); history: each line reaches only its own commits."""
        c = Changes(TICKET, 3, 120, similarity)
        for n, (sha, subject, version) in enumerate(commits):
            e = c.add(version, sha, "2026-01-01", n * DAY, subject, "fix", subject)[0]
        history = {l: {sha for sha, _, v in commits if self.LINES[v] == l} for l in ("1.0", "1.1")}
        return c, e, history

    def test_by_ticket_whatever_the_wording(self):
        c, e, h = self.build(0.9, ("a", "PTX-1 fix the login page", "1.1.0"), ("b", "PTX-1 rework the token store", "1.0.1"))
        self.assertEqual(c.backports(e, self.LINES, h), {"1.0.1": ["1.1.0"]})

    def test_by_similar_message_without_ticket(self):
        c, e, h = self.build(0.9, ("a", "fix: keep the user session alive while idle", "1.1.0"),
                             ("b", "keep the user session alive when idle", "1.0.1"))
        self.assertEqual(len(c.entries), 1)
        self.assertEqual(c.backports(e, self.LINES, h), {"1.0.1": ["1.1.0"]})

    def test_one_commit_with_ticket_one_without(self):
        c, e, h = self.build(0.9, ("a", "fix the login page redirect", "1.1.0"), ("b", "PTX-1 fix the login page redirect", "1.0.1"))
        self.assertEqual((e["tickets"], c.backports(e, self.LINES, h)), (["PTX-1"], {"1.0.1": ["1.1.0"]}))

    def test_why_lines_explain_the_verdict(self):
        """RSN-01..03: the change keeps why each commit joined it and why it is, or is not, a backport."""
        c, e, h = self.build(0.9, ("a", "fix the login page redirect", "1.1.0"), ("b", "PTX-1 fix the login page redirect", "1.0.1"))
        why = []
        c.backports(e, self.LINES, h, why)
        self.assertTrue(any("joined - same message as a" in w for w in e["why"]), e["why"])
        self.assertTrue(any("one has a ticket" in w and "BACKPORT in 1.0.1 from 1.1.0" in w for w in why), why)
        h["1.1"].add("b")
        why = []
        c.backports(e, self.LINES, h, why)
        self.assertTrue(any("is in the history of line 1.1" in w for w in why), why)

    def test_why_names_the_closest_message_that_did_not_match(self):
        c = Changes(TICKET, 3, 120, 0.9)
        c.add("1.1.0", "a", "2026-01-01", 0, "add correlation reference and max executions limit to OTP challenge", "feat", "t")
        e, new = c.add("1.0.1", "b", "2026-01-02", DAY, "Add OTP: correlation reference and max executions limit backported to 4.1.x", "feat", "t")
        self.assertTrue(new)
        self.assertRegex(e["why"][0], r"new change - no ticket; closest message a: .* ratio 0\.\d\d < dedup\.similarity 0\.9")

    def test_message_with_three_new_words_still_finds_its_similar_change(self):
        """RSN-04: words no change has are not candidates; the 3 rarest words of the message are chosen among shared ones."""
        c = Changes(TICKET, 3, 120, 0.7)
        c.add("1.1.0", "a", "2026-01-01", 0, "add correlation reference and max executions limit to OTP challenge", "feat", "t")
        e, new = c.add("1.0.1", "b", "2026-01-02", DAY, "Add OTP: correlation reference and max executions limit backported to 4.1.x", "feat", "t")
        self.assertFalse(new)
        self.assertIn("similar message to a (ratio", e["why"][-1])

    def test_ticketed_change_and_similar_ticketless_change_merge(self):
        """RSN-08: a commit joining a change by ticket also matches a ticketless change by message: the two changes are one."""
        c = Changes(TICKET, 3, 120, 0.7)
        c.add("1.2.0", "a", "2026-01-01", 0, "add correlation reference and max executions limit to OTP challenge", "feat", "t")
        c.add("1.2.0", "x", "2026-01-01", 0, "unrelated cleanup of the report page", "feat", "t")
        c.add("1.1.0", "b", "2026-01-02", DAY, "PTX-1 drop channel from the correlation template and record resends", "fix", "t")
        e, new = c.add("1.1.0", "d", "2026-01-02", DAY, "PTX-1 backport OTP correlation reference and max executions limit to 1.1.x", "feat", "t")
        self.assertFalse(new)
        self.assertEqual(len(c.entries), 2)  # a + b + d merged, x
        self.assertEqual((e["tickets"], e["commits"], e["version"], e["also"]), (["PTX-1"], ["a", "b", "d"], "1.2.0", ["1.1.0"]))
        self.assertIs(c.by_sha["b"], e)
        self.assertIs(c.by_ticket["PTX-1"], e)
        self.assertTrue(any("merged into the change of a" in w for w in e["why"]), e["why"])
        e2, new2 = c.add("1.1.0", "f", "2026-01-03", 2 * DAY, "PTX-1 more work", "fix", "t")  # the lookups follow the merge
        self.assertIs(e2, e)

    def test_why_two_tickets_are_not_compared_by_message(self):
        c, e, h = self.build(0.9, ("a", "PTX-1 fix the login page redirect", "1.1.0"), ("b", "PTX-2 fix the login page redirect", "1.0.1"))
        self.assertEqual(len(c.entries), 2)
        self.assertIn("both changes have tickets", c.entries[1]["why"][0])

    def test_inherited_commit_is_not_a_backport(self):
        c, e, h = self.build(0.9, ("a", "PTX-1 fix the login page", "1.1.0"), ("b", "PTX-1 rework the token store", "1.0.1"))
        h["1.1"].add("b")  # the newer line reaches the older line's commit: merged forward, not ported
        self.assertEqual(c.backports(e, self.LINES, h), {})


class TagMasksTest(unittest.TestCase):
    """TAG-01: common.tag_masks hands each tag down its history, through merges, from rev-list --topo-order --parents."""

    def test_tags_reach_their_history_only(self):
        from common import tag_masks
        # a <- b <- c (tag 1.0.0) <- d (tag 1.0.1);  a <- e (side branch) merged by m into d's child f (tag 1.1.0); g: after every tag
        graph = "\n".join(["g f", "f d m", "m b e", "e a", "d c", "c b", "b a", "a"])
        masks = tag_masks(graph, ["c", "d", "f"])
        self.assertEqual({k: masks.get(k, 0) for k in "abcdefgm"},
                         dict(a=0b111, b=0b111, c=0b111, d=0b110, e=0b100, f=0b100, m=0b100, g=0))


class PipelineTest(unittest.TestCase):
    """fetch + process + render on a small repository: 1.0 (support branch) and develop (1.1)."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        repo = os.path.join(cls.dir, "repo")
        os.mkdir(repo)
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_AUTHOR_NAME="Ann Lee", GIT_AUTHOR_EMAIL="a@x.io", GIT_COMMITTER_NAME="Ann Lee", GIT_COMMITTER_EMAIL="a@x.io")
        clock = [1767225600]

        def git(*a):
            clock[0] += 60
            e = dict(env, GIT_COMMITTER_DATE=f"{clock[0]} +0000")
            if a[0] != "cherry-pick":  # a cherry-pick keeps the author date
                e["GIT_AUTHOR_DATE"] = e["GIT_COMMITTER_DATE"]
            return subprocess.run(["git", "-C", repo, *a], env=e, check=True, capture_output=True, text=True).stdout.strip()

        def commit(subject, pom=None):
            with open(os.path.join(repo, f"f{clock[0]}"), "w") as f:
                f.write(subject)
            if pom:
                with open(os.path.join(repo, "pom.xml"), "w") as f:
                    f.write(pom)
            git("add", "-A")
            git("commit", "-q", "-m", subject)
            return git("rev-parse", "HEAD")

        git("init", "-q", "-b", "develop")
        commit("start")
        git("tag", "0.9")
        commit("feat: PTX-1 inherited feature")
        git("branch", "support/1.0.x")
        port, short = commit("feat: redirect failed logins to their front"), commit("typo")
        for s in ("fix: PTX-2 original wording", "fix: PTX-1 follow-up on develop", "chore: tidy the build",
                  "chore(release): publish new version"):
            commit(s)
        git("checkout", "-q", "support/1.0.x")
        git("cherry-pick", port)
        git("cherry-pick", short)
        # a literal snapshot version on the support branch, spelled with a dot like retail's 1.2.x; a dependency snapshot (other line) comes first and is ignored
        commit("fix: PTX-2 ported with other words",
               "<project><dependency><version>9.9.9-SNAPSHOT</version></dependency><version>1.0.2.SNAPSHOT</version></project>")
        git("tag", "1.0.1")
        git("checkout", "-q", "-b", "hotfix")
        commit("fix: merged forward later")
        git("checkout", "-q", "support/1.0.x")
        git("merge", "-q", "--ff-only", "hotfix")
        # merged forward through its own branch, from the fork point, so develop does not inherit the ported commits
        git("checkout", "-q", "-b", "forward", "0.9")
        fwd = commit("fix: shared by a merge on both lines")
        for b in ("support/1.0.x", "develop"):
            git("checkout", "-q", b)
            git("merge", "-q", "--no-ff", "-m", "Merge forward", fwd)
        # a CI-friendly pom: the version is ${revision}, the snapshot lives in <revision>
        commit("feat: develop only", "<project><version>${revision}</version><properties><revision>1.1.0-SNAPSHOT</revision></properties></project>")
        # a branch of the test environment: no support line, ahead of develop
        git("checkout", "-q", "-b", "release/qa")
        commit("fix: PTX-2 checked on the qa environment")
        commit("feat: PTX-3 only on qa")

        cfg = json.loads(json.dumps(CONFIG))
        cfg.update(repo=repo, title="T")
        cfg["dedup"]["ticketPatterns"] = [PATTERN]
        cfg["paths"]["template"] = os.path.join(ROOT, "template", "changelog.html")
        cfg["versions"] = dict(tagGlob="1.*", tagRegex=r"1\.\d+\.\d+", closedLines={},
                               supportBranches=[dict(line="1.0", branch="support/1.0.x")],
                               develop={"version": DEV, "line": "1.1.x", "from": "1.0.1", "ref": "develop"},
                               environments=[{"version": QA, "line": "qa", "from": "1.0.1", "ref": "release/qa"}])
        cfg_file = os.path.join(cls.dir, "config.json")
        with open(cfg_file, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        trace = os.path.join(cls.dir, "trace.log")
        run_env = dict(env, CHANGELOG_CONFIG=cfg_file, CHANGELOG_VERBOSE="1", GIT_TRACE=trace, PYTHONIOENCODING="utf-8")
        cls.logs = ""
        for step in ("fetch", "process", "render"):
            if step == "render":  # AI results in paths.ai (what enrich writes), one of them for a ticketless chore in a release that also has tickets
                with open(os.path.join(cls.dir, "out", "changes.json"), encoding="utf-8") as f:
                    d = json.load(f)
                tidy = next(e for e in d["entries"] if e["ti"] == "tidy the build")
                with open(os.path.join(cls.dir, "out", "ai-data.jsonl"), "w", encoding="utf-8") as f:
                    for rec in (dict(id="PTX-2", desc="Text from the model.", tags=list(CONFIG["llm"]["changeTags"])[:1]),
                                dict(id="PTX-2", title="Fix Login: reworded by the model"),  # a later line adds to the same change
                                dict(id="commit:" + tidy["c"][0], title="Build Pipeline: ticketless title by the model",
                                     desc="Ticketless text from the model.")):
                        f.write(json.dumps(rec) + "\n")
                    f.write('{"id": "PTX-9", "desc": "cut sho')  # a run stopped while writing: the line is skipped
            r = subprocess.run([sys.executable, os.path.join(ROOT, "src", step + ".py")], env=run_env,
                               capture_output=True, text=True, encoding="utf-8")
            if r.returncode:
                raise AssertionError(f"{step}: {r.stdout}{r.stderr}")
            cls.logs += r.stdout
        with open(trace, encoding="utf-8") as f:
            cls.trace = f.read()
        with open(os.path.join(cls.dir, "out", "changes.json"), encoding="utf-8") as f:
            cls.doc = json.load(f)
        with open(os.path.join(cls.dir, "out", "changelog.html"), encoding="utf-8") as f:
            cls.html = f.read()

    def entry(self, text):
        return next(e for e in self.doc["entries"] if text in e["ti"])

    def test_snapshot_label_reads_revision_property(self):
        """SNAP-01/02/04/06: <revision> of a ${revision} pom, else the literal <version>; an environment keeps its own label."""
        snap = {r["v"]: r["snap"] for r in self.doc["releases"] if r["un"]}
        self.assertEqual(snap[DEV], "1.1.0-SNAPSHOT")             # not the guess 1.0.2-SNAPSHOT from develop.from 1.0.1
        self.assertEqual(snap["1.0.x (unreleased)"], "1.0.2-SNAPSHOT")
        self.assertEqual(snap[QA], QA)

    def test_no_patch_or_diff_command(self):
        self.assertIn("rev-list", self.trace)
        self.assertNotRegex(self.trace, r"patch-id|git (diff|format-patch|cherry)\b|git log .*( -p\b|--patch|--stat|--numstat)")

    def test_only_matching_commits_are_left_out(self):
        titles = [e["ti"] for e in self.doc["entries"]]
        self.assertIn("tidy the build", titles)
        self.assertNotIn("publish new version", titles)
        self.assertIn("    chore(release): publish new version", self.logs)

    def test_backports(self):
        for e in (self.entry("redirect failed logins"), self.entry("typo"),
                  next(e for e in self.doc["entries"] if e["k"] == ["PTX-2"])):
            self.assertEqual(e.get("bp"), {"1.0.1": [DEV]}, e["ti"])

    def test_inherited_and_merged_commits_are_not_backports(self):
        # PTX-1: the 1.0.1 commit is in develop's history; develop's follow-up is new work, not the source of a port
        ptx1 = next(e for e in self.doc["entries"] if e["k"] == ["PTX-1"])
        self.assertEqual((len(ptx1["c"]), ptx1.get("bp")), (2, None))
        for text in ("shared by a merge", "merged forward later", "develop only"):
            self.assertNotIn("bp", self.entry(text), text)

    def test_release_tags_of_changes(self):
        """TAG-02: each change lists the release tags holding one of its commits; [] while it is only on branches."""
        ptx1 = next(e for e in self.doc["entries"] if e["k"] == ["PTX-1"])
        self.assertEqual(ptx1["tg"], ["1.0.1"])                      # its first commit is in 1.0.1's history
        self.assertEqual(self.entry("redirect failed logins")["tg"], ["1.0.1"])   # through the cherry-pick on support
        for text in ("develop only", "merged forward later", "shared by a merge", "only on qa"):
            self.assertEqual(self.entry(text)["tg"], [], text)
        self.assertTrue(all("tg" in e for e in self.doc["entries"]))
        self.assertIn("release tags: ", self.logs)

    def test_histories_of_changes(self):
        """CMP-01: each change knows every release and branch whose history holds one of its commits, unreleased ones included."""
        names = [r["v"] for r in self.doc["releases"]]
        data = json.loads(re.search(r"const D=(.*);\n", self.html).group(1))
        self.assertNotIn('"h":', self.html)
        got = {e.get("ti0", e["ti"]): sorted([names[i] for i in data["meta"]["headSets"][s]] for s in e["hs"]) for e in data["entries"]}
        one = lambda text: next(v for k, v in got.items() if text in k)
        self.assertEqual(one("only on qa"), [[QA]])
        self.assertEqual(one("merged forward later"), [["1.0.x (unreleased)"]])
        self.assertEqual(one("shared by a merge"), [["1.0.x (unreleased)", DEV, QA]])
        self.assertEqual(one("typo"), [["1.0.1", "1.0.x (unreleased)"], [DEV, QA]])  # cherry-picked: two commits

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_compare_versions(self):
        """CMP-02..07: Compare asks for the other version, shows what only one of the two histories has, and copies it."""
        r = self.run_page(r"""
const V="1.0.x (unreleased)",written=[],box=get("cols"),dlg=get("cmp"),names=l=>l.map(x=>(x.ids.map(t=>t.id).join()||x.ti)+(x.part?" partly in "+x.part:"")).sort();
Object.defineProperty(globalThis,"navigator",{value:{clipboard:{writeText:t=>{written.push(t);return Promise.resolve()}}},configurable:true});
dlg.showModal=()=>dlg.shown=true;dlg.close=()=>dlg.shown=false;
const sides=(a,b)=>{const c=compare(a,b);return Object.fromEntries(Object.entries(c).map(([k,l])=>[k,names(l)]))};
const res={buttons:[...box.innerHTML.matchAll(/data-cmp="([^"]*)"/g)].map(m=>m[1]).sort(),dev:sides("DEV",V),back:sides(V,"DEV"),tag:sides(V,"1.0.1"),self:sides("DEV","DEV")};
clicks.cols.forEach(f=>f({target:{closest:s=>s==="button[data-cmp]"?{dataset:{cmp:"DEV"}}:null}}));
res.asked=[dlg.shown,get("cmt").textContent,get("cmc").hidden,get("cmo").value];res.options=[...get("cmo").innerHTML.matchAll(/<option value="([^"]*)"/g)].map(m=>m[1]);
get("cmo").value=V;get("cmo").onchange();res.html=get("cmr").innerHTML;res.copy=get("cmc").hidden;get("cmc").onclick();res.md=written[0];
res.since=compareHtml(compare("QA","1.0.1"),"QA","1.0.1");
clicks.cmp.forEach(f=>f({target:{closest:s=>s==="[data-go]"?{}:null}}));res.closed=dlg.shown;
console.log(JSON.stringify(res));""".replace("DEV", DEV).replace('"QA"', json.dumps(QA)))
        self.assertEqual(r["buttons"], sorted(["1.0.1", "1.0.x (unreleased)", DEV, QA]))
        # PTX-1: 1.0.x has its first commit, not the follow-up; PTX-2, the login redirect and "typo" were ported (other commits)
        dev = {"a": ["PTX-1 partly in 1.0.2-SNAPSHOT", "Build Pipeline: ticketless title by the model", "develop only"],
               "b": ["merged forward later"], "ported": ["PTX-2", "redirect failed logins to their front", "typo"],
               "same": ["shared by a merge on both lines", "start"]}
        self.assertEqual(r["dev"], {k: sorted(v) for k, v in dev.items()})
        self.assertEqual(r["back"], {**r["dev"], "a": r["dev"]["b"], "b": r["dev"]["a"]})
        self.assertEqual((r["tag"]["a"], r["tag"]["b"]), (["merged forward later", "shared by a merge on both lines"], []))
        self.assertEqual((r["self"]["a"], r["self"]["b"], r["self"]["ported"]), ([], [], []))
        self.assertEqual(r["asked"], [True, "Compare 1.1.0-SNAPSHOT with", True, ""])
        self.assertEqual(r["options"], ["", QA, "1.0.x (unreleased)", "1.0.1"])
        self.assertFalse(r["copy"])
        for text in ("In 1.1.0-SNAPSHOT, not in 1.0.2-SNAPSHOT (3)", "In 1.0.2-SNAPSHOT, not in 1.1.0-SNAPSHOT (1)",
                     "In both, as different commits (ported) (3)", "partly in 1.0.2-SNAPSHOT", "5 in both"):
            self.assertIn(text, r["html"])
        self.assertTrue(r["md"].startswith("## 1.1.0-SNAPSHOT compared with 1.0.2-SNAPSHOT\n"), r["md"])
        self.assertIn("- **Merged forward later** (no ticket, commit ", r["md"])
        self.assertIn(f'since <button class="go" data-go="{DEV}"', r["since"])  # qa got it from develop: a link to that version
        self.assertFalse(r["closed"])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_no_compare_button_without_histories(self):
        """CMP-09: page data from an older fetch has no snapshot histories: no button instead of a wrong comparison."""
        data = json.loads(re.search(r"const D=(.*);\n", self.html).group(1))
        del data["meta"]["headSets"]
        for e in data["entries"]:
            del e["hs"]
        html = re.sub(r"const D=.*;\n", lambda m: "const D=" + json.dumps(data) + ";\n", self.html, count=1)
        self.assertEqual(self.run_page('const h=get("cols").innerHTML;console.log(JSON.stringify([h.includes("data-cpv"),h.includes("data-cmp")]));', html),
                         [True, False])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_share_link(self):
        """CPV-09..12: a copy offers a rentry.co link; only "Create link" sends the changelog, then opens the page in a new tab."""
        r = self.run_page(r"""
(async()=>{timers=[];const sent=[],tabs=[],copied=[],res={},wait=()=>new Promise(f=>setImmediate(f)),shown=()=>({text:get("shm").textContent,button:!get("shb").hidden,bar:!get("shr").hidden});
Object.defineProperty(globalThis,"navigator",{value:{clipboard:{writeText:t=>{copied.push(t);return Promise.resolve()}}},configurable:true});
globalThis.window={open:(u,t)=>{const w={u,t,opener:"page",location:{href:""},close(){w.closed=true}};tabs.push(w);return w}};
let answer={status:"200",content:"OK",url:"https://rentry.co/ab<c",edit_code:"k3y"};
globalThis.fetch=(u,o)=>{sent.push([u,o.method,Object.fromEntries(o.body)]);return answer instanceof Error?Promise.reject(answer):Promise.resolve({json:async()=>answer})};
clicks.cols.forEach(f=>f({target:{closest:s=>s==="button[data-cpv]"?{dataset:{cpv:"1.0.1"},closest:()=>null}:null}}));await wait();
res.offer=shown();res.before=[sent.length,tabs.length];get("shb").onclick();res.tabAtOnce=tabs.length;await wait();
res.sent=sent[0];res.same=sent[0][2].text===copied[0];res.tab=tabs[0];res.done=shown();res.links=get("shl").innerHTML;
const fail=async a=>{answer=a;offerLink({closest:()=>null},"## 1.0.1 (x)\n");get("shb").onclick();await wait();return {...shown(),closed:tabs.at(-1).closed,to:tabs.at(-1).location.href}};
res.refused=await fail({status:"400",content:"Invalid data",errors:"This field is required."});res.offline=await fail(new Error("Failed to fetch"));
res.odd=await fail({status:"200",url:"javascript:alert(1)"});res.kept=get("shl").innerHTML===res.links;
const n=sent.length;offerLink({closest:()=>null},"## A compared with B\n"+"x".repeat(200000));res.long=shown();res.longSent=sent.length-n;
get("shx").onclick();res.closed=get("shr").hidden;
console.log(JSON.stringify(res))})();""")
        self.assertRegex(r["offer"]["text"], r"^1\.0\.1 \([\d-]+\) copied\. Share it on rentry\.co\? Anyone with the link can read it\.$")
        self.assertTrue(r["offer"]["button"] and r["offer"]["bar"])
        self.assertEqual(r["before"], [0, 0])  # a copy alone sends nothing
        self.assertEqual(r["tabAtOnce"], 1)    # before the answer, or the browser blocks the tab
        self.assertEqual(r["sent"][:2], ["https://rentry.co/api/new", "POST"])
        self.assertEqual(r["sent"][2]["metadata"], "OPTION_DISABLE_SEARCH_ENGINE = true")
        self.assertTrue(r["same"])
        self.assertEqual((r["tab"]["location"]["href"], r["tab"]["opener"]), ("https://rentry.co/ab<c", None))
        self.assertEqual((r["done"]["button"], r["done"]["bar"]), (False, True))
        self.assertIn('href="https://rentry.co/ab&lt;c"', r["links"])
        self.assertIn("edit code <code>k3y</code>", r["links"])
        for key, why in (("refused", "This field is required."), ("offline", "Failed to fetch"), ("odd", "unexpected answer")):
            self.assertEqual(r[key], {"text": f"No link created: {why}", "button": True, "bar": True, "closed": True, "to": ""}, key)
        self.assertTrue(r["kept"])
        self.assertIn("Too long for a rentry.co link: 200,021 characters, the limit is 200,000.", r["long"]["text"])
        self.assertEqual((r["long"]["button"], r["longSent"], r["closed"]), (False, 0, True))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_page_restores_release_tags(self):
        """TAG-04: the page data holds each distinct tag list once (meta.tagSets); the page script gives every change its list back."""
        self.assertNotIn('"tg":', self.html)
        self.assertIn('"tagSets":', self.html)
        tips = self.run_page(r"""const tips=[];
for(const m of get("cols").innerHTML.matchAll(/data-ix="(\d+)"/g)){
 over({target:{closest:()=>({dataset:{ix:m[1]},getBoundingClientRect:()=>({left:0,right:0,top:0})})}});tips.push(tip.innerHTML)}
console.log(JSON.stringify(tips));""")
        released = [t for t in tips if 'In 1 release tag: <button class="go" data-go="1.0.1"' in t]
        self.assertTrue(any("redirect failed logins" in t.lower() for t in released), tips)
        self.assertTrue(any("develop only" in t.lower() and "In no release tag yet" in t for t in tips), tips)

    def test_environment_branch_has_its_own_column(self):
        qa = [r for r in self.doc["releases"] if r["line"] == "qa"]
        self.assertEqual([(r["v"], r.get("un")) for r in qa], [(QA, True)])
        self.assertEqual(self.entry("only on qa")["v"], QA)
        # its commits are not backports, and are not the source of one
        self.assertNotIn("bp", self.entry("only on qa"))
        # what develop already lists stays on develop; the QA column shows only what is beyond it
        self.assertEqual((self.entry("develop only")["v"], self.entry("tidy the build")["v"]), (DEV, DEV))
        ptx2 = next(e for e in self.doc["entries"] if e["k"] == ["PTX-2"])
        self.assertEqual(ptx2.get("bp"), {"1.0.1": [DEV]})

    def run_page(self, js, html=None):
        script = re.search(r"<script>([\s\S]*?)</script>", html or self.html).group(1)
        f = os.path.join(self.dir, "whole.js")
        with open(f, "w", encoding="utf-8") as out:
            out.write(PAGE_JS + script + js)
        r = subprocess.run(["node", f], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_ai_labels_toggle(self):
        """Off: original titles, no AI tag, hover text or search hit; on again: the same page as before."""
        a, b, c = self.run_page(r"""
const snap=()=>{const h=get("cols").innerHTML;let tips="";
 for(const m of h.matchAll(/data-ix="(\d+)"/g)){over({target:{closest:()=>({dataset:{ix:m[1]},getBoundingClientRect:()=>({left:0,right:0,top:0})})}});tips+=tip.innerHTML}
 search("reworded by the model");const found=!get("cols").innerHTML.includes("No release matches");search("");
 return {h,tips,found,hidden:get("ai").hidden,pressed:get("ai").attrs["aria-pressed"]||"true"}};
const a=snap();get("ai").onclick();const b=snap();get("ai").onclick();
console.log(JSON.stringify([a,b,snap()]));""")
        self.assertFalse(a["hidden"])
        self.assertIn("reworded by the model", a["h"])
        self.assertIn('class="tg"', a["h"])
        self.assertIn("Text from the model.", a["tips"])
        self.assertTrue(a["found"])
        # the ticketless chore too
        self.assertIn("ticketless title by the model", a["h"])
        self.assertNotIn("Tidy the build", a["h"])
        self.assertIn("was: tidy the build", a["tips"])
        self.assertIn("Ticketless text from the model.", a["tips"])
        self.assertIn("Tidy the build", b["h"])
        for text in ("reworded by the model", "Text from the model.", "ticketless title by the model",
                     "Ticketless text from the model.", 'class="tg"', 'class="aib"'):
            self.assertNotIn(text, b["h"] + b["tips"])
        self.assertRegex(b["h"], "(?i)original wording|ported with other words")
        self.assertFalse(b["found"])
        self.assertEqual([x["pressed"] for x in (a, b, c)], ["true", "false", "true"])
        self.assertEqual((a["h"], a["tips"]), (c["h"], c["tips"]))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_ai_button_hidden_without_ai_text(self):
        data = json.loads(re.search(r"const D=(.*);\n", self.html).group(1))
        data["ai"] = {}
        for r in data["releases"]:
            for t in r["tickets"]:
                t["ti"] = t.pop("ti0", t["ti"])
        for e in data["entries"]:
            e["ti"] = e.pop("ti0", e["ti"])
        html = re.sub(r"const D=.*;\n", lambda m: "const D=" + json.dumps(data) + ";\n", self.html, count=1)
        self.assertTrue(self.run_page('console.log(JSON.stringify(get("ai").hidden));', html))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_version_click_goes_to_its_top(self):
        """The card when its topmost change is close below it, else that change; a version hidden by the search is shown first."""
        r = self.run_page(r"""
const near=go("1.0.1");gap=2000;const far=go("1.0.1"),dev=go("DEV"),h=get("cols").innerHTML;
const rows=[...h.matchAll(/<div data-ix="\d+"( id="t-1\.0\.1")?[^>]*grid-column:(\d+);grid-row:(\d+)/g)].map(m=>[!!m[1],+m[2],+m[3]]);
search("tidy the build");const gone=document.getElementById("c-1.0.1")===null,hidden=go("1.0.1");
console.log(JSON.stringify({near,far,dev,rows,gone,hidden,q:get("q").value,h,unknown:go("9.9.9")}));""".replace("DEV", DEV))
        self.assertEqual(r["near"], ["c-1.0.1", "start", "108px"])  # page header 50 + column header 50 + 8
        self.assertEqual(r["far"], ["t-1.0.1", "start", "108px"])
        self.assertEqual(r["dev"][0], "t-" + DEV)
        self.assertEqual((r["gone"], r["hidden"][0], r["q"], r["unknown"]), (True, "t-1.0.1", "", None))
        (_, col, row), = [x for x in r["rows"] if x[0]]
        head = int(re.search(r'id="c-1\.0\.1" style="grid-column:\d+;grid-row:(\d+)', r["h"]).group(1))
        self.assertEqual(row, min(y for _, x, y in r["rows"] if x == col and y > head))
        self.assertIn('<button class="go ver" data-go="1.0.1"', r["h"])
        self.assertIn('<button class="go gt" data-go="1.0.1"', r["h"])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_typing_renders_once(self):
        """The page is drawn once, after the typing stops; a version click meanwhile cancels the pending search."""
        r = self.run_page(r"""
timers=[];const all=get("cols").innerHTML;
for(const q of ["z","zz","zzzz"])search(q);
const before=get("cols").innerHTML===all,n=pending();flush();const none=get("cols").innerHTML.includes("No release matches");
search("");flush();const back=get("cols").innerHTML===all;
search("zzzz");go("1.0.1");
console.log(JSON.stringify({before,n,none,back,after:pending(),q:get("q").value}));""")
        self.assertEqual(r, {"before": True, "n": 1, "none": True, "back": True, "after": 0, "q": ""})

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_hover_card_is_built_once(self):
        """One card per change after a pause: not again inside it, not while scrolling, not for a change replaced by a render."""
        r = self.run_page(r"""
timers=[];let builds=0;
const item=()=>{const it={dataset:{ix:"0"},isConnected:true,contains:n=>n===it,getBoundingClientRect:()=>{builds++;return {left:0,right:0,top:0}}};return it};
const enter=it=>over({target:{closest:()=>it}}),leave=(it,to)=>out({target:{closest:()=>it},relatedTarget:to});
const res={},a=item(),b=item(),c=item();
enter(a);res.wait=builds;flush();res.open=[builds,tip.hidden];
leave(a,a);enter(a);res.inside=[builds,pending()];
leave(a,null);enter(a);flush();res.back=[builds,tip.hidden];
leave(a,null);flush();res.closed=tip.hidden;
tip.matches=()=>false;enter(b);winOn.scroll.forEach(f=>f());flush();res.scrolled=[builds,tip.hidden];
enter(b);flush();res.stopped=[builds,tip.hidden];
enter(c);c.isConnected=false;flush();res.replaced=builds;
console.log(JSON.stringify(res));""")
        self.assertEqual(r, {"wait": 0, "open": [1, False], "inside": [1, 0], "back": [1, False], "closed": True,
                             "scrolled": [1, True], "stopped": [2, False], "replaced": 2})

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_resize_runs_once_per_frame(self):
        n = self.run_page('timers=[];for(let i=0;i<5;i++)winOn.resize.forEach(f=>f());const n=pending();flush();'
                          'winOn.resize.forEach(f=>f());console.log(JSON.stringify([n,pending()]));')
        self.assertEqual(n, [1, 1])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_newest_change_is_on_top(self):
        """A change older than its version's range goes below the newer ones, shared changes stay on one row, real dates show."""
        def rel(v, line, date, frm):
            return dict(v=v, line=line, date=date, frm=frm, to=v, un=False, hf=False, snap=None, fk=None, n={}, tickets=[])

        def change(title, date, v="1.0.1", also=()):
            return dict(v=v, t="fix", k=[], ti=title, c=[title[:10]], d=date, a=list(also), au=[], s=[title])

        data = dict(meta={}, review=dict(versionMismatch=[]), sources=[], ai={},
                    releases=[rel("1.0.0", "1.0.x", "2026-01-10", "0.9"), rel("1.0.1", "1.0.x", "2026-02-10", "1.0.0"),
                              rel("1.1.0", "1.1.x", "2026-01-12", "1.0.0"), rel("1.1.1", "1.1.x", "2026-02-10", "1.1.0")],
                    entries=[change("ancient", "2026-01-05"), change("sharedold", "2026-01-04", also=["1.1.1"]),
                             change("boundary", "2026-01-10"), change("earliest", "2026-01-11"), change("middle", "2026-01-20"),
                             change("sharednew", "2026-02-01", also=["1.1.1"]), change("newest", "2026-02-10"),
                             change("other", "2026-01-15", "1.1.1")])
        html = re.sub(r"const D=.*;\n", lambda m: "const D=" + json.dumps(data) + ";\n", self.html, count=1)
        items = self.run_page(r"""
const h=get("cols").innerHTML;
console.log(JSON.stringify(h.split("<div data-ix=").slice(1).map(x=>({col:+x.match(/grid-column:(\d+)/)[1],row:+x.match(/grid-row:(\d+)/)[1],
  date:x.match(/class="idate">([^<]*)/)[1],ti:x.match(/class="tx">([^<]*)/)[1].toLowerCase(),top:(x.match(/ id="t-([^"]+)"/)||[])[1]}))));""", html)
        cols = {}
        for x in sorted(items, key=lambda x: x["row"]):
            cols.setdefault(x["col"], []).append(x)
        new, old = cols[2], cols[3]  # 1.1.x, then 1.0.x
        self.assertEqual([x["ti"] for x in new], ["sharednew", "other", "sharedold"])
        names = [x["ti"] for x in old]
        self.assertEqual(sorted(names), sorted(["newest", "sharednew", "middle", "sharedold", "earliest", "boundary", "ancient"]))
        # sharedold takes the lowest row that is in the range of both versions (2026-01-13)
        self.assertEqual(names, ["newest", "sharednew", "middle", "sharedold", "earliest", "boundary", "ancient"])
        self.assertEqual([x["ti"] for x in items if x.get("top") == "1.0.1"], ["newest"])
        self.assertEqual({x["date"] for x in items if x["ti"] == "sharedold"}, {"2026-01-04"})
        for t in ("sharednew", "sharedold"):
            self.assertEqual(len({x["row"] for x in items if x["ti"] == t}), 1, t)
        self.assertEqual(len({(x["col"], x["row"]) for x in items}), len(items))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_click_shows_a_change_with_its_backports(self):
        """A click keeps the change and its backports, on one row even when no date fits all their versions; then everything is back."""
        def rel(v, line, date, frm, tickets=()):
            return dict(v=v, line=line, date=date, frm=frm, to=v, un=False, hf=False, snap=None, fk=None, n={}, tickets=list(tickets))

        def change(title, date, v, also=()):
            return dict(v=v, t="fix", k=[], ti=title, c=[title.replace(" ", "")], d=date, a=list(also), au=[], s=[title],
                        dv={v: date, **{a: "2026-05-0%d" % i for i, a in enumerate(also, 1)}}, bp={v: list(also)} if also else {})

        ported = dict(change("ported", "2026-01-04", "1.0.0", ["1.2.1", "1.3.0"]), ti="ported by the model", ti0="ported")
        data = dict(meta={}, review=dict(versionMismatch=[]), sources=[], ai={},
                    releases=[rel("1.0.0", "1.0.x", "2026-01-10", "0.9"), rel("1.0.1", "1.0.x", "2026-02-10", "1.0.0"),
                              rel("1.1.0", "1.1.x", "2026-03-01", "1.0.0"), rel("1.2.0", "1.2.x", "2026-04-01", "1.1.0"),
                              rel("1.2.1", "1.2.x", "2026-06-01", "1.2.0"), rel("1.3.0", "1.3.x", "2026-07-01", "1.2.0")],
                    entries=[ported, change("lonely", "2026-01-05", "1.0.0"), change("else", "2026-02-20", "1.1.0"),
                             change("remote passcode screen", "2026-05-20", "1.2.1"), change("remote passcode email", "2026-05-21", "1.2.1")])
        html = re.sub(r"const D=.*;\n", lambda m: "const D=" + json.dumps(data) + ";\n", self.html, count=1)
        r = self.run_page(r"""
const page=()=>get("cols").innerHTML,box=()=>page().split("<div data-ix=").slice(1).map(x=>({ix:+x.match(/^"(\d+)"/)[1],
 col:+x.match(/grid-column:(\d+)/)[1],row:+x.match(/grid-row:(\d+)/)[1],date:x.match(/class="idate">([^<]*)/)[1],
 ti:[...x.matchAll(/class="tx">([^<]*)/g)].map(m=>m[1].toLowerCase())}));
const click=(ti,{link,li}={})=>{const b=box().find(b=>b.ti.includes(ti)),kids=[0,1],it={dataset:{ix:String(b.ix)}};
 kids.forEach((_,i)=>kids[i]={parentNode:{children:kids}});
 clicks.cols.forEach(f=>f({target:{closest:s=>s===".it"?it:s==="a,button"?link||null:s===".mg li"&&li!==undefined?kids[li]:null}}))};
const vers=()=>[...page().matchAll(/id="c-([^"]+)"/g)].map(m=>m[1]).sort(),lines=()=>[...page().matchAll(/id="h-([^"]+)"/g)].map(m=>m[1]);
const all=page(),P="ported by the model",res={hidden:[get("all").hidden]};
scrollY=700;click(P);res.ported={box:box(),vers:vers(),lines:lines(),ticks:/class="(tick|ruler|lstart)/.test(page())};res.hidden.push(get("all").hidden);
get("ai").onclick();res.noAi=box().map(b=>b.ti[0]);get("ai").onclick();
click(P);res.again=[page()===all,scrollY,get("all").hidden];
click("lonely");res.lonely=[box().map(b=>b.ti[0]),vers()];docOn.keydown({key:"Escape"});res.esc=page()===all;
click("lonely");get("all").onclick();res.button=page()===all;
click("lonely",{link:{}});selected="some text";click("lonely");selected="";res.ignored=page()===all;
click("remote passcode email");res.group=box().map(b=>b.ti);get("all").onclick();
click("remote passcode email",{li:0});res.one=box().map(b=>b.ti);get("all").onclick();
search("backport");const found=page();click(P);res.search=box().length;click(P);res.kept=page()===found;
click(P);search("");res.typed=page()===all;
click(P);go("1.1.0");res.version=page().includes('id="c-1.1.0"')&&get("all").hidden;
console.log(JSON.stringify(res));""", html)
        self.assertEqual(r["hidden"], [True, False])
        self.assertEqual([(b["ti"], b["col"], b["date"].strip()) for b in sorted(r["ported"]["box"], key=lambda b: b["col"])],  # columns side by side, newest line first
                         [(["ported by the model"], c, d) for c, d in ((2, "2026-05-02"), (3, "2026-05-01"), (4, "2026-01-04"))])
        self.assertEqual(len({b["row"] for b in r["ported"]["box"]}), 1)
        self.assertEqual((r["ported"]["vers"], r["ported"]["lines"]), (["1.0.0", "1.2.1", "1.3.0"], ["1.3.x", "1.2.x", "1.0.x"]))
        self.assertFalse(r["ported"]["ticks"])  # no date scale: the boxes are not at their dates
        self.assertEqual(r["noAi"], ["ported"] * 3)  # the AI labels switch keeps the change shown
        self.assertEqual(r["again"], [True, 700, True])
        self.assertEqual(r["lonely"], [["lonely"], ["1.0.0"]])
        self.assertEqual((r["esc"], r["button"], r["ignored"]), (True, True, True))
        self.assertEqual(r["group"], [["remote passcode email", "remote passcode screen"]])
        self.assertEqual(r["one"], [["remote passcode email"]])
        self.assertEqual((r["search"], r["kept"], r["typed"], r["version"]), (3, True, True, True))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_search_finds_every_commit(self):
        """hit(x,q) finds each commit by its full subject and its hash, also under a ticket."""
        data = re.search(r"const D=.*\n", self.html).group(0)
        body = re.search(r"// topics \(config[\s\S]*?(?=\nfunction txt\(x\))", self.html).group(0)
        search = re.search(r"// every commit can be found[\s\S]*?\nconst hit=.*", self.html).group(0)
        js = data + "const esc=s=>String(s),tagsOf=()=>[];const byV={};D.entries.forEach(e=>(byV[e.v]=byV[e.v]||[]).push(e));\n" + body + "\n" + search + """
const items=D.releases.flatMap(r=>changes(r));
console.log(JSON.stringify(D.entries.flatMap(e=>[...e.s,...e.c]).filter(q=>!items.some(x=>hit(x,q.toLowerCase())))));"""
        f = os.path.join(self.dir, "search.js")
        with open(f, "w", encoding="utf-8") as out:
            out.write(js)
        r = subprocess.run(["node", f], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [])
        self.assertIn("fix: PTX-1 follow-up on develop", [s for e in self.doc["entries"] for s in e["s"]])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_page_lists_every_change_and_marks_backports(self):
        """changes(r) of the rendered page: ticketless changes of any type show beside tickets, backports are marked per version."""
        data = re.search(r"const D=.*\n", self.html).group(0)
        body = re.search(r"// topics \(config[\s\S]*?(?=\nfunction txt\(x\))", self.html).group(0)
        js = data + """
const esc=s=>String(s);const byV={};D.entries.forEach(e=>(byV[e.v]=byV[e.v]||[]).push(e));
""" + body + """
console.log(JSON.stringify(Object.fromEntries(D.releases.map(r=>[r.v,
  changes(r).map(x=>({ti:x.ti,ids:x.ids.map(t=>t.id),marked:bpTag(x).includes("backport")}))]))));"""
        f = os.path.join(self.dir, "page.js")
        with open(f, "w", encoding="utf-8") as out:
            out.write(js)
        r = subprocess.run(["node", f], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        page = json.loads(r.stdout)
        for v, marked in (("1.0.1", True), (DEV, False)):
            for match in (lambda x: "redirect failed logins" in x["ti"], lambda x: x["ti"] == "typo", lambda x: x["ids"] == ["PTX-2"]):
                hits = [x for x in page[v] if match(x)]
                self.assertEqual([x["marked"] for x in hits], [marked], (v, page[v]))
            self.assertTrue([x for x in page[v] if x["ids"]], "each release also has tickets")
        self.assertIn("Build Pipeline: ticketless title by the model", [x["ti"] for x in page[DEV]])  # ticketless chore, AI title
        shown = {x["ti"] for xs in page.values() for x in xs}
        for e in self.doc["entries"]:
            if not e["k"] and e["ti"] != "tidy the build":
                self.assertIn(e["ti"], shown)

    def test_page_data_from_the_ai_file(self):
        """REN-01..03: render reads paths.ai (a later line adds to the same change, a cut line is skipped); a change typed
        "other" takes the type of its AI title's keyword; the page knows when it was built and the ticket patterns."""
        data = json.loads(re.search(r"const D=(.*);\n", self.html).group(1))
        self.assertEqual((data["ai"]["PTX-2"]["desc"], data["ai"]["PTX-2"]["title"]), ("Text from the model.", "Fix Login: reworded by the model"))
        self.assertNotIn("PTX-9", data["ai"])
        tidy = next(e for e in data["entries"] if e.get("ti0") == "tidy the build" or e["ti"] == "tidy the build")
        self.assertEqual(tidy["t"], "chore")  # "tidy the build" is "other"; its AI title starts with "Build"
        self.assertRegex(data["meta"]["generated"], r"^\d{4}-\d\d-\d\d \d\d:\d\d UTC$")
        self.assertEqual(data["meta"]["ticketPatterns"], [PATTERN])
        self.assertNotIn("firstFrom", data["meta"])


class FirstReleaseRangeTest(unittest.TestCase):
    """FF-01..02: there is no versions.firstFrom: the first release always starts at the root commit (the whole history)."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        repo = os.path.join(cls.dir, "repo")
        os.mkdir(repo)
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="Ann Lee",
                   GIT_AUTHOR_EMAIL="a@x.io", GIT_COMMITTER_NAME="Ann Lee", GIT_COMMITTER_EMAIL="a@x.io")
        git = lambda *a: subprocess.run(["git", "-C", repo, *a], env=env, check=True, capture_output=True, text=True).stdout.strip()
        git("init", "-q", "-b", "develop")
        for subject, tag in (("feat: initial project setup", "1.0.0-ALPHA1"), ("feat: first release feature", "1.0.0"),
                             ("feat: next feature", None)):
            with open(os.path.join(repo, subject[-5:]), "w") as f:
                f.write(subject)
            git("add", "-A"); git("commit", "-q", "-m", subject)
            if tag: git("tag", tag)
        cls.repo, cls.env = repo, env

    def run_steps(self, **versions):
        d = tempfile.mkdtemp(dir=self.dir)
        cfg = json.loads(json.dumps(CONFIG))
        cfg.update(repo=self.repo)
        cfg["dedup"]["ticketPatterns"] = [PATTERN]
        cfg["versions"] = dict(tagGlob="1.*", tagRegex=r"1\.\d+\.\d+", closedLines={}, supportBranches=[],
                               develop={"version": DEV, "line": "1.1.x", "from": "1.0.0", "ref": "develop"}, **versions)
        with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        for step in ("fetch", "process"):
            r = subprocess.run([sys.executable, os.path.join(ROOT, "src", step + ".py")], capture_output=True, text=True, encoding="utf-8",
                               env=dict(self.env, CHANGELOG_CONFIG=os.path.join(d, "config.json"), PYTHONIOENCODING="utf-8"))
            if r.returncode:
                raise AssertionError(f"{step}: {r.stdout}{r.stderr}")
        load = lambda name: json.load(open(os.path.join(d, "out", name), encoding="utf-8"))
        return load("raw-data.json"), load("changes.json")

    def subjects(self, raw, version):
        return [raw["commits"][h]["s"] for h in raw["rangeCommits"][version]]

    def test_the_first_release_has_the_whole_history(self):
        raw, doc = self.run_steps()
        self.assertEqual(self.subjects(raw, "1.0.0"), ["feat: first release feature", "feat: initial project setup"])
        first = next(r for r in raw["ranges"] if r["version"] == "1.0.0")
        self.assertEqual((first["frm"], first["fk"]), ("", None))
        self.assertNotIn("firstFrom", doc["meta"])
        self.assertEqual(self.subjects(raw, DEV), ["feat: next feature"])

    def test_first_from_is_ignored(self):
        """An old config that still sets versions.firstFrom: the first release still starts at the first commit."""
        raw, doc = self.run_steps(firstFrom="1.0.0-ALPHA1")
        self.assertEqual(self.subjects(raw, "1.0.0"), ["feat: first release feature", "feat: initial project setup"])
        self.assertNotIn("firstFrom", doc["meta"])


class ComponentTagTest(unittest.TestCase):
    """TAG-07..11: a tag off every branch whose pom is at another version's snapshot is no release; every other tag is."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        repo = os.path.join(cls.dir, "repo")
        os.mkdir(repo)
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="Ann Lee",
                   GIT_AUTHOR_EMAIL="a@x.io", GIT_COMMITTER_NAME="Ann Lee", GIT_COMMITTER_EMAIL="a@x.io")
        git = lambda *a: subprocess.run(["git", "-C", repo, *a], env=env, check=True, capture_output=True, text=True).stdout.strip()

        def commit(subject, version, tag=None, more=""):
            with open(os.path.join(repo, "pom.xml"), "w") as f:
                f.write(f'<project xmlns="http://maven.apache.org/POM/4.0.0"><version>{version}</version>{more}</project>')
            with open(os.path.join(repo, "log"), "a") as f:
                f.write(subject + "\n")
            git("add", "-A"); git("commit", "-q", "-m", subject)
            if tag: git("tag", tag)

        git("init", "-q", "-b", "develop")
        commit("feat: first release feature", "1.0.0", "1.0.0")
        git("checkout", "-q", "-b", "support/1.0.x")
        commit("fix: tagged after the version moved on", "1.0.2-SNAPSHOT", "1.0.1")
        commit("fix: PTX-2 pending work", "1.0.2-SNAPSHOT")
        git("checkout", "-q", "--detach")
        commit("Secured gateway 1.0.3", "1.0.2-SNAPSHOT", "1.0.3")
        revision = "<properties><revision>1.0.2-SNAPSHOT</revision></properties>"
        commit("Secured gateway 1.0.4", "${revision}", "1.0.4", revision)
        git("checkout", "-q", "--detach", "develop")
        commit("feat: tagged on its own snapshot", "1.1.0-SNAPSHOT", "1.1.0")
        commit("fix: release with a snapshot dependency", "1.1.1", "1.1.1",
               "<dependencies><dependency><version>9.9.9-SNAPSHOT</version></dependency></dependencies>")
        git("checkout", "-q", "develop")
        commit("feat: next feature", "1.2.0-SNAPSHOT")

        cfg = json.loads(json.dumps(CONFIG))
        cfg.update(repo=repo)
        cfg["dedup"]["ticketPatterns"] = [PATTERN]
        cfg["versions"] = dict(tagGlob="1.*", tagRegex=r"1\.\d+\.\d+", closedLines={},
                               supportBranches=[dict(line="1.0", branch="support/1.0.x")],
                               develop={"version": "1.2.0 (unreleased)", "line": "1.2.x", "from": "1.0.0", "ref": "develop"})
        with open(os.path.join(cls.dir, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        cls.logs = ""
        for step in ("fetch", "process"):
            r = subprocess.run([sys.executable, os.path.join(ROOT, "src", step + ".py")], capture_output=True, text=True, encoding="utf-8",
                               env=dict(env, CHANGELOG_CONFIG=os.path.join(cls.dir, "config.json"), PYTHONIOENCODING="utf-8"))
            if r.returncode:
                raise AssertionError(f"{step}: {r.stdout}{r.stderr}")
            cls.logs += r.stdout
        load = lambda name: json.load(open(os.path.join(cls.dir, "out", name), encoding="utf-8"))
        cls.raw, cls.doc = load("raw-data.json"), load("changes.json")

    def test_only_component_tags_are_skipped(self):
        self.assertEqual(self.raw["tags"], ["1.0.0", "1.0.1", "1.1.0", "1.1.1"])
        for t in ("1.0.3", "1.0.4"):
            self.assertIn(f"WARNING: tag {t} is not listed as a release: its pom.xml is at 1.0.2-SNAPSHOT", self.logs)
        self.assertEqual(self.logs.count("is not listed as a release"), 2)

    def test_the_pending_work_stays_on_the_snapshot(self):
        r = next(r for r in self.doc["releases"] if r["v"] == "1.0.x (unreleased)")
        self.assertEqual((r["frm"], r["snap"]), ("1.0.1", "1.0.2-SNAPSHOT"))
        pending = next(e for e in self.doc["entries"] if e["k"] == ["PTX-2"])
        self.assertEqual((pending["v"], pending["tg"]), ("1.0.x (unreleased)", []))
        self.assertFalse([e["ti"] for e in self.doc["entries"] if "Secured gateway" in e["ti"]])


class SquashAndBranchSubjectsTest(unittest.TestCase):
    """SQ-01..03: a squash commit named like a merge that names a ticket is kept, titled and typed from the first line
    of its body; "Feature/..." and "Bugfix/..." subjects take the type of their prefix; a real merge subject is excluded."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        repo = os.path.join(cls.dir, "repo")
        os.mkdir(repo)
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="Ann Lee",
                   GIT_AUTHOR_EMAIL="a@x.io", GIT_COMMITTER_NAME="Ann Lee", GIT_COMMITTER_EMAIL="a@x.io")
        git = lambda *a: subprocess.run(["git", "-C", repo, *a], env=env, check=True, capture_output=True, text=True).stdout.strip()
        git("init", "-q", "-b", "develop")
        for n, (msg, tag) in enumerate((("feat: first release feature", "1.0.0"),
                                        ("Merge branch 'feature/PTX-7' into 'develop'\n\nFeature/ptx 7 add the login page\n\nSee merge request !12", None),
                                        ("Feature/gw-device", None), ("Bugfix/login redirect", None),
                                        ("Merge branch 'develop' into 'main'", None))):
            with open(os.path.join(repo, f"f{n}"), "w") as f:
                f.write(msg)
            git("add", "-A"); git("commit", "-q", "-m", msg)
            if tag: git("tag", tag)
        d = os.path.join(cls.dir, "run")
        os.mkdir(d)
        cfg = json.loads(json.dumps(CONFIG))
        cfg.update(repo=repo)
        cfg["dedup"]["ticketPatterns"] = [r"(?i)\b((?:PTX|SHW)[-_ ]\d+)\b"]
        cfg["versions"] = dict(tagGlob="1.*", tagRegex=r"1\.\d+\.\d+", closedLines={}, supportBranches=[],
                               develop={"version": DEV, "line": "1.1.x", "from": "1.0.0", "ref": "develop"})
        with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        for step in ("fetch", "process"):
            r = subprocess.run([sys.executable, os.path.join(ROOT, "src", step + ".py")], capture_output=True, text=True, encoding="utf-8",
                               env=dict(env, CHANGELOG_CONFIG=os.path.join(d, "config.json"), PYTHONIOENCODING="utf-8"))
            if r.returncode:
                raise AssertionError(f"{step}: {r.stdout}{r.stderr}")
        cls.entries = {e["ti"]: e for e in json.load(open(os.path.join(d, "out", "changes.json"), encoding="utf-8"))["entries"] if e["v"] == DEV}

    def test_squash_commit_kept_with_its_ticket_and_body_title(self):
        e = self.entries["Feature/ptx 7 add the login page"]
        self.assertEqual((e["k"], e["t"]), (["PTX-7"], "feature"))

    def test_branch_style_subjects_typed_by_their_prefix(self):
        self.assertEqual(self.entries["Feature/gw-device"]["t"], "feature")
        self.assertEqual(self.entries["Bugfix/login redirect"]["t"], "fix")

    def test_merge_subject_without_ticket_excluded(self):
        self.assertEqual(sorted(self.entries), ["Bugfix/login redirect", "Feature/gw-device", "Feature/ptx 7 add the login page"])


if __name__ == "__main__":
    unittest.main()
