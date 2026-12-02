import contextlib, io, os, sys, unittest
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
    def setUp(self):
        PATTERNS.start(); self.addCleanup(PATTERNS.stop)

    def run_main(self, ai, *args, titles=None):
        """-> (the data file's "ai" section after the run, the (system, user) prompts sent)."""
        prompts = []

        def complete(user, model, base, system=enrich.SYSTEM):
            prompts.append((system, user))
            if system == enrich.SYSTEM: return "A description.", "m"
            return ("Fix Login: it works" if system == enrich.TITLE_SYSTEM else "backend"), "m"

        d = dict(doc(), ai=ai)
        with mock.patch.multiple(enrich, load_doc=lambda c: d, load_raw=lambda c: raw(), load_titles=lambda c: dict(titles or {}),
                                 save=mock.Mock(), complete=complete, TAGS={"backend": ""}), \
                mock.patch.dict(enrich.LLM, delaySeconds=0), \
                mock.patch.object(sys, "argv", ["enrich.py", "--model", "m", "--workers", "1", *args]), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.out = out
            enrich.main()
        return ai, prompts

    def test_description_title_and_tags(self):
        ai, prompts = self.run_main({})
        keys = ["A-1"] + [f"commit:{full(s)[:10]}" for s in ("bbb", "ccc", "eee")]
        self.assertEqual(list(ai), keys)  # tickets first
        for rec in ai.values():
            self.assertEqual((rec["desc"], rec["title"], rec["tags"]), ("A description.", "Fix Login: it works", ["backend"]))
        self.assertEqual({s for s, _ in prompts}, {enrich.SYSTEM, enrich.TITLE_SYSTEM, enrich.TAGS_SYSTEM})
        self.assertEqual(ai["commit:bbbbbbbbbb"]["inputs"], dict(commits=2, ticketTitle=False))

    def test_ticketless_prompt_has_every_commit_without_ticket_ids(self):
        _, prompts = self.run_main({})
        users = {u for _, u in prompts}
        self.assertIn("Commit messages:\nfix: bbb one\n---\nbbb two\nbody bbb", users)
        self.assertFalse(any("A-1" in u for u in users))

    def test_same_prompt_for_the_three_calls(self):
        _, prompts = self.run_main({})
        bbb = [s for s, u in prompts if "bbb one" in u]
        self.assertEqual(sorted(bbb), sorted([enrich.SYSTEM, enrich.TITLE_SYSTEM, enrich.TAGS_SYSTEM]))
        self.assertEqual(len({u for _, u in prompts if "bbb one" in u}), 1)

    def test_tracker_title_in_the_ticket_prompt(self):
        ai, prompts = self.run_main({}, titles={"A-1": "Login fails"})
        self.assertIn("Ticket title: Login fails\n\nCommit messages:\nfix: aaa one\n---\naaa two\nbody aaa", {u for _, u in prompts})
        self.assertEqual(ai["A-1"]["inputs"], dict(commits=2, ticketTitle=True))
        self.assertFalse(any("Ticket title" in u for _, u in prompts if "bbb" in u))

    def test_change_without_commit_messages_skipped(self):
        empty = dict(commits={})
        d = dict(doc(), ai={})
        with mock.patch.multiple(enrich, load_doc=lambda c: d, load_raw=lambda c: empty, load_titles=lambda c: {},
                                 save=mock.Mock(), complete=mock.Mock(side_effect=AssertionError("no call")), TAGS={"backend": ""}), \
                mock.patch.object(sys, "argv", ["enrich.py", "--model", "m", "--workers", "1"]), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            enrich.main()
        self.assertEqual(d["ai"], {})
        self.assertIn("4 skipped", out.getvalue())

    def test_missing_inputs_stop(self):
        for data, rw, msg in ((dict(), raw(), "run process first"), (doc(), {}, "run fetch first")):
            with mock.patch.multiple(enrich, load_doc=lambda c: data, load_raw=lambda c: rw), \
                    mock.patch.object(sys, "argv", ["enrich.py", "--model", "m"]), \
                    self.assertRaisesRegex(SystemExit, msg):
                enrich.main()

    def test_tags_already_cached(self):
        """A change that only had tags gets its description and title; its tags are kept."""
        ai, _ = self.run_main({"commit:bbbbbbbbbb": dict(tags=["api"])})
        self.assertEqual((ai["commit:bbbbbbbbbb"]["desc"], ai["commit:bbbbbbbbbb"]["tags"]), ("A description.", ["api"]))

    def test_complete_change_is_not_sent_again(self):
        ai = {i: dict(desc="d", title="t", tags=["backend"]) for i in ("A-1", "commit:bbbbbbbbbb", "commit:cccccccccc", "commit:eeeeeeeeee")}
        self.assertEqual(self.run_main(ai)[1], [])

    def test_removed_flags_are_refused(self):
        for flag in ("--force", "--force-titles", "--force-tags", "--no-titles", "--no-tags", "--dry-run", "--refresh-inputs", "A-1"):
            with self.assertRaises(SystemExit, msg=flag), contextlib.redirect_stderr(io.StringIO()):
                self.run_main({}, flag)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.run_main({}, "--limit", "1")

    def test_log_shows_only_the_progress(self):
        """Between the two opening lines and the summary: done/total, one line per finished change; the details with --verbose."""
        self.run_main({})
        lines = self.out.getvalue().splitlines()
        self.assertEqual(lines[2:-1], ["1/4", "2/4", "3/4", "4/4"])
        self.assertTrue(lines[-1].startswith("done: 4 description(s)"))
        with mock.patch.object(enrich, "VERBOSE", True):
            self.run_main({}, titles={"A-1": "T"})
        self.assertIn("commit:bbbbbbbbbb: 2 commit(s); description + title + tags", self.out.getvalue())
        self.assertIn("A-1: 2 commit(s), ticket title; ", self.out.getvalue())
        self.assertIn("4/4", self.out.getvalue().splitlines())

    def test_failed_change_is_not_counted_as_done(self):
        """Its error is in the summary."""
        with mock.patch.object(enrich, "short_title", side_effect=SystemExit("no base URL")):
            self.run_main({i: dict(desc="d", title="t", tags=["backend"]) for i in ("A-1", "commit:cccccccccc", "commit:eeeeeeeeee")})
        self.assertEqual(len(self.out.getvalue().splitlines()), 3)
        self.assertIn("1 failed (first: commit:bbbbbbbbbb: no base URL)", self.out.getvalue())

    def test_ctrl_c_stops_the_run(self):
        """Ctrl+C ends the waits between retries, so that no worker keeps the run alive."""
        self.addCleanup(enrich.STOP.clear)
        with mock.patch("concurrent.futures.wait", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_main({})
        self.assertTrue(enrich.STOP.is_set())


if __name__ == "__main__":
    unittest.main()
