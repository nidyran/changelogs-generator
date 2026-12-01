"""Changelog engine entry point. Every setting comes from one JSON config file.

  python changelog.py [--config FILE] extract        git tags/branches          -> paths.data ("git")
  python changelog.py [--config FILE] build          sources                    -> paths.data (no LLM text)
  python changelog.py [--config FILE] tracker [args] tracker ticket names/descs -> paths.trackerCache (enrich also loads them)
  python changelog.py [--config FILE] enrich [args]  LLM descriptions           -> paths.aiCache
  python changelog.py [--config FILE] render         paths.data + paths.aiCache -> paths.html
  python changelog.py [--config FILE] all [args]     extract, build, tracker, enrich, render; args go to enrich;
                                                    a failed tracker step is reported and the run goes on
  python changelog.py [--config FILE] all --no-enrich  extract, build, render (no tracker, no LLM)
  --verbose (before the step, or CHANGELOG_VERBOSE=1) lists every excluded commit, author alias and ticket instead of counts

FILE defaults to config.local.json next to this script when it exists (your settings, git-ignored), else config.json
(the example); paths in it are relative to the config file's folder.
"""
import os, subprocess, sys, time

ROOT = os.path.dirname(os.path.abspath(__file__))
STEPS = {"extract": "extract.py", "build": "build.py", "tracker": "tracker.py", "enrich": "enrich.py", "render": "render.py"}

args = sys.argv[1:]
env = dict(os.environ)
if "--verbose" in args[:3]:
    args.remove("--verbose"); env["CHANGELOG_VERBOSE"] = "1"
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


def parameters():
    """What this run received: the command, then the settings every step reads (secrets are only reported as set / not set)."""
    os.environ.update(env)
    sys.path.insert(0, os.path.join(ROOT, "src"))
    from common import config, DEFAULT_TEMPERATURE, DEFAULT_MAX_TOKENS
    c = config()
    vc, dd, tk, llm, p = c["versions"], c["dedup"], c.get("tracker") or {}, c.get("llm") or {}, c["paths"]
    dev, envs = vc.get("develop") or {}, vc.get("environments") or []
    key = llm.get("apiKeyEnv") or "LLM_API_KEY"
    rows = [
        ("command", f"{args[0]} {' '.join(rest)}".strip() + f"  -> steps: {' > '.join(steps)}" + ("  (no tracker, no LLM)" if args[0] == "all" and "--no-enrich" in sys.argv else "")),
        ("verbose", "on" if env.get("CHANGELOG_VERBOSE") == "1" else "off (counts only; --verbose lists every commit, alias and ticket)"),
        ("title", c.get("title")), ("repo", c.get("repo")), ("gitlabUrl", c.get("gitlabUrl")),
        ("versions", f"tags {vc.get('tagGlob')} / {vc.get('tagRegex')}, first from {vc.get('firstFrom')}; support branches: "
                     + (", ".join(f"{b['line']}={b['branch']}" for b in vc.get("supportBranches") or []) or "none")),
        ("develop", f"{dev.get('version')} ({dev.get('line')}) from {dev.get('from')} to {dev.get('ref')}"),
        ("environments", ", ".join(f"{e['version']}={e['ref']} from {e['from']}" for e in envs) or "none"),
        ("closedLines", ", ".join(vc.get("closedLines") or c.get("closedLines") or {}) or "none"),
        ("dedup", f"ticketPatterns {dd.get('ticketPatterns') or dd.get('ticketRegex')}; {len(dd.get('excludePatterns') or [])} excludePatterns; "
                  f"subjectMaxDays {dd.get('subjectMaxDays')}, subjectMinWords {dd.get('subjectMinWords')}"),
        ("tracker", f"{tk.get('name')} {(tk.get('api') or {}).get('url')} (workers {(tk.get('api') or {}).get('workers', 4)})" if tk else "none"),
        ("llm", f"model {llm.get('model')} at {llm.get('baseUrl')}, temperature {llm.get('temperature', DEFAULT_TEMPERATURE)}, "
                f"maxTokens {llm.get('maxTokens', DEFAULT_MAX_TOKENS)}, workers {llm.get('workers', 5)}, retries until success (tracker: {llm.get('retries', 3)}), "
                f"replaceTitles {llm.get('replaceTitles', False)}, key {key} {'set' if env.get(key) else 'not set'}"),
        ("paths", ", ".join(f"{k}={v}" for k, v in p.items())),
    ]
    print("parameters:" + "".join(f"\n  {k:<13} {v}" for k, v in rows), flush=True)


try:
    parameters()
except Exception as e:  # the step reports a broken config itself
    print(f"parameters: unavailable ({type(e).__name__}: {e})", flush=True)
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
