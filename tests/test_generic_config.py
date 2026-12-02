import json, os, re, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "template", "changelog.html")


class ExampleConfigTest(unittest.TestCase):
    """config.json is a generic example; product settings (title, tracker, topics, tags) are config, not code."""

    def setUp(self):
        self.cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))

    def test_product_settings_are_config(self):
        self.assertTrue(self.cfg["title"])
        self.assertIn("{id}", self.cfg["tracker"]["taskUrl"])
        self.assertTrue(self.cfg["topics"])
        for name, rx in self.cfg["topics"].items():
            re.compile(rx, re.I)  # the page compiles the same source with RegExp(rx, "i")
        self.assertTrue(self.cfg["llm"]["changeTags"])
        self.assertIn("trackerNotes", self.cfg["paths"])
        self.assertIn("{id}", self.cfg["tracker"]["api"]["url"])
        self.assertIn("trackerCache", self.cfg["paths"])
        self.assertNotIn("aiCache", self.cfg["paths"])  # the AI results live in the data file's "ai" section

    def test_no_product_names_in_code(self):
        """The engine names no product or tracker: those come from the config."""
        for rel in ["changelog.py", "template/changelog.html", *(os.path.join("src", f) for f in os.listdir(os.path.join(ROOT, "src")) if f.endswith(".py"))]:
            text = open(os.path.join(ROOT, rel), encoding="utf-8").read().lower()
            for word in ("bankerise", "clickup", "flowable"):
                self.assertNotIn(word, text, f"{word!r} in {rel}")


class LocalConfigTest(unittest.TestCase):
    """changelog.py uses config.local.json when it exists, else config.json; --config wins over both."""

    def run_in(self, local, *args):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(os.path.join(ROOT, "changelog.py"), d)
            os.makedirs(os.path.join(d, "src"))
            open(os.path.join(d, "src", "render.py"), "w").write("import os; print('CFG=' + os.environ.get('CHANGELOG_CONFIG', ''))")
            if local:
                open(os.path.join(d, "config.local.json"), "w").write("{}")
            env = {k: v for k, v in os.environ.items() if k != "CHANGELOG_CONFIG"}
            r = subprocess.run([sys.executable, os.path.join(d, "changelog.py"), *args, "render"], capture_output=True, text=True, env=env, cwd=d)
            self.assertEqual(r.returncode, 0, r.stderr)
            return re.search(r"CFG=(.*)", r.stdout).group(1).strip(), d

    def test_local_config_preferred(self):
        cfg, d = self.run_in(True)
        self.assertEqual(os.path.basename(cfg), "config.local.json")

    def test_example_config_without_local(self):
        cfg, _ = self.run_in(False)
        self.assertEqual(cfg, "")  # common.config_path() then reads config.json

    def test_explicit_config_wins(self):
        cfg, _ = self.run_in(True, "--config", "other.json")
        self.assertEqual(os.path.basename(cfg), "other.json")


class PageFromConfigTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_topics_and_title_from_meta(self):
        html = open(TEMPLATE, encoding="utf-8").read()
        src = (re.search(r"const vnum=.*\nconst cmp=.*\n", html).group(0) + re.search(r"const range=.*\n.*\n.*\n", html).group(0)
               + re.search(r"const TOPICS=.*\nconst topic=.*\n", html).group(0))
        js = """const h1={textContent:"Changelog"},document={title:"Changelog",getElementById:()=>h1};
const D={releases:[{v:"1.0.0"},{v:"1.1.0"}],meta:{title:"Acme Changelog",topics:{"API":"api\\\\b|endpoint","UI":"screen"}}};
""" + src + """
console.log(JSON.stringify([h1.textContent,document.title,topic("New endpoint for orders"),topic("Login SCREEN"),topic("misc")]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), ["Acme Changelog: 1.0.0 → 1.1.0", "Acme Changelog 1.0.0 → 1.1.0", "API", "UI", "Other"])


if __name__ == "__main__":
    unittest.main()
