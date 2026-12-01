import os, re, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class RunAllTest(unittest.TestCase):
    """`all` runs every step in order in one command; its arguments go to enrich only; --no-enrich skips the tracker and LLM steps."""

    def run_cli(self, *args, fail=None):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(os.path.join(ROOT, "changelog.py"), d)
            os.makedirs(os.path.join(d, "src"))
            for step in ("extract", "build", "tracker", "enrich", "render"):
                code = f"import sys; print('RAN {step}', sys.argv[1:])" + ("; sys.exit(3)" if step == fail else "")
                open(os.path.join(d, "src", step + ".py"), "w").write(code)
            open(os.path.join(d, "config.local.json"), "w").write("{}")
            env = {k: v for k, v in os.environ.items() if k != "CHANGELOG_CONFIG"}
            r = subprocess.run([sys.executable, os.path.join(d, "changelog.py"), *args], capture_output=True, text=True, env=env, cwd=d)
            return r.returncode, re.findall(r"RAN (\w+) (\[.*\])", r.stdout), r.stdout

    def test_all_runs_every_step(self):
        rc, ran, out = self.run_cli("all")
        self.assertEqual(rc, 0, out)
        self.assertEqual([s for s, _ in ran], ["extract", "build", "tracker", "enrich", "render"])
        self.assertIn("== [5/5] render", out)

    def test_all_args_go_to_enrich(self):
        rc, ran, out = self.run_cli("all", "--workers", "30", "--model", "m")
        self.assertEqual(rc, 0, out)
        self.assertEqual(dict(ran), {"extract": "[]", "build": "[]", "tracker": "[]", "enrich": "['--workers', '30', '--model', 'm']", "render": "[]"})

    def test_no_enrich(self):
        rc, ran, out = self.run_cli("all", "--no-enrich")
        self.assertEqual(rc, 0, out)
        self.assertEqual(ran, [("extract", "[]"), ("build", "[]"), ("render", "[]")])

    def test_failed_step_stops_the_run(self):
        rc, ran, out = self.run_cli("all", fail="build")
        self.assertEqual(rc, 3)
        self.assertEqual([s for s, _ in ran], ["extract", "build"])
        self.assertIn("== build failed (exit 3)", out)

    def test_failed_tracker_does_not_stop_all(self):
        rc, ran, out = self.run_cli("all", fail="tracker")
        self.assertEqual(rc, 0, out)
        self.assertEqual([s for s, _ in ran], ["extract", "build", "tracker", "enrich", "render"])
        self.assertIn("== tracker failed (exit 3)", out)
        self.assertIn("== tracker data incomplete: going on", out)

    def test_single_step_keeps_its_args(self):
        _, ran, out = self.run_cli("enrich", "--workers", "5")  # exit code not checked: the stale-page check after it needs src/common.py
        self.assertEqual(ran, [("enrich", "['--workers', '5']")], out)


if __name__ == "__main__":
    unittest.main()
