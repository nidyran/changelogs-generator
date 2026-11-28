import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import enrich
from enrich import title_prompt, prompt, tags_prompt

T = {"ti": "fix lookup save", "t": "fix"}
INP = {"messages": "abc123 2024-06-05 fix(ABC-1): save simple lookup value", "mrs": [{"title": "Fix lookups"}]}


class TitlePromptTest(unittest.TestCase):
    def test_commit_messages_sent_with_description(self):
        p = title_prompt(T, INP, "Saving now works.")
        self.assertIn("Commit messages:\nabc123", p)
        self.assertIn("Description of the change:\nSaving now works.", p)

    def test_commit_messages_sent_without_description(self):
        self.assertIn("Commit messages:", title_prompt(T, INP, None))

    def test_current_title_first_and_mr_title_kept(self):
        p = title_prompt(T, INP, None)
        self.assertTrue(p.startswith("Current title: fix lookup save"))
        self.assertIn("Merge request title: Fix lookups", p)

    def test_no_messages(self):
        self.assertNotIn("Commit messages:", title_prompt(T, {"mrs": []}, None))


class TrackerInPromptsTest(unittest.TestCase):
    """The issue-tracker ticket (tracker.py) goes to the description, title and tags prompts with the commits and MRs."""
    MR = dict(INP, mrs=[{"iid": 7, "state": "merged", "title": "Fix lookups", "description": ""}])
    TRK = dict(MR, tracker={"name": "Lookup values are not saved", "desc": "Saving a simple lookup fails with a 500."})

    def test_in_every_prompt(self):
        for p in (prompt(dict(T), self.TRK), title_prompt(T, self.TRK, None), tags_prompt(T, self.TRK)):
            self.assertIn(f"{enrich.TRACKER_NAME} ticket: Lookup values are not saved\nSaving a simple lookup fails with a 500.", p)
            self.assertIn("Commit messages:", p)

    def test_empty_description(self):
        p = prompt(T, dict(self.MR, tracker={"name": "N", "desc": ""}))
        self.assertIn(f"{enrich.TRACKER_NAME} ticket: N\n(no description)", p)

    def test_absent_without_tracker_data(self):
        for inp in (self.MR, dict(self.MR, tracker=None)):
            self.assertNotIn(" ticket: ", title_prompt(T, inp, None) + tags_prompt(T, inp) + prompt(T, inp))


if __name__ == "__main__":
    unittest.main()
