import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import enrich
from enrich import prompt, work
from changes import Tickets

TICKETS = Tickets([r"\b((?:PTX|SHW)-\d+)\b"])


class PromptTest(unittest.TestCase):
    """One prompt for the description, title and tags calls: the ticket's tracker title when known, then the commits."""

    def test_ticket_title_first(self):
        self.assertEqual(prompt({"title": "Lookup values are not saved", "messages": "fix: save"}),
                         "Ticket title: Lookup values are not saved\n\nCommit messages:\nfix: save")

    def test_without_ticket_title(self):
        for inp in ({"messages": "fix: save"}, {"title": None, "messages": "fix: save"}, {"title": "", "messages": "fix: save"}):
            self.assertEqual(prompt(inp), "Commit messages:\nfix: save")

    def test_no_merge_request_or_description(self):
        p = prompt({"title": "T", "messages": "m", "mrs": [{"title": "MR"}], "tracker": {"desc": "D"}})
        self.assertNotIn("MR", p)
        self.assertNotIn("D", p.replace("Commit", ""))


class WorkTest(unittest.TestCase):
    """What each change sends: its commits as written by fetch (paths.raw), found by their 10-character prefix."""

    RAW = {"commits": {"1111111111aa": dict(s="fix(PTX-1): save", b=""), "2222222222bb": dict(s="fix(PTX-1): save on 1.2", b=""),
                       "3333333333cc": dict(s="chore: bump", b="body"), "4444444444dd": dict(s="chore: bump the lock", b="")}}
    DATA = dict(releases=[dict(v="1.0", tickets=[dict(id="PTX-1", ti="save", t="fix")])],
                entries=[dict(v="1.0", t="fix", k=["PTX-1"], c=["1111111111"], ti="save", a=[]),
                         dict(v="1.0", t="fix", k=["PTX-1"], c=["2222222222"], ti="save on 1.2", a=[]),
                         dict(v="1.0", t="chore", k=[], c=["3333333333", "4444444444"], ti="bump", a=[])])

    def test_ticket_uses_every_change_naming_it(self):
        w = work(self.DATA, self.RAW, {"PTX-1": "Saving fails"}, TICKETS)["PTX-1"]
        self.assertEqual((w["title"], w["commits"]), ("Saving fails", ["1111111111", "2222222222"]))
        self.assertEqual(w["messages"], "fix: save\n---\nfix: save on 1.2")

    def test_ticketless_change_uses_all_its_commits_and_no_title(self):
        w = work(self.DATA, self.RAW, {"commit:3333333333": "x"}, TICKETS)["commit:3333333333"]
        self.assertIsNone(w["title"])
        self.assertEqual(w["messages"], "chore: bump\nbody\n---\nchore: bump the lock")

    def test_unknown_ticket_title(self):
        self.assertIsNone(work(self.DATA, self.RAW, {}, TICKETS)["PTX-1"]["title"])


if __name__ == "__main__":
    unittest.main()
