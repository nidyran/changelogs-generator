import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from enrich import title_prompt

T = {"ti": "fix lookup save", "t": "fix"}
INP = {"messages": "abc123 2024-06-05 fix(PTFM-1): save simple lookup value", "mrs": [{"title": "Fix lookups"}]}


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


if __name__ == "__main__":
    unittest.main()
