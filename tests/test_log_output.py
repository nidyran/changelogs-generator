import json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))


def run_py(code, verbose):
    env = dict(os.environ, CHANGELOG_VERBOSE="1" if verbose else "0", PYTHONPATH=os.path.join(ROOT, "src"))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


class LogHelpersTest(unittest.TestCase):
    def test_eta_shows_progress_and_percent(self):
        import time, common
        self.assertEqual(common.eta(5, 5, time.monotonic()), "5/5 (100%)")
        self.assertTrue(common.eta(1, 4, time.monotonic() - 10).startswith("1/4 (25%), ~30s left"))

    def test_detail_and_capped_are_quiet_unless_verbose(self):
        code = "import common; common.detail('hidden line'); print(common.capped(range(12), 3))"
        quiet, loud = run_py(code, False), run_py(code, True)
        self.assertNotIn("hidden line", quiet)
        self.assertIn("... 9 more (--verbose lists all)", quiet)
        self.assertIn("hidden line", loud)
        self.assertIn("11]", loud)  # every item


class ParametersTest(unittest.TestCase):
    def run_all(self, *args, key="s3cret-key"):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(os.path.join(ROOT, "changelog.py"), d)
            shutil.copytree(os.path.join(ROOT, "src"), os.path.join(d, "src"), ignore=shutil.ignore_patterns("__pycache__"))
            open(os.path.join(d, "src", "render.py"), "w").write("print('render ran')")
            cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
            cfg["llm"]["temperature"] = 0.6
            json.dump(cfg, open(os.path.join(d, "cfg.json"), "w"))
            env = dict(os.environ, LLM_API_KEY=key, CHANGELOG_VERBOSE="0")
            r = subprocess.run([sys.executable, os.path.join(d, "changelog.py"), *args, "render"], capture_output=True, text=True, env=env, cwd=d, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout

    def test_parameters_are_logged_without_secrets(self):
        out = self.run_all("--config", "cfg.json")
        for text in ("parameters:", "command       render", "temperature 0.6", "maxTokens 2048", "key LLM_API_KEY set", "verbose       off", "ticketPatterns"):
            self.assertIn(text, out)
        self.assertNotIn("s3cret-key", out)

    def test_missing_key_is_reported_as_not_set(self):
        self.assertIn("key LLM_API_KEY not set", self.run_all("--config", "cfg.json", key=""))

    def test_verbose_flag(self):
        self.assertIn("verbose       on", self.run_all("--verbose", "--config", "cfg.json"))


if __name__ == "__main__":
    unittest.main()
