import contextlib, io, json, os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import enrich
from common import ticketless

SHAS = ("aaa", "bbb", "ccc", "ddd", "eee")
PATTERNS = mock.patch.dict(enrich.CFG["dedup"], ticketPatterns=[r"\b([A-Z][A-Z0-9]*-\d+)\b"])  # config.json lists none


def full(sha):
    return sha * 4  # 12 chars: the data file keeps the first 10


def second(sha):
    return "f" + full(sha)  # the change's second commit


def entry(v, t, sha, *k, a=()):
    return dict(v=v, t=t, c=[full(sha)[:10], second(sha)[:10]], k=list(k), ti="title " + sha, a=list(a))


def doc():
    return dict(releases=[dict(v="1.0", tickets=[dict(id="A-1", ti="ticket", t="fix")]), dict(v="1.1", tickets=[])],
                entries=[entry("1.0", "fix", "aaa", "A-1"), entry("1.0", "chore", "bbb"), entry("1.1", "other", "ccc"),
                         entry("0.9", "fix", "ddd"), entry("0.9", "fix", "eee", a=["1.0"])])


def raw():
    """Two commits per change: "fix(A-1): <sha> one" and "<sha> two" with a body."""
    c = {}
    for s in SHAS:
        c[full(s)] = dict(s=f"fix(A-1): {s} one", b="")
        c[second(s)] = dict(s=f"{s} two", b="body " + s)
    return dict(commits=c)


class TicketlessTest(unittest.TestCase):
    def test_every_type_and_release(self):
        """Any type, also beside tickets; a change in no listed release is left out."""
        self.assertEqual(list(ticketless(doc())), [f"commit:{full(s)[:10]}" for s in ("bbb", "ccc", "eee")])


class EnrichTicketlessTest(unittest.TestCase):
    """enrich writes one JSON line per change to paths.ai, emptied when it starts (ENR-01..)."""

    def setUp(self):
        PATTERNS.start(); self.addCleanup(PATTERNS.stop)
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup)
        self.file = os.path.join(self.dir.name, "out", "ai-data.jsonl")

    def records(self):
        """-> the lines of paths.ai as (id, record) pairs, in file order."""
        if not os.path.exists(self.file):
            return []
        with open(self.file, encoding="utf-8") as f:
            return [(r.pop("id"), r) for r in map(json.loads, f)]

    def run_main(self, *args, titles=None, existing=None, commits=None):
        """-> ({id: record} from paths.ai after the run, the (system, user) prompts sent)."""
        prompts = []
        if existing is not None:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            with open(self.file, "w", encoding="utf-8") as f:
                f.write(existing)

        def complete(user, model, base, system=enrich.SYSTEM):
            prompts.append((system, user))
            if system in (enrich.SYSTEM, enrich.COMMIT_SYSTEM): return "A description.", "m"
            return ("Fix Login: it works" if system.startswith(enrich.TITLE_SYSTEM) else "backend"), "m"

        real_path = enrich.path
        with mock.patch.multiple(enrich, load_doc=lambda c: doc(), load_raw=lambda c: commits or raw(), load_titles=lambda c: dict(titles or {}),
                                 complete=complete, TAGS={"backend": ""},
                                 path=lambda c, k: self.file if k == "ai" else real_path(c, k)), \
                mock.patch.dict(enrich.LLM, delaySeconds=0), \
                mock.patch.object(sys, "argv", ["enrich.py", "--model", "m", "--workers", "1", *args]), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.out = out
            enrich.main()
        return dict(self.records()), prompts

    def test_description_title_and_tags(self):
        ai, prompts = self.run_main()
        keys = ["A-1"] + [f"commit:{full(s)[:10]}" for s in ("bbb", "ccc", "eee")]
        self.assertEqual([k for k, _ in self.records()], keys)  # tickets first, one line each
        for rec in ai.values():
            self.assertEqual((rec["desc"], rec["title"], rec["tags"]), ("A description.", "Fix Login: it works", ["backend"]))
        self.assertEqual(ai["commit:bbbbbbbbbb"]["inputs"], dict(commits=2, ticketTitle=False))

    def test_commit_only_prompts(self):
        """ENR-03: a change without a tracker title gets llm.commitOnlySystemPrompt and llm.commitOnlyRule; one with it does not."""
        with mock.patch.multiple(enrich, COMMIT_SYSTEM="ONLY COMMITS", COMMIT_RULE="NO GUESSING"):
            _, prompts = self.run_main(titles={"A-1": "Login fails"})
        by = lambda key: sorted(s for s, u in prompts if key in u)
        self.assertEqual(by("aaa one"), sorted([enrich.SYSTEM, enrich.TITLE_SYSTEM, enrich.TAGS_SYSTEM]))
        self.assertEqual(by("bbb one"), sorted(["ONLY COMMITS", enrich.TITLE_SYSTEM + "\nNO GUESSING", enrich.TAGS_SYSTEM + "\nNO GUESSING"]))

    def test_ticketless_prompt_has_every_commit_without_ticket_ids(self):
        _, prompts = self.run_main()
        users = {u for _, u in prompts}
        self.assertIn("Commit messages:\nfix: bbb one\n---\nbbb two\nbody bbb", users)
        self.assertFalse(any("A-1" in u for u in users))

    def test_same_prompt_for_the_three_calls(self):
        _, prompts = self.run_main()
        self.assertEqual(len([s for s, u in prompts if "bbb one" in u]), 3)
        self.assertEqual(len({u for _, u in prompts if "bbb one" in u}), 1)

    def test_tracker_title_in_the_ticket_prompt(self):
        ai, prompts = self.run_main(titles={"A-1": "Login fails"})
        self.assertIn("Ticket title: Login fails\n\nCommit messages:\nfix: aaa one\n---\naaa two\nbody aaa", {u for _, u in prompts})
        self.assertEqual(ai["A-1"]["inputs"], dict(commits=2, ticketTitle=True))
        self.assertFalse(any("Ticket title" in u for _, u in prompts if "bbb" in u))

    def test_change_without_commit_messages_skipped(self):
        ai, prompts = self.run_main(commits=dict(commits={}))
        self.assertEqual((ai, prompts), ({}, []))
        self.assertIn("4 skipped", self.out.getvalue())

    def test_previous_results_never_survive(self):
        """ENR-02: the file of a previous run is emptied; every change is sent again (the LLM proxy answers repeats)."""
        old = json.dumps(dict(id="A-1", desc="old", title="Fix Old: x", tags=["api"])) + "\n" + json.dumps(dict(id="GONE-9", desc="x")) + "\n"
        ai, prompts = self.run_main(existing=old)
        self.assertEqual(len(prompts), 12)  # 4 changes x description, title, tags
        self.assertEqual(ai["A-1"]["desc"], "A description.")
        self.assertNotIn("GONE-9", ai)

    def test_missing_inputs_stop(self):
        for data, rw, msg in ((dict(), raw(), "run process first"), (doc(), {}, "run fetch first")):
            with mock.patch.multiple(enrich, load_doc=lambda c: data, load_raw=lambda c: rw), \
                    mock.patch.object(sys, "argv", ["enrich.py", "--model", "m"]), \
                    self.assertRaisesRegex(SystemExit, msg):
                enrich.main()

    def test_removed_flags_are_refused(self):
        for flag in ("--force", "--force-titles", "--force-tags", "--no-titles", "--no-tags", "--dry-run", "--refresh-inputs", "A-1"):
            with self.assertRaises(SystemExit, msg=flag), contextlib.redirect_stderr(io.StringIO()):
                self.run_main(flag)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.run_main("--limit", "1")

    def test_log_shows_only_the_progress(self):
        """Between the two opening lines and the summary: done/total, one line per finished change; the details with --verbose."""
        self.run_main()
        lines = self.out.getvalue().splitlines()
        self.assertTrue(lines[0].startswith("4 change(s) to do: description, short title, tags each; written to "))
        self.assertEqual(lines[2:-1], ["1/4", "2/4", "3/4", "4/4"])
        self.assertTrue(lines[-1].startswith("done: 4 description(s)"))
        with mock.patch.object(enrich, "VERBOSE", True):
            self.run_main(titles={"A-1": "T"})
        self.assertIn("commit:bbbbbbbbbb: 2 commit(s), commit messages only; description + title + tags", self.out.getvalue())
        self.assertIn("A-1: 2 commit(s), ticket title; ", self.out.getvalue())
        self.assertIn("4/4", self.out.getvalue().splitlines())

    def test_failed_change_is_not_counted_as_done(self):
        """Its error is in the summary; what was written before the failing call is kept in the file."""
        with mock.patch.object(enrich, "short_title", side_effect=SystemExit("no base URL")):
            ai, _ = self.run_main()
        self.assertEqual(len(self.out.getvalue().splitlines()), 3)
        self.assertIn("4 failed (first: A-1: no base URL)", self.out.getvalue())
        self.assertEqual((ai["A-1"]["desc"], "title" in ai["A-1"]), ("A description.", False))

    def test_ctrl_c_stops_the_run(self):
        """Ctrl+C ends the waits between retries, so that no worker keeps the run alive."""
        self.addCleanup(enrich.STOP.clear)
        with mock.patch("concurrent.futures.wait", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_main()
        self.assertTrue(enrich.STOP.is_set())


if __name__ == "__main__":
    unittest.main()
