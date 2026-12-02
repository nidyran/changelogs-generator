# Run every step with one command (`all`)

`python changelog.py all` runs fetch, process, enrich and render in that order and stops at the first step that fails.
Arguments after `all` go to `enrich` only; `--no-enrich` runs fetch, process and render without the LLM. The old steps
`extract`, `build` and `tracker` are refused. There is no tracker fail-safe: loading ticket titles is part of `fetch` and
never fails it (see `tracker-data.md`).
Code: `changelog.py`. Unit test: `tests/test_run_all.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| ALL-01 | LLM endpoint reachable | `python changelog.py all` | `== [1/4] fetch` … `== [4/4] render`; ticket titles not cached yet are loaded by fetch into `paths.trackerCache` (nothing without `tracker.api`); new changes get descriptions, titles and tags; `out/changelog.html` rebuilt |
| ALL-02 | LLM endpoint reachable | `python changelog.py all --workers 30 --model m` | fetch, process and render run without arguments; enrich runs with `--workers 30 --model m` |
| ALL-03 | LLM endpoint down | `python changelog.py all --no-enrich` | `== [1/3] fetch` … `== [3/3] render`; no LLM call; page shows the AI text already in `out/changes.json` |
| ALL-04 | A step fails (e.g. `git` missing in fetch) | `python changelog.py all` | `== <step> failed (exit N)`; later steps do not run; the exit code is the step's |
| ALL-04b | Tracker token unset or wrong, tracker down | `python changelog.py all` | Fetch logs the problem and `going on without the titles`, exits 0; process, enrich and render run; changes without a title are enriched from their commit messages; exit 0 |
| ALL-05 | Any state | `python changelog.py enrich --workers 5` | Only enrich runs, with `--workers 5` (single steps unchanged) |
| ALL-06 | Any state | `python changelog.py extract`, `build` or `tracker` | Refused with the usage text, non-zero exit; no step runs |
