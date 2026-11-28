# Single data file (all steps)

Every step reads and updates one file, `paths.data` (`out/changelog.json`). Each step replaces only its own top-level
sections and keeps the rest. Logic: `load_doc` / `update_doc` in `src/common.py`; unit test: `tests/test_update_doc.py`.

| Step | Sections it writes |
|---|---|
| extract | `git` |
| build | `meta`, `releases`, `entries`, `review`, `sources` |
| enrich | `ai` (description + AI title per ticket), `inputs` (MR texts and commit messages per ticket) |
| render | none: writes `out/changelog.html` only, without `git` and `inputs` |

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| DATA-01 | No `out/changelog.json` | Run `extract` | File created with a `git` section only |
| DATA-02 | File with `git`, `ai` and `inputs` | Run `build` | `meta`, `releases`, `entries`, `review`, `sources` replaced; `git`, `ai` and `inputs` unchanged |
| DATA-03 | File with build sections and `ai` | Run `extract` | `git` replaced; build sections and `ai` unchanged |
| DATA-04 | File with build sections | `enrich <ID>` | `ai[<ID>]` and `inputs[<ID>]` added after the ticket; other sections unchanged |
| DATA-05 | File with build sections | `enrich --dry-run <ID>` | `inputs[<ID>]` stored; `ai` unchanged |
| DATA-06 | Enrich stopped mid-run | Inspect file | Every ticket finished before the stop is in `ai`; file is valid JSON (atomic save) |
| DATA-07 | File without `releases` | Run `enrich` or `render` | Exits with `no releases in out/changelog.json: run build first` |
| DATA-08 | File with all sections | Run `render` | `out/changelog.json` unchanged; HTML has the page data without `git` and `inputs` |
