import json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import enrich


def mr(iid, title="", description="", branch=""):
    return dict(iid=iid, title=title, state="merged", web_url=f"https://gl/mr/{iid}", description=description, source_branch=branch)


class MentionsTest(unittest.TestCase):
    def test_whole_id_only(self):
        self.assertTrue(enrich.mentions("PTFM-12", "fix(PTFM-12): login"))
        self.assertTrue(enrich.mentions("PTFM-12", "feature/PTFM-12-login-page"))
        self.assertTrue(enrich.mentions("PTFM-12", "PTFM-12"))
        self.assertFalse(enrich.mentions("PTFM-12", "fix(PTFM-123): login"))
        self.assertFalse(enrich.mentions("PTFM-12", "fix(SPTFM-12): login"))
        self.assertFalse(enrich.mentions("PTFM-12", ""))

    def test_bare_tracker_ids(self):
        self.assertTrue(enrich.mentions("869fmwng2", "CU-869fmwng2 fix"))
        self.assertFalse(enrich.mentions("869fmwng2", "CU-869fmwng2x fix"))


class MergeRequestsTest(unittest.TestCase):
    def setUp(self):
        self.calls, self.reply = [], []
        self.orig = enrich.run
        enrich.run = lambda args, *a, **k: (self.calls.append(args), json.dumps(self.reply))[1]

    def tearDown(self):
        enrich.run = self.orig

    def test_longer_ids_and_other_prefixes_are_not_kept(self):
        self.reply = [mr(1, "PTFM-12 login"), mr(2, "PTFM-123 other"), mr(3, "x", "fixes SPTFM-12"), mr(4, "x", branch="feature/PTFM-12-a")]
        self.assertEqual([m["iid"] for m in enrich.merge_requests("PTFM-12")], [1, 4])

    def test_fields_are_not_joined_into_a_false_match(self):
        self.reply = [mr(1, "see PTFM-1", "2 and more")]
        self.assertEqual(enrich.merge_requests("PTFM-12"), [])

    def test_asks_for_the_largest_page(self):
        enrich.merge_requests("PTFM-12")
        args = self.calls[0]
        self.assertEqual(args[args.index("--per-page") + 1], "100")


if __name__ == "__main__":
    unittest.main()
