import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from common import ai_coverage


def rel(v, *ids):
    return {"v": v, "tickets": [{"id": i} for i in ids]}


class AiCoverageTest(unittest.TestCase):
    def test_all_covered(self):
        c = ai_coverage([rel("4.0.0", "A-1", "A-2")], {"A-1": {"desc": "x"}, "A-2": {"desc": "y"}})
        self.assertEqual((c["covered"], c["total"], c["missing"]), (2, 2, []))

    def test_missing_and_empty_desc(self):
        c = ai_coverage([rel("4.0.0", "A-1", "A-2", "A-3")], {"A-1": {"desc": "x"}, "A-2": {"title": "t"}})
        self.assertEqual(c["missing"], ["A-2", "A-3"])
        self.assertEqual(c["per_release"], [("4.0.0", 1, 3)])

    def test_ticket_in_two_releases_counted_once(self):
        c = ai_coverage([rel("4.0.0", "A-1"), rel("4.1.0", "A-1", "A-2")], {"A-2": {"desc": "y"}})
        self.assertEqual((c["covered"], c["total"], c["missing"]), (1, 2, ["A-1"]))

    def test_unknown_ai_ids(self):
        c = ai_coverage([rel("4.0.0", "A-1")], {"A-1": {"desc": "x"}, "Z-9": {"desc": "z"}})
        self.assertEqual(c["unknown"], ["Z-9"])

    def test_empty(self):
        c = ai_coverage([], {})
        self.assertEqual((c["covered"], c["total"], c["missing"]), (0, 0, []))


if __name__ == "__main__":
    unittest.main()
