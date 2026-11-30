import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from enrich import tracker_data, prompt


class FakeTracker:
    def __init__(self, result=None, error=None):
        self.result, self.error = result, error

    def get(self, tid):
        if self.error:
            raise self.error
        return self.result


T = {"ti": "fix lookup save", "t": "fix"}
INP = {"messages": "abc123 2024-06-05 fix(ABC-1): save lookup", "mrs": [{"iid": 7, "state": "merged", "title": "Fix lookups", "description": None}], "commits": []}


class TrackerFallbackTest(unittest.TestCase):
    def test_data_returned(self):
        self.assertEqual(tracker_data(FakeTracker({"name": "N", "desc": "D"}), "ABC-1"), ({"name": "N", "desc": "D"}, None))

    def test_refused_gives_no_data_and_the_error(self):
        """A refused ticket (HTTP 401, no access to the Space) yields no data instead of stopping enrich."""
        data, err = tracker_data(FakeTracker(error=SystemExit("HTTP 401 You do not have access to this Space")), "ABC-1")
        self.assertIsNone(data)
        self.assertIn("401", str(err))

    def test_unreachable_gives_no_data(self):
        data, err = tracker_data(FakeTracker(error=RuntimeError("failed after 3 retries")), "ABC-1")
        self.assertIsNone(data)
        self.assertIsNotNone(err)

    def test_prompt_built_without_tracker_data(self):
        """The LLM prompt is still built from MRs and commits when the tracker gave nothing."""
        p = prompt(T, dict(INP, tracker=None))
        self.assertIn("Fix lookups", p)
        self.assertNotIn("ticket:", p)


if __name__ == "__main__":
    unittest.main()
