# Run every step with one command (`all`)

`python changelog.py all` runs extract, build, enrich and render in that order and stops at the first step that fails.
Arguments after `all` go to `enrich` only; `--no-enrich` runs extract, build and render without the LLM.
Code: `changelog.py`. Unit test: `tests/test_run_all.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| ALL-01 | LLM endpoint reachable | `python changelog.py all` | `== [1/4] extract` … `== [4/4] render`; new tickets get descriptions, titles and tags; `out/changelog.html` rebuilt |
| ALL-02 | LLM endpoint reachable | `python changelog.py all --workers 30 --force-tags` | extract, build and render run without arguments; enrich runs with `--workers 30 --force-tags` |
| ALL-03 | LLM endpoint down | `python changelog.py all --no-enrich` | `== [1/3] extract` … `== [3/3] render`; no LLM call; page shows the AI text already in `out/changelog.json` |
| ALL-04 | A step fails (e.g. `git` missing) | `python changelog.py all` | `== <step> failed (exit N)`; later steps do not run; the exit code is the step's |
| ALL-05 | Any state | `python changelog.py enrich --limit 5` | Only enrich runs, with `--limit 5` (single steps unchanged) |
