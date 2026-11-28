import os, re, subprocess, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import common

REL = lambda t: re.fullmatch(r"4\.\d+\.\d+(\.\d{8})?", t) is not None
NOISE = lambda s: s.startswith("release ")


def fake_git(answers):
    """git(*args) -> the answer of the longest matching argument prefix; an Exception answer is raised."""
    def git(*a):
        hits = [p for p in answers if a[:len(p)] == p]
        if not hits: raise AssertionError(f"unexpected git call {a}")
        out = answers[max(hits, key=len)]
        if isinstance(out, Exception): raise out
        return out
    return git


class SpansTest(unittest.TestCase):
    def test_groups_by_line_in_version_order(self):
        self.assertEqual(common.spans(["4.3.12", "4.3.4", "4.4.0", "4.3.4.23102025", "4.3.10"]),
                         ["4.3.4 – 4.3.12", "4.4.0"])

    def test_empty(self):
        self.assertEqual(common.spans([]), [])


class LineageTest(unittest.TestCase):
    def test_forked_before_previous_head(self):
        git = fake_git({
            ("merge-base",): "55d2c0721cabcdef\n",
            ("rev-list",): "101\n",
            ("describe",): "4.3.3-356-g55d2c0721c\n",
            ("tag", "--merged"): "4.3.2\n4.3.3\n4.4.0\n",
            # 4.3.1 is before the base 4.3.3: left out; 4.3.5 only misses its release commit: left out
            ("tag", "-l"): "4.3.1\n4.3.2\n4.3.3\n4.3.4\n4.3.5\n4.3.12\n4.3.0-BETA\n4.4.0\n4.4.1\n",
            ("log", "--no-merges", "--format=%s"): "",
            ("log", "--no-merges", "--format=%s", "4.4.0..4.3.4"): "fix: lookups\n",
            ("log", "--no-merges", "--format=%s", "4.4.0..4.3.5"): "release 4.3.5\n",
            ("log", "--no-merges", "--format=%s", "4.4.0..4.3.12"): "fix: a\nfix: b\nrelease 4.3.12\n",
            ("log", "-1"): "2026-05-15\n"})
        self.assertEqual(common.lineage(git, "4.3.12", "4.4.0", REL, "4.*", NOISE),
                         dict(sha="55d2c0721c", date="2026-05-15", base="4.3.3", after=356, ahead=101, behind=2,
                              missing=["4.3.4 – 4.3.12"]))

    def test_previous_head_is_ancestor(self):
        git = fake_git({
            ("merge-base",): "4e61d0b07e999\n",
            ("rev-list",): "42\n",
            ("describe",): "4.3.11\n",
            ("tag", "--merged"): "4.3.10\n4.3.11\n",
            ("tag", "-l"): "4.3.10\n4.3.11\n4.3.12\n",
            ("log", "--no-merges"): "",
            ("log", "-1"): "2026-09-17\n"})
        f = common.lineage(git, "4.3.11", "4.3.12", REL, "4.*", NOISE)
        self.assertEqual((f["base"], f["after"], f["behind"], f["ahead"], f["missing"]), ("4.3.11", 0, 0, 42, []))

    def test_only_release_commit_left_out(self):
        # 4.3.8 forked from 4.3.7's history just before its release commit: nothing real is missing
        git = fake_git({
            ("merge-base",): "3df58d1269aa\n",
            ("rev-list",): "82\n",
            ("describe",): "4.3.3-250-g3df58d1269\n",
            ("tag", "--merged"): "4.3.3\n",
            ("tag", "-l"): "4.3.3\n4.3.7\n4.3.8\n",
            ("log", "--no-merges"): "release 4.3.7\n",
            ("log", "-1"): "2026-04-20\n"})
        f = common.lineage(git, "4.3.7", "4.3.8", REL, "4.*", NOISE)
        self.assertEqual((f["behind"], f["missing"]), (0, []))

    def test_no_release_tag_before_fork(self):
        git = fake_git({
            ("merge-base",): "03c12015b2aa\n",
            ("rev-list",): "2478\n",
            ("describe",): subprocess.CalledProcessError(128, "git describe"),
            ("tag",): "",
            ("log", "--no-merges"): "",
            ("log", "-1"): "2023-02-07\n"})
        f = common.lineage(git, "4.0.0-ALPHA1", "4.0.0", REL, "4.*", NOISE)
        self.assertEqual((f["base"], f["after"], f["ahead"]), (None, 0, 2478))

    def test_no_common_history(self):
        git = fake_git({("merge-base",): subprocess.CalledProcessError(1, "git merge-base")})
        self.assertIsNone(common.lineage(git, "a", "b", REL, "4.*"))


if __name__ == "__main__":
    unittest.main()
