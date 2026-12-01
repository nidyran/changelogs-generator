import contextlib, io, os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import enrich
from common import ticketless
from enrich import wipe


def entry(v, t, sha, *k, a=()):
    return dict(v=v, t=t, c=[sha, sha + "x"], k=list(k), ti="title " + sha, a=list(a))


def doc():
    return dict(releases=[dict(v="1.0", tickets=[dict(id="A-1", ti="ticket", t="fix")]), dict(v="1.1", tickets=[])],
                entries=[entry("1.0", "fix", "aaa", "A-1"), entry("1.0", "chore", "bbb"), entry("1.1", "other", "ccc"),
                         entry("0.9", "fix", "ddd"), entry("0.9", "fix", "eee", a=["1.0"])])


class TicketlessTest(unittest.TestCase):
    def test_every_type_and_release(self):
        """Any type, also beside tickets; a change in no listed release is left out."""
        self.assertEqual(list(ticketless(doc())), ["commit:bbb", "commit:ccc", "commit:eee"])


class EnrichTicketlessTest(unittest.TestCase):
    def run_main(self, ai, *args, mrs=(), trk=None):
        """-> (the AI cache after the run, the prompts sent, the IDs searched with glab)."""
        prompts, searched = [], []

        def complete(user, model, base, system=enrich.SYSTEM):
            prompts.append((system, user))
            if system in (enrich.SYSTEM, enrich.COMMIT_ONLY_SYSTEM): return "A description.", "m"
            return ("Fix Login: it works" if system.startswith(enrich.TITLE_SYSTEM) else "backend"), "m"

        tracker = mock.Mock()
        tracker.return_value.get.return_value = trk
        with mock.patch.multiple(enrich, load_doc=lambda c: doc(), load_cache=lambda c: ai, save=mock.Mock(), save_cache=mock.Mock(),
                                 Tracker=tracker, complete=complete, TAGS={"backend": ""},
                                 merge_requests=lambda i: searched.append(i) or list(mrs), messages=lambda cs: "message of " + " ".join(cs)), \
                mock.patch.dict(enrich.LLM, delaySeconds=0), \
                mock.patch.object(sys, "argv", ["enrich.py", "--model", "m", "--workers", "1", *args]), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.out = out
            enrich.main()
        return ai, prompts, searched

    def test_description_title_and_tags(self):
        ai, prompts, searched = self.run_main({})
        self.assertEqual(list(ai), ["A-1", "commit:bbb", "commit:ccc", "commit:eee"])  # tickets first
        for rec in ai.values():
            self.assertEqual((rec["desc"], rec["title"], rec["tags"]), ("A description.", "Fix Login: it works", ["backend"]))
        self.assertEqual(searched, ["A-1"])
        self.assertIn("Commit messages:\nmessage of bbb", [u.split("\n\n")[-1] for s, u in prompts if s == enrich.COMMIT_ONLY_SYSTEM])
        # no merge request or tracker data for any of them, the ticket included: commit-only prompts everywhere
        self.assertEqual({s for s, _ in prompts}, {enrich.COMMIT_ONLY_SYSTEM, enrich.TITLE_SYSTEM + "\n" + enrich.COMMIT_ONLY_RULE,
                                                   enrich.TAGS_SYSTEM + "\n" + enrich.COMMIT_ONLY_RULE})

    def test_usual_prompts_with_a_merge_request_or_tracker_data(self):
        mr = dict(iid=1, title="MR", state="merged", description="")
        for mrs, trk in (([mr], None), ([], dict(name="N", desc="D"))):
            _, prompts, _ = self.run_main({}, "A-1", mrs=mrs, trk=trk)
            self.assertEqual([s for s, _ in prompts], [enrich.SYSTEM, enrich.TITLE_SYSTEM, enrich.TAGS_SYSTEM])

    def test_tags_already_cached(self):
        """A change that only had tags gets its description and title; its tags are kept."""
        ai, prompts, _ = self.run_main({"commit:bbb": dict(tags=["api"])}, "commit:bbb")
        self.assertEqual((ai["commit:bbb"]["desc"], ai["commit:bbb"]["tags"], len(prompts)), ("A description.", ["api"], 2))

    def test_complete_change_is_not_sent_again(self):
        ai = {"commit:bbb": dict(desc="d", title="t", tags=["backend"])}
        self.assertEqual(self.run_main(ai, "commit:bbb")[1], [])
        self.assertEqual(len(self.run_main(ai, "commit:bbb", "--force")[1]), 3)

    def old(self):
        return {i: dict(desc="old", model="o", title="Old", titleModel="o", tags=["backend"], tagsModel="o") for i in ("A-1", "commit:bbb", "GONE-1")}

    def test_force_wipes_the_cache(self):
        """A full run wipes every entry first, also of changes no longer listed."""
        seen = []
        with mock.patch.object(enrich, "wipe", side_effect=lambda ai, *a: (wipe(ai, *a), seen.append(dict(ai)))):
            ai, _, _ = self.run_main(self.old(), "--force")
        self.assertEqual(seen, [{}])
        self.assertEqual(list(ai), ["A-1", "commit:bbb", "commit:ccc", "commit:eee"])

    def test_force_wipes_only_the_selected_changes(self):
        for args in (["A-1"], ["--limit", "1"]):
            ai, _, _ = self.run_main(self.old(), "--force", *args)
            self.assertEqual((ai["A-1"]["desc"], ai["commit:bbb"], ai["GONE-1"]),
                             ("A description.", self.old()["commit:bbb"], self.old()["GONE-1"]), args)

    def test_failed_forced_change_keeps_no_old_text(self):
        """So that the next run without --force does it."""
        with mock.patch.object(enrich, "short_title", side_effect=RuntimeError("boom")):
            ai, _, _ = self.run_main(self.old(), "--force", "A-1")
        self.assertEqual((ai["A-1"]["desc"], "title" in ai["A-1"], "tags" in ai["A-1"]), ("A description.", False, False))

    def test_nothing_wiped(self):
        """Without --force, with --dry-run, with a bad llm.baseUrl; --no-titles and --no-tags keep what they skip."""
        self.assertEqual(self.run_main(self.old(), "A-1")[0], self.old())
        self.assertEqual(self.run_main(self.old(), "--force", "--dry-run")[0], self.old())
        ai = self.old()
        with self.assertRaises(SystemExit):
            self.run_main(ai, "--force", "--base-url", "${NO_SUCH_VARIABLE}:1/v1")
        self.assertEqual(ai, self.old())
        rec = self.run_main(self.old(), "--force", "--no-titles", "--no-tags", "A-1")[0]["A-1"]
        self.assertEqual((rec["desc"], rec["title"], rec["tags"]), ("A description.", "Old", ["backend"]))

    def test_log_shows_only_the_progress(self):
        """Between the two opening lines and the summary: done/total, one line per finished change; the details with --verbose."""
        self.run_main({})
        lines = self.out.getvalue().splitlines()
        self.assertEqual(lines[2:-1], ["1/4", "2/4", "3/4", "4/4"])
        self.assertTrue(lines[-1].startswith("done: 4 description(s)"))
        with mock.patch.object(enrich, "VERBOSE", True):
            self.run_main({})
        self.assertIn("commit:bbb: 0 MR, 1 commit(s) (commit-only prompts)", self.out.getvalue())
        self.assertIn("4/4", self.out.getvalue().splitlines())

    def test_failed_change_is_not_counted_as_done(self):
        """Its error is in the summary."""
        with mock.patch.object(enrich, "short_title", side_effect=SystemExit("no base URL")):
            self.run_main({}, "commit:bbb")
        self.assertEqual(len(self.out.getvalue().splitlines()), 3)
        self.assertIn("1 failed (first: commit:bbb: no base URL)", self.out.getvalue())

    def test_dry_run_shows_the_prompts(self):
        self.run_main({}, "commit:bbb", "--dry-run")
        self.assertIn("commit:bbb: 0 MR", self.out.getvalue())
        self.assertIn("--- title prompt", self.out.getvalue())
        self.assertNotIn("1/1", self.out.getvalue())

    def test_ctrl_c_stops_the_run(self):
        """Ctrl+C ends the waits between retries, so that no worker keeps the run alive."""
        self.addCleanup(enrich.STOP.clear)
        with mock.patch("concurrent.futures.wait", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_main({})
        self.assertTrue(enrich.STOP.is_set())


if __name__ == "__main__":
    unittest.main()
