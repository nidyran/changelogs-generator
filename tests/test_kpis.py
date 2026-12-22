import json, os, re, shutil, subprocess, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from common import kpis


def rel(v, line, *ids, un=False):
    return {"v": v, "line": line, "un": un, "tickets": [{"id": i} for i in ids]}


def ent(v, keys, *shas, also=()):
    return {"v": v, "a": list(also), "k": list(keys), "c": list(shas)}


DATA = {"meta": {"commits": {"scanned": 10, "excluded": 4}},
        "releases": [rel("1.0.0", "1.0.x", "A-1"), rel("1.1.0", "1.1.x", "A-1", "A-2"), rel("1.2.0 (unreleased)", "1.2.x", "A-3", "A-2", un=True),
                     rel("qa", "qa", "A-4", un=True)],
        "entries": [ent("1.0.0", ["A-1"], "c1", "c2"), ent("1.1.0", ["A-2"], "c3", also=["1.0.0"]), ent("1.1.0", [], "c4"),
                    ent("1.2.0 (unreleased)", [], "c5", "c6", also=["qa"]), ent("qa", ["A-4"], "c7"),
                    ent("1.2.0 (unreleased)", ["A-2"], "c8", also=["1.1.0"]), ent("9.9.9", ["Z-1"], "c9")]}


class KpisTest(unittest.TestCase):
    def test_counts(self):
        k = kpis(DATA, {})
        self.assertEqual((k["tags"], k["lines"], k["tickets"]), (2, 4, 4))
        # the entry of a version outside the releases is left out
        self.assertEqual((k["commits"], k["linked"], k["changes"], k["changesLinked"]), (8, 5, 6, 4))

    def test_unreleased(self):
        """Only what no tag holds: A-2 / c8 are also in 1.1.0, so they are shipped already."""
        k = kpis(DATA, {})
        self.assertEqual((k["unreleasedChanges"], k["unreleasedTickets"]), (2, 2))
        self.assertEqual(k["unreleasedLines"], [["1.2.0 (unreleased)", 1], ["qa", 2]])

    def test_noise(self):
        k = kpis(DATA, {})
        self.assertEqual((k["scanned"], k["excluded"]), (10, 4))
        k = kpis({**DATA, "meta": {}}, {})  # changes written by an older process
        self.assertEqual((k["scanned"], k["excluded"]), (None, None))

    def test_llm_calls_summed_over_every_record(self):
        ai = {"A-1": {"calls": 3, "retries": 0}, "A-2": {"calls": 5, "retries": 2}, "commit:c4": {"desc": "old record"},
              "STALE-1": {"calls": 3}}
        k = kpis(DATA, ai)
        self.assertEqual((k["llmCalls"], k["llmRetries"], k["llmChanges"]), (11, 2, 3))

    def test_llm_calls_unknown_without_counts(self):
        k = kpis(DATA, {"A-1": {"desc": "x"}})
        self.assertEqual((k["llmCalls"], k["llmRetries"], k["llmChanges"]), (None, None, 0))

    def test_empty(self):
        k = kpis({"releases": [], "entries": []}, {})
        self.assertEqual((k["tags"], k["commits"], k["linked"], k["llmCalls"], k["unreleasedChanges"], k["scanned"]), (0, 0, 0, None, 0, None))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_page_tiles(self):
        html = open(os.path.join(ROOT, "template", "changelog.html"), encoding="utf-8").read()
        src = re.search(r"function kpiTiles[\s\S]*?\.join\(\"\"\)\}", html).group(0)
        k = kpis(DATA, {"A-1": {"calls": 1234, "retries": 1}})
        js = "const esc=s=>String(s);" + src + f"""
console.log(JSON.stringify([kpiTiles({json.dumps(k)},"ClickUp"),kpiTiles({json.dumps({**k, "llmCalls": None, "scanned": None})},"ClickUp"),kpiTiles(null)]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        full, unknown, none = json.loads(r.stdout)
        vals = re.findall(r"<b>(.*?)</b><span>(.*?)</span>", full)
        self.assertEqual(vals, [("2", "release tags"), ("8", "commits"), ("4", "ClickUp tickets"),
                                ("63%", "ClickUp link rate"), ("1,234", "LLM calls"), ("2", "unreleased changes"), ("40%", "noise filtered")])
        self.assertIn("5 of 8 commits name a ClickUp ticket; 4 of 6 changes (67%)", full)
        self.assertIn("2 changes (2 tickets) not in any tag yet\n1.2.0 (unreleased): 1 changes\nqa: 2 changes", full)
        self.assertIn("4 of 10 distinct commits scanned were excluded", full)
        self.assertIn("<b>n/a</b><span>LLM calls</span>", unknown)
        self.assertIn("<b>n/a</b><span>noise filtered</span>", unknown)
        self.assertEqual(none, "")


if __name__ == "__main__":
    unittest.main()
