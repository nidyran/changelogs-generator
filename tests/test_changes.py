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
const els={},docOn={},winOn={},log=[];let gap=0,over=null,out=null,tip=null;
// timers run at once; with timers=[] they wait for flush()
let timers=null;
globalThis.setTimeout=f=>timers?timers.push(f):(f(),0);globalThis.clearTimeout=id=>{if(timers&&id)timers[id-1]=null};
globalThis.requestAnimationFrame=f=>setTimeout(f);
const pending=()=>timers.filter(Boolean).length,flush=()=>{const t=timers;timers=[];t.forEach(f=>f&&f())};
function el(id){const t={id,value:"",innerHTML:"",textContent:"",hidden:false,attrs:{},style:{setProperty(){}},offsetHeight:50,offsetWidth:100};
 return new Proxy(t,{get(t,k){if(k in t)return t[k];
  if(k==="setAttribute")return(n,v)=>t.attrs[n]=String(v);
  if(k==="addEventListener")return(n,f)=>{if(n==="mouseover")over=f;if(n==="mouseout")out=f};
  if(k==="querySelectorAll")return()=>[];
  if(k==="querySelector"||k==="closest")return()=>null;
  if(k==="getBoundingClientRect")return()=>({left:0,right:0,height:0,top:String(id).startsWith("t-")?gap:0});
  if(k==="scrollIntoView")return o=>log.push([id,o.block,t.style.scrollMarginTop]);
  return typeof k==="symbol"||/^on/.test(k)?undefined:()=>{}},set(t,k,v){t[k]=v;return true}})}
const get=id=>els[id]||(els[id]=el(id));
globalThis.document={title:"",body:el("body"),documentElement:el("html"),createElement:()=>tip=el("tip"),querySelector:get,
 getElementById:id=>/^[ct]-/.test(id)&&!get("cols").innerHTML.includes(`id="${id}"`)?null:get(id),addEventListener:(n,f)=>docOn[n]=f};
globalThis.innerHeight=900;globalThis.innerWidth=1400;globalThis.addEventListener=(n,f)=>(winOn[n]=winOn[n]||[]).push(f);globalThis.matchMedia=()=>({matches:false});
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


class TicketsTest(unittest.TestCase):
    def test_only_the_projects_own_prefixes_are_tickets(self):
        t = Tickets([r"\b((?:PTFM|SHWRT)-\d+)\b"])
        self.assertEqual(t.findall("fix(PTFM-12): SHA-256 and SL-16 for SHWRT-3, PTFM-12 again"), ["PTFM-12", "SHWRT-3", "PTFM-12"])
        self.assertEqual(t.findall("feat: ECDSA P-256, ORA-02264 and SPTFM-3470"), [])

    def test_several_patterns_and_a_pattern_without_a_group(self):
        t = Tickets([r"(?<=\bCU-)[a-z0-9]+\b", r"\b(BKR-\d+)\b"])
        self.assertEqual(t.findall("CU-869fmwng2 fix BKR-7"), ["869fmwng2", "BKR-7"])
        self.assertEqual(t.sub("", "CU-869fmwng2 fix BKR-7").split(), ["CU-", "fix"])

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

    def test_inherited_commit_is_not_a_backport(self):
        c, e, h = self.build(0.9, ("a", "PTX-1 fix the login page", "1.1.0"), ("b", "PTX-1 rework the token store", "1.0.1"))
        h["1.1"].add("b")  # the newer line reaches the older line's commit: merged forward, not ported
        self.assertEqual(c.backports(e, self.LINES, h), {})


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
        cfg["versions"] = dict(tagGlob="1.*", tagRegex=r"1\.\d+\.\d+", firstFrom="0.9", closedLines={},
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
            if step == "render":  # AI results in the changes file's "ai" section, one of them for a ticketless chore in a release that also has tickets
                data_file = os.path.join(cls.dir, "out", "changes.json")
                with open(data_file, encoding="utf-8") as f:
                    d = json.load(f)
                tidy = next(e for e in d["entries"] if e["ti"] == "tidy the build")
                d["ai"] = {"PTX-2": dict(title="Fix Login: reworded by the model", desc="Text from the model.",
                                         tags=list(CONFIG["llm"]["changeTags"])[:1]),
                           "commit:" + tidy["c"][0]: dict(title="Build Pipeline: ticketless title by the model", desc="Ticketless text from the model.")}
                with open(data_file, "w", encoding="utf-8") as f:
                    json.dump(d, f)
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


class FirstFromTest(unittest.TestCase):
    """FF-01..03: versions.firstFrom is optional; without it the first release starts at the root commit."""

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

    def test_without_first_from_the_first_release_has_the_whole_history(self):
        for versions in ({}, {"firstFrom": ""}):
            raw, doc = self.run_steps(**versions)
            self.assertEqual(self.subjects(raw, "1.0.0"), ["feat: first release feature", "feat: initial project setup"])
            first = next(r for r in raw["ranges"] if r["version"] == "1.0.0")
            self.assertEqual((first["frm"], first["fk"]), ("", None))
            self.assertEqual(doc["meta"]["firstFrom"], "")
            self.assertEqual(self.subjects(raw, DEV), ["feat: next feature"])

    def test_first_from_still_bounds_the_first_release(self):
        raw, doc = self.run_steps(firstFrom="1.0.0-ALPHA1")
        self.assertEqual(self.subjects(raw, "1.0.0"), ["feat: first release feature"])
        self.assertEqual(doc["meta"]["firstFrom"], "1.0.0-ALPHA1")


if __name__ == "__main__":
    unittest.main()
