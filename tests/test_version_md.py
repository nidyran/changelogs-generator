import json, os, re, shutil, subprocess, unittest

TEMPLATE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "template", "changelog.html")


def run(release, items, ai, gl="https://gl/x"):
    return call("versionMd", release, items, ai, gl)


def call(name, *args):
    html = open(TEMPLATE, encoding="utf-8").read()
    src = "\n".join(re.search(p, html).group(0) for p in (r"const cap=.*", r"const HEAD=[\s\S]*?\nconst versionMd=.*",
                                                          r"const both=[\s\S]*?(?=\nfunction compareHtml)"))
    js = src + f"\nprocess.stdout.write({name}({','.join(map(json.dumps, args))}));"
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise AssertionError(r.stderr)
    return r.stdout


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class VersionMarkdownTest(unittest.TestCase):
    """"Copy changelog" on a version box: the version's changes as Markdown."""

    def test_tickets_ticketless_and_types(self):
        items = [
            {"ti": "fix login: token kept", "t": "fix", "ids": [{"id": "PTFM-1", "u": "https://cu/t/PTFM-1"}]},
            {"ti": "Add Search: date filter", "t": "feature",
             "ids": [{"id": "PTFM-2", "u": "https://cu/t/PTFM-2"}, {"id": "PTFM-3", "u": ""}]},
            {"ti": "bump deps", "t": "chore", "ids": [], "es": [{"c": ["abcdef1234"]}], "c": "abcdef1234"},
            {"ti": "odd one", "ids": [], "c": "1111111111"},
        ]
        ai = {"PTFM-1": {"desc": "Login keeps\nthe token.", "tags": ["backend", "api"]},
              "PTFM-2": {"desc": "Search filters by date.", "tags": ["frontend"]},
              "PTFM-3": {"desc": "Search filters by date.", "tags": ["frontend", "api"]},
              "commit:abcdef1234": {"tags": ["infrastructure"]}}
        md = run({"v": "4.3.4", "date": "2025-10-20"}, items, ai)
        self.assertEqual(md, "\n".join([
            "## 4.3.4 (2025-10-20)",
            "",
            "### Features",
            "",
            "- **Add Search: date filter** ([PTFM-2](https://cu/t/PTFM-2), PTFM-3)",
            "  Search filters by date.",  # the same description of two tickets once
            "  Tags: `frontend`, `api`",
            "",
            "### Fixes",
            "",
            "- **Fix login: token kept** ([PTFM-1](https://cu/t/PTFM-1))",
            "  Login keeps the token.",
            "  Tags: `backend`, `api`",
            "",
            "### Chores",
            "",
            "- **Bump deps** (no ticket, commit [abcdef12](https://gl/x/-/commit/abcdef1234))",
            "  Tags: `infrastructure`",
            "",
            "### Other",
            "",
            "- **Odd one** (no ticket, commit [11111111](https://gl/x/-/commit/1111111111))",
            "",
        ]))

    def test_snapshot_heading_and_no_ai(self):
        md = run({"v": "4.4.3 (unreleased)", "snap": "4.4.3-SNAPSHOT", "un": True, "date": "2026-12-04"},
                 [{"ti": "fix x", "t": "fix", "ids": [{"id": "A-1", "u": "u1"}]}], {}, gl="")
        self.assertTrue(md.startswith("## 4.4.3-SNAPSHOT (unreleased, last commit 2026-12-04)\n"))
        self.assertIn("- **Fix x** ([A-1](u1))\n", md)
        self.assertNotIn("Tags:", md)

    def test_empty_version(self):
        self.assertEqual(run({"v": "1.0.0", "date": "2024-01-01"}, [], {}), "## 1.0.0 (2024-01-01)\n\nNo changes.\n")

    def test_button_on_each_version_box(self):
        html = open(TEMPLATE, encoding="utf-8").read()
        self.assertIn('<button class="cpv" data-cpv="${esc(r.v)}"', html)
        self.assertIn("versionMd(r,CH[r.v]||(CH[r.v]=changes(r)),AI,GL)", html)

    def test_comparison(self):
        """CMP-08: both directions, each by type; a change the other version has in part says so; ported ones are only counted."""
        fix = {"ti": "fix x", "t": "fix", "ids": [{"id": "A-1", "u": "u1"}], "es": [], "part": "4.4.4-SNAPSHOT"}
        chore = {"ti": "bump deps", "t": "chore", "ids": [], "es": [{"c": ["abcdef1234"]}]}
        md = call("compareMd", {"a": [chore, fix], "b": [], "ported": [fix], "same": [fix, chore]}, "4.5.0-SNAPSHOT", "4.4.4-SNAPSHOT",
                  {"A-1": {"desc": "X works.", "tags": ["api"]}}, "")
        self.assertEqual(md, "\n".join([
            "## 4.5.0-SNAPSHOT compared with 4.4.4-SNAPSHOT",
            "",
            "Full git histories: 2 changes only in 4.5.0-SNAPSHOT, 0 only in 4.4.4-SNAPSHOT, 3 in both, 1 of them as different commits (ported).",
            "",
            "### In 4.5.0-SNAPSHOT, not in 4.4.4-SNAPSHOT (2)",
            "",
            "#### Fixes",
            "",
            "- **Fix x** ([A-1](u1); partly in 4.4.4-SNAPSHOT)",
            "  X works.",
            "  Tags: `api`",
            "",
            "#### Chores",
            "",
            "- **Bump deps** (no ticket, commit abcdef12)",
            "",
            "### In 4.4.4-SNAPSHOT, not in 4.5.0-SNAPSHOT (0)",
            "",
            "No changes.",
            "",
        ]))


if __name__ == "__main__":
    unittest.main()
