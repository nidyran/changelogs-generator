# Data file and AI cache (all steps)

Every step reads and updates one file, `paths.data` (`out/changelog.json`). Each step replaces only its own top-level
sections and keeps the rest. The AI results (description, short title and tags per change) are kept apart in the cache
file, `paths.aiCache` (default `out/ai-data-cache.json`), keyed by ticket ID or `commit:<sha>`: deleting or rebuilding the data file
keeps them, and enrich does not ask the LLM again about a change the cache covers.
Logic: `load_doc` / `update_doc` / `cache_path` / `load_cache` / `save_cache` in `src/common.py`; unit tests:
`tests/test_update_doc.py` (`UpdateDocTest`, `CacheTest`).

| Step | Sections it writes |
|---|---|
| extract | `git` |
| build | `meta`, `releases`, `entries`, `review`, `sources` |
| enrich | `inputs` (MR texts and commit messages per ticket); the AI results go to `out/ai-data-cache.json` |
| render | none: reads the data file and the cache, writes `out/changelog.html` only, without `git` and `inputs` |

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| DATA-01 | No `out/changelog.json` | Run `extract` | File created with a `git` section only |
| DATA-02 | File with `git` and `inputs`; cache file | Run `build` | `meta`, `releases`, `entries`, `review`, `sources` replaced; `git`, `inputs` and the cache unchanged |
| DATA-03 | File with build sections; cache file | Run `extract` | `git` replaced; build sections and the cache unchanged |
| DATA-04 | File with build sections | `enrich <ID>` | `<ID>` added to `out/ai-data-cache.json` and `inputs[<ID>]` to the data file after the ticket; other sections unchanged |
| DATA-05 | File with build sections | `enrich --dry-run <ID>` | `inputs[<ID>]` stored; cache unchanged |
| DATA-06 | Enrich stopped mid-run | Inspect both files | Every change finished before the stop is in `out/ai-data-cache.json`; both files are valid JSON (atomic save) |
| DATA-07 | File without `releases` | Run `enrich` or `render` | Exits with `no releases in out/changelog.json: run build first` |
| DATA-08 | File with all sections; cache file | Run `render` | `out/changelog.json` and `out/ai-data-cache.json` unchanged; HTML has the page data without `git` and `inputs`, AI text from the cache |
| DATA-09 | Cache covers every change | Delete `out/changelog.json`, run `all` | Extract and build recreate the data file; enrich reports `0 change(s) to do` (no LLM call); the page shows the cached AI text |
| DATA-10 | No `out/ai-data-cache.json` | `render` | The page shows no AI text; no error |
| DATA-11 | `paths.aiCache` = `ai/results.json` | `enrich <ID>` | AI results written to `ai/results.json` (relative to the config file's folder) |
| DATA-12 | No `paths.aiCache` in the config | `enrich <ID>` | AI results written to `out/ai-data-cache.json` |
