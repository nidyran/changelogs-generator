import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import enrich


class TitlePatternTest(unittest.TestCase):
    def test_follows_pattern(self):
        self.assertTrue(enrich.title_ok("Fix Lookups: saving a value in a simple lookup works"))
        self.assertTrue(enrich.title_ok("Upgrade Spring Boot: the platform runs on Spring Boot 4"))
        self.assertTrue(enrich.title_ok("Speed up Back Office: lists load faster"))

    def test_no_keyword(self):
        self.assertFalse(enrich.title_ok("Lookups: saving works"))
        self.assertFalse(enrich.title_ok("Fixed Lookups: saving works"))

    def test_no_module_or_text(self):
        self.assertFalse(enrich.title_ok("Fix: saving works"))
        self.assertFalse(enrich.title_ok("Fix Lookups saving works"))
        self.assertFalse(enrich.title_ok("Fix Lookups:"))

    def test_prompt_lists_every_keyword(self):
        for k in enrich.TITLE_KEYWORDS:
            self.assertIn(f"- {k}: ", enrich.TITLE_SYSTEM)
        self.assertNotIn("{keywords}", enrich.TITLE_SYSTEM)


class ShortTitleTest(unittest.TestCase):
    def setUp(self):
        self.orig = enrich.complete

    def tearDown(self):
        enrich.complete = self.orig

    def run_with(self, replies):
        calls = []
        def fake(user, model, base, system):
            calls.append(user); return replies[len(calls) - 1], "m"
        enrich.complete = fake
        return enrich.short_title({"ti": "fix lookup", "t": "fix"}, {"messages": "x"}, None, "m", "b"), calls

    def test_good_title_one_call(self):
        (t, _), calls = self.run_with(["Fix Lookups: saving works"])
        self.assertEqual((t, len(calls)), ("Fix Lookups: saving works", 1))

    def test_off_pattern_asked_again(self):
        (t, _), calls = self.run_with(["Lookup saving works", "Fix Lookups: saving works"])
        self.assertEqual(t, "Fix Lookups: saving works")
        self.assertIn("does not follow", calls[1])

    def test_second_off_pattern_keeps_it(self):
        (t, _), calls = self.run_with(["Lookup saving works", "Saving lookups works"])
        self.assertEqual((t, len(calls)), ("Saving lookups works", 2))

    def test_worse_second_answer_ignored(self):
        long_ok = "Fix Lookups: " + "x" * 120
        (t, _), _ = self.run_with([long_ok, "too short, no pattern"])
        self.assertEqual(t, long_ok)

    def test_both_too_long_keeps_shorter(self):
        first, second = "Fix Lookups: " + "x" * 110, "Fix Lookups: " + "x" * 130
        (t, _), calls = self.run_with([first, second])
        self.assertEqual((t, len(calls)), (first, 2))
        self.assertIn("too long", calls[1])

    def test_rewrite_within_limit_wins(self):
        (t, _), _ = self.run_with(["Fix Lookups: " + "x" * 120, "Fix Lookups: saving works"])
        self.assertEqual(t, "Fix Lookups: saving works")

    def test_empty_rewrite_ignored(self):
        (t, _), _ = self.run_with(["Lookup saving works", ""])
        self.assertEqual(t, "Lookup saving works")


class TitleIssuesTest(unittest.TestCase):
    def test_fine(self):
        self.assertEqual(enrich.title_issues("Fix Lookups: saving works"), [])

    def test_too_long_and_off_pattern(self):
        t = "y" * (enrich.TITLE_MAX + 1)
        self.assertEqual(enrich.title_issues(t), [f"{len(t)} chars", "off pattern"])


if __name__ == "__main__":
    unittest.main()
