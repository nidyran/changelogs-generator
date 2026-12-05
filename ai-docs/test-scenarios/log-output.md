# Run log: parameters, progress, quiet by default

Logic: `parameters()` in `changelog.py`; `detail`, `eta`, `capped`, `VERBOSE` in `src/common.py`; used by `fetch`, `process`, `enrich`, `render` (ticket titles are loaded by `fetch`, `src/tracker.py`).
Tests: `tests/test_log_output.py`, the verbose pipeline run in `tests/test_changes.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| LOG-01 | Any config | `python changelog.py all` | The log starts with `parameters:` listing command and steps, verbosity, repo, versions, develop, environments, dedup, tracker, llm (temperature, maxTokens, workers, `retries until success`, tracker title retries), paths; the `dedup` entry includes `similarity` |
| LOG-02 | The LLM key variable set to a value | Same | `key <VAR> set`; the value never appears in the log. Unset: `key <VAR> not set` |
| LOG-03 | `llm.temperature` missing | Same | The block shows the default 0.2 and 2048 |
| LOG-04 | `enrich --workers 2` | Run | `parameters: model=... temperature=... workers=2 ...` before the first ticket |
| LOG-05 | Default (not verbose) | `fetch` | Ranges show `[n/N]` and `n/N (p%), ~Ns left`; `wrote out/raw-data.json: …` |
| LOG-06 | Default | `process` | One line per exclusion pattern with its count, no commit subjects. Author alias mappings are not listed; the warning for names without alias is |
| LOG-07 | Default | `fetch` with 100 ticket titles to load | About ten progress lines `n/N (p%), ~Ns left: x loaded, y not found, z failed`; failures always listed |
| LOG-08 | Default | `enrich` | Between the opening lines and the summary, only `done/total` (e.g. `12/3168`), one line per finished change; no IDs, retries or results |
| LOG-11 | Default, a change fails for another reason than an LLM call (e.g. unset variable in `llm.baseUrl`) | `enrich` | Not counted as done; the summary shows `N failed (first: <ID>: <error>)` |
| LOG-09 | Default, 45 titles over the limit | `render` | Ten listed, then `... 35 more (--verbose lists all)`; the redo command lists 15 ids and the same note |
| LOG-12 | `--verbose` | `process` | Each commit logs `grouping <sha> in <version> ...: new change / joined - <reason>`; each change on several lines logs its backport verdicts (see `reasoning.md`) |
| LOG-10 | `--verbose` or `CHANGELOG_VERBOSE=1` | Run | Every excluded subject, alias line, tracker line (`[n/N] <ID>: <title>`), `enrich` change, retry, error and title/tags result is listed; `verbose on` in the block |
