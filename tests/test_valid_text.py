import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from common import valid_text, ai_coverage


class ValidTextTest(unittest.TestCase):
    def test_plain_text(self):
        self.assertTrue(valid_text("Role search now works"))

    def test_safety_verdicts(self):
        self.assertFalse(valid_text('{"User Safety": "safe", "Response Safety": "safe"}'))
        self.assertFalse(valid_text('{"User Safety": "safe"}'))
        self.assertFalse(valid_text('  {"User Safety": "unsafe", "Safety Categories": "x"}\n'))

    def test_any_json_object(self):
        self.assertFalse(valid_text('{"title": "x"}'))

    def test_verdict_inside_text(self):
        self.assertFalse(valid_text('Answer: {"User Safety": "safe"'))

    def test_empty(self):
        self.assertFalse(valid_text(None))
        self.assertFalse(valid_text("   "))

    def test_brace_text_not_json(self):
        self.assertTrue(valid_text("{tenant} placeholder is now resolved in URLs"))

    def test_coverage_counts_verdict_as_missing(self):
        c = ai_coverage([{"v": "4.5.0", "tickets": [{"id": "A-1"}]}],
                        {"A-1": {"desc": '{"User Safety": "safe", "Response Safety": "safe"}'}})
        self.assertEqual(c["missing"], ["A-1"])


if __name__ == "__main__":
    unittest.main()
