"""Changelog engine entry point. Every setting comes from one JSON config file.

  python changelog.py [--config FILE] extract        git tags/branches          -> paths.data ("git")
  python changelog.py [--config FILE] build          sources                    -> paths.data (no LLM text)
  python changelog.py [--config FILE] tracker [args] tracker ticket names/descs -> paths.trackerCache (enrich also loads them)
  python changelog.py [--config FILE] enrich [args]  LLM descriptions           -> paths.aiCache
  python changelog.py [--config FILE] render         paths.data + paths.aiCache -> paths.html
  python changelog.py [--config FILE] all [args]     extract, build, tracker, enrich, render; args go to enrich;
                                                    a failed tracker step is reported and the run goes on
  python changelog.py [--config FILE] all --no-enrich  extract, build, render (no tracker, no LLM)

FILE defaults to config.local.json next to this script when it exists (your settings, git-ignored), else config.json
(the example); paths in it are relative to the config file's folder.
"""
import os, subprocess, sys, time

ROOT = os.path.dirname(os.path.abspath(__file__))
STEPS = {"extract": "extract.py", "build": "build.py", "tracker": "tracker.py", "enrich": "enrich.py", "render": "render.py"}

args = sys.argv[1:]
env = dict(os.environ)
if args[:1] == ["--config"] and len(args) > 1:
    env["CHANGELOG_CONFIG"] = os.path.abspath(args[1]); args = args[2:]
elif not env.get("CHANGELOG_CONFIG") and os.path.exists(os.path.join(ROOT, "config.local.json")):
    env["CHANGELOG_CONFIG"] = os.path.join(ROOT, "config.local.json")
if not args or args[0] not in (*STEPS, "all"):
    sys.exit(__doc__)
steps, rest = [args[0]], args[1:]
if args[0] == "all":  # every step in one command; its arguments are enrich's, --no-enrich skips the LLM step
    steps = ["extract", "build", "render"] if "--no-enrich" in rest else ["extract", "build", "tracker", "enrich", "render"]
    rest = [a for a in rest if a != "--no-enrich"]
print(f"config: {env.get('CHANGELOG_CONFIG') or os.path.join(ROOT, 'config.json')}", flush=True)
for n, s in enumerate(steps, 1):
    print(f"== [{n}/{len(steps)}] {s}", flush=True)
    t0 = time.monotonic()
    rc = subprocess.call([sys.executable, "-I", "-u", os.path.join(ROOT, "src", STEPS[s]), *(rest if s in (args[0], "enrich") else [])], cwd=ROOT, env=env)
    print(f"== {s} {'failed (exit ' + str(rc) + ')' if rc else 'done'} in {time.monotonic() - t0:.1f}s", flush=True)
    if rc and args[0] == "all" and s == "tracker":  # fail-safe: tracker data only helps the LLM; enrich writes tickets missing it without it
        print("== tracker data incomplete: going on; tickets without it are written from MRs and commits", flush=True); continue
    if rc: sys.exit(rc)

# the page is built only by render: after any other step, say when its inputs changed since
if steps[-1] != "render":
    os.environ.update(env)
    sys.path.insert(0, os.path.join(ROOT, "src"))
    from common import config, path, cache_path, newer_inputs
    cfg = config()
    newer = newer_inputs(path(cfg, "html"), [path(cfg, k) for k in ("data", "template")] + [cache_path(cfg)])
    if newer:
        print(f"WARNING: {cfg['paths']['html']} is older than " + ", ".join(os.path.relpath(p, ROOT) for p in newer)
              + "; run: python changelog.py render", flush=True)
