# Run log: parameters, progress, quiet by default

Logic: `parameters()` in `changelog.py`; `detail`, `eta`, `capped`, `VERBOSE` in `src/common.py`; used by `extract`, `build`, `tracker`, `enrich`, `render`.
Tests: `tests/test_log_output.py`, the verbose pipeline run in `tests/test_changes.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| LOG-01 | Any config | `python changelog.py all` | The log starts with `parameters:` listing command and steps, verbosity, repo, versions, develop, environments, dedup, tracker, llm (temperature, maxTokens, workers, retries), paths |
| LOG-02 | The LLM key variable set to a value | Same | `key <VAR> set`; the value never appears in the log. Unset: `key <VAR> not set` |
| LOG-03 | `llm.temperature` missing | Same | The block shows the default 0.2 and 2048 |
| LOG-04 | `enrich --force --limit 5` | Run | `parameters: model=... temperature=... force=True ... limit=5` before the first ticket |
| LOG-05 | Default (not verbose) | `extract` | One line per exclusion pattern with its count, no commit subjects; ranges show `[n/N]` and `n/N (p%), ~Ns left` |
| LOG-06 | Default | `build` | Author alias mappings are not listed; the warning for names without alias is |
| LOG-07 | Default | `tracker` with 100 tickets | About ten progress lines `n/N (p%), ~Ns left: x loaded, y not found, z failed`; failures always listed |
| LOG-08 | Default | `enrich` | One line per ticket `[n/N (p%), ~Ns left] ID: ...`, no title/tags result lines |
| LOG-09 | Default, 45 titles over the limit | `render` | Ten listed, then `... 35 more (--verbose lists all)`; the redo command lists 15 ids and the same note |
| LOG-10 | `--verbose` or `CHANGELOG_VERBOSE=1` | Run | Every excluded subject, alias line, tracker line and title/tags result is listed; `verbose on` in the block |
