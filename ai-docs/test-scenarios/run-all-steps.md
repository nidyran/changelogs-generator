# Run every step with one command (`all`)

`python changelog.py all` runs extract, build, tracker, enrich and render in that order and stops at the first step that fails, except tracker: a failed tracker step is reported and the run goes on.
Arguments after `all` go to `enrich` only; `--no-enrich` runs extract, build and render without the tracker and the LLM.
Code: `changelog.py`. Unit test: `tests/test_run_all.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| ALL-01 | LLM endpoint reachable | `python changelog.py all` | `== [1/5] extract` … `== [5/5] render`; tracker tickets not cached yet are fetched into `paths.trackerCache` (nothing fetched without `tracker.api`); new tickets get descriptions, titles and tags; `out/changelog.html` rebuilt |
| ALL-02 | LLM endpoint reachable | `python changelog.py all --workers 30 --force-tags` | extract, build, tracker and render run without arguments; enrich runs with `--workers 30 --force-tags` |
| ALL-03 | LLM endpoint down | `python changelog.py all --no-enrich` | `== [1/3] extract` … `== [3/3] render`; no tracker or LLM call; page shows the AI text already in `out/changelog.json` |
| ALL-04 | A step fails (e.g. `git` missing) | `python changelog.py all` | `== <step> failed (exit N)`; later steps do not run; the exit code is the step's |
| ALL-04b | The tracker step fails (wrong token, tracker down) | `python changelog.py all` | `== tracker failed (exit N)` then `== tracker data incomplete: going on; …`; enrich and render run; enrich still writes the AI text of tickets without tracker data, from MRs and commits (`<ID>: no tracker data, written from MRs and commits: …` with `--verbose`); every ticket is rendered; exit 0 |
| ALL-05 | Any state | `python changelog.py enrich --limit 5` | Only enrich runs, with `--limit 5` (single steps unchanged) |
