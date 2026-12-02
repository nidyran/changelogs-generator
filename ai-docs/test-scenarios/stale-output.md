# Stale page warning (changelog.py)

After any step other than `render` (`fetch`, `process`, `enrich`), `changelog.py` warns when `paths.html` is older than
`paths.changes` (`out/changes.json`), or `paths.template`. Logic: `newer_inputs` in `src/common.py`; unit test: `tests/test_newer_inputs.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| STALE-01 | HTML newer than all inputs | Run `fetch` | No warning |
| STALE-02 | `out/changes.json` updated by enrich after the last render | Run `enrich` | `WARNING: out/changelog.html is older than out\changes.json; run: python changelog.py render` |
| STALE-03 | `out/changelog.html` missing | Run `process` | Warning lists every existing input |
| STALE-04 | Any state | Run `render` or `all` | No warning (the last step rebuilt the page) |
| STALE-05 | An input file does not exist | Run `process` | That file is not listed |
