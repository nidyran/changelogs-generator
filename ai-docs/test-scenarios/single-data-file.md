# Data files (all steps)

Two files carry the data between the steps. `paths.raw` (`out/raw-data.json`) is what `fetch` read from git (`ranges`
with `snap` and `fk`, `rangeCommits`, `commits` `{sha: d, at, an, ae, s, b}`, `reach`); `fetch` rewrites it whole and
every later step reads it without calling git. `paths.changes` (`out/changes.json`) is the changelog itself: each step
replaces only its own top-level sections and keeps the rest. The AI results (description, short title and tags per
change) are in its `ai` section, keyed by ticket ID or `commit:<sha>`, with `inputs` (`commits`, `ticketTitle`) per
change; there is no separate AI cache file and no `paths.data`. Processing again keeps `ai`, and enrich does not ask
the LLM again about a change it covers; deleting `out/changes.json` loses the AI results.
Logic: `DEFAULT_PATHS`, `path`, `load_raw`, `load_doc`, `update_doc` in `src/common.py`; unit tests:
`tests/test_update_doc.py` (`UpdateDocTest`, `DefaultPathsTest`, `AiSectionTest`).

| Step | File and sections it writes |
|---|---|
| fetch | `paths.raw` (whole file); ticket titles to `paths.trackerCache` |
| process | `paths.changes`: `meta`, `releases`, `entries`, `review`, `sources` |
| enrich | `paths.changes`: `ai` |
| render | none: reads `paths.changes`, writes `out/changelog.html` only |

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| DATA-01 | No `out/raw-data.json` | Run `fetch` | File created with `ranges`, `rangeCommits`, `commits`, `reach` |
| DATA-02 | `out/changes.json` with `ai`, `out/raw-data.json` | Run `process` | `meta`, `releases`, `entries`, `review`, `sources` replaced; `ai` unchanged; no git call |
| DATA-03 | `out/changes.json` with all sections and `ai` | Run `fetch` | `out/raw-data.json` replaced; `out/changes.json` unchanged |
| DATA-04 | `out/changes.json` with process sections | `enrich` | Each change is added to `ai` (with its `inputs`) in `out/changes.json` after it finishes; other sections unchanged |
| DATA-06 | Enrich stopped mid-run | Inspect `out/changes.json` | Every change finished before the stop is in `ai`; the file is valid JSON (atomic save) |
| DATA-07 | No `releases` in `out/changes.json` | Run `enrich` or `render` | Exits with `no releases in out/changes.json: run process first` |
| DATA-07b | No `out/raw-data.json`, or without `ranges` | Run `process` | Exits with `no ranges in out/raw-data.json: run fetch first`; enrich without `commits` exits with `no commits in out/raw-data.json: run fetch first` |
| DATA-08 | File with all sections | Run `render` | `out/changes.json` unchanged; HTML has the page data with the AI text from `ai` |
| DATA-09 | `ai` covers every change | Run `all` | Enrich reports `0 change(s) to do` (no LLM call); the page shows the AI text |
| DATA-10 | `out/changes.json` without `ai` | `render` | The page shows no AI text; no error |
| DATA-11 | Any run | List `out/` | No `out/ai-data-cache.json` and no `out/changelog.json` is written |
| DATA-12 | Delete `out/changes.json`, run `process`, `enrich` | Watch enrich | Every change is sent to the LLM again (the AI results went with the file) |
| DATA-13 | Config without `paths.raw`, `paths.changes`, `paths.trackerCache` (an older config with only `paths.data`) | Any step | Defaults `out/raw-data.json`, `out/changes.json`, `out/tracker-data-cache.json` are used; `paths.data` is ignored |
| DATA-14 | `paths.raw` set to `data/raw.json` | `fetch` | The raw data is written there |
