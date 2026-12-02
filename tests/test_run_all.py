import os, re, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS = ["fetch", "process", "enrich", "render"]


class RunAllTest(unittest.TestCase):
    """`all` runs fetch, process, enrich and render in order; its arguments go to enrich only; --no-enrich skips the LLM step."""

    def run_cli(self, *args, fail=None):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(os.path.join(ROOT, "changelog.py"), d)
            os.makedirs(os.path.join(d, "src"))
            for step in STEPS:
                code = f"import sys; print('RAN {step}', sys.argv[1:])" + ("; sys.exit(3)" if step == fail else "")
                open(os.path.join(d, "src", step + ".py"), "w").write(code)
            open(os.path.join(d, "config.local.json"), "w").write("{}")
            env = {k: v for k, v in os.environ.items() if k != "CHANGELOG_CONFIG"}
            r = subprocess.run([sys.executable, os.path.join(d, "changelog.py"), *args], capture_output=True, text=True, env=env, cwd=d)
            return r.returncode, re.findall(r"RAN (\w+) (\[.*\])", r.stdout), r.stdout + r.stderr

    def test_all_runs_every_step(self):
        rc, ran, out = self.run_cli("all")
        self.assertEqual(rc, 0, out)
        self.assertEqual([s for s, _ in ran], STEPS)
        self.assertIn("== [4/4] render", out)

    def test_all_args_go_to_enrich(self):
        rc, ran, out = self.run_cli("all", "--workers", "30", "--model", "m")
        self.assertEqual(rc, 0, out)
        self.assertEqual(dict(ran), {"fetch": "[]", "process": "[]", "enrich": "['--workers', '30', '--model', 'm']", "render": "[]"})

    def test_no_enrich(self):
        rc, ran, out = self.run_cli("all", "--no-enrich")
        self.assertEqual(rc, 0, out)
        self.assertEqual(ran, [("fetch", "[]"), ("process", "[]"), ("render", "[]")])

    def test_failed_step_stops_the_run(self):
        for fail, ran_until in (("fetch", ["fetch"]), ("process", ["fetch", "process"])):
            rc, ran, out = self.run_cli("all", fail=fail)
            self.assertEqual(rc, 3)
            self.assertEqual([s for s, _ in ran], ran_until)
            self.assertIn(f"== {fail} failed (exit 3)", out)

    def test_single_step_keeps_its_args(self):
        _, ran, out = self.run_cli("enrich", "--workers", "5")  # exit code not checked: the stale-page check after it needs src/common.py
        self.assertEqual(ran, [("enrich", "['--workers', '5']")], out)

    def test_removed_steps_refused(self):
        for step in ("extract", "build", "tracker"):
            rc, ran, out = self.run_cli(step)
            self.assertNotEqual(rc, 0, step)
            self.assertEqual(ran, [], step)


if __name__ == "__main__":
    unittest.main()
