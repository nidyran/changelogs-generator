import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import enrich
from changes import Tickets

TICKETS = Tickets([r"\b((?:PTX|SHW)-\d+)\b"])


def commits(*msgs):
    """{sha: commit} as fetch writes it in paths.raw: subject s, body b."""
    return {f"c{n}": dict(s=s, b=b) for n, (s, b) in enumerate(msgs)}


class WithoutTicketsTest(unittest.TestCase):
    """The prompt is the raw commit message without its ticket IDs."""

    def check(self, text, want):
        self.assertEqual(enrich.without_tickets(text, TICKETS), want)

    def test_scope_prefix_and_suffix(self):
        self.check("fix(PTX-1): save the lookup", "fix: save the lookup")
        self.check("PTX-1 - save the lookup", "save the lookup")
        self.check("PTX-1: save the lookup", "save the lookup")
        self.check("save the lookup (PTX-1)", "save the lookup")
        self.check("[PTX-1] save the lookup", "save the lookup")

    def test_lists_of_ids(self):
        self.check("feat(SHW-1/PTX-2): add export", "feat: add export")
        self.check("fix: SHW-3, PTX-4 both", "fix: both")
        self.check("fix: SHW-3 and PTX-4 both", "fix: both")

    def test_reference_lines_dropped(self):
        self.check("fix: save\n\nThe value was lost.\nRefs PTX-2", "fix: save\n\nThe value was lost.")
        self.check("fix: save\nCloses: PTX-2, SHW-9", "fix: save")

    def test_lines_without_ids_untouched(self):
        self.check("chore: bump  deps -\n  indented line", "chore: bump  deps -\n  indented line")

    def test_other_ids_kept(self):
        self.check("fix(ABC-1): keep it", "fix(ABC-1): keep it")


class MessagesTest(unittest.TestCase):
    """Commit messages carry no hash or date, and a message repeated by a backport is sent once."""

    def test_subject_and_body_in_order(self):
        c = commits(("fix(PTX-1): save", "body line"), ("refactor: other", ""))
        self.assertEqual(enrich.messages(["c0", "c1"], c, TICKETS), "fix: save\nbody line\n---\nrefactor: other")

    def test_backport_message_sent_once(self):
        c = commits(("fix(PTX-1): save", "b"), ("fix(PTX-1): other", ""), ("fix(PTX-1): save", "b"))
        self.assertEqual(enrich.messages(["c0", "c1", "c2"], c, TICKETS), "fix: save\nb\n---\nfix: other")

    def test_same_text_for_original_and_backported_commits(self):
        """Same message, other ticket ID (the backport's own ticket): the text sent is the same."""
        c = commits(("fix(PTX-1): save", ""), ("fix(SHW-7): save", ""))
        self.assertEqual(enrich.messages(["c0", "c1"], c, TICKETS), enrich.messages(["c0"], c, TICKETS))

    def test_no_or_unknown_commits(self):
        self.assertEqual(enrich.messages([], {}, TICKETS), "")
        self.assertEqual(enrich.messages(["nope"], commits(("x", "")), TICKETS), "")

    def test_truncated_at_max_text(self):
        c = commits(("a" * 30, ""))
        with mock.patch.object(enrich, "MAX_TEXT", 10):
            self.assertEqual(enrich.messages(["c0"], c, TICKETS), "a" * 10 + "\n... [truncated]")


if __name__ == "__main__":
    unittest.main()
