# Stale page warning (changelog.py)

After any step other than `render` (`extract`, `build`, `enrich`), `changelog.py` warns when `paths.html` is older than
`paths.data` (`out/changelog.json`), the AI cache (`paths.aiCache`, `out/ai-data-cache.json`) or `paths.template`. Logic: `newer_inputs` in `src/common.py`; unit test: `tests/test_newer_inputs.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| STALE-01 | HTML newer than all inputs | Run `build` | No warning |
| STALE-02 | `out/changelog.json` and `out/ai-data-cache.json` updated by enrich after the last render | Run `enrich` | `WARNING: out/changelog.html is older than out\changelog.json, out\ai-data-cache.json; run: python changelog.py render` |
| STALE-03 | `out/changelog.html` missing | Run `build` | Warning lists every existing input |
| STALE-04 | Any state | Run `render` or `all` | No warning (the last step rebuilt the page) |
| STALE-05 | An input file does not exist | Run `build` | That file is not listed |
