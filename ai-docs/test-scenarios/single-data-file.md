# Data files (all steps)

Three files carry the data between the steps. `paths.raw` (`out/raw-data.json`) is what `fetch` read from git (`ranges`
with `snap` and `fk`, `rangeCommits`, `commits` `{sha: d, at, an, ae, s, b}`, `reach`); `fetch` rewrites it whole and
every later step reads it without calling git. `paths.changes` (`out/changes.json`) is the changelog itself, written by
`process` (an `ai` section left by an older version is dropped). `paths.ai` (`out/ai-data.jsonl`) holds the AI results
(description, short title and tags per change, with `inputs` `commits`, `ticketTitle`): one JSON line per change, `id` being
the ticket ID or `commit:<sha>`, appended as each change finishes. `enrich` empties it when it starts, so no AI result
survives a re-run; the LLM cache proxy answers the repeated prompts. There is no `paths.data`.
Logic: `DEFAULT_PATHS`, `path`, `load_raw`, `load_doc`, `update_doc` in `src/common.py`; unit tests:
`load_ai` in `src/common.py`; `tests/test_update_doc.py` (`UpdateDocTest`, `DefaultPathsTest`, `AiFileTest`), `test_page_data_from_the_ai_file` in `tests/test_changes.py`.

| Step | File and sections it writes |
|---|---|
| fetch | `paths.raw` (whole file); ticket titles to `paths.trackerCache` |
| process | `paths.changes`: `meta`, `releases`, `entries`, `review`, `sources` |
| enrich | `paths.ai` (emptied, then one line per finished change) |
| render | none: reads `paths.changes` and `paths.ai`, writes `out/changelog.html` only |

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| DATA-01 | No `out/raw-data.json` | Run `fetch` | File created with `ranges`, `rangeCommits`, `commits`, `reach` |
| DATA-02 | `out/changes.json`, `out/ai-data.jsonl`, `out/raw-data.json` | Run `process` | `meta`, `releases`, `entries`, `review`, `sources` replaced; `out/ai-data.jsonl` unchanged; no git call |
| DATA-03 | `out/changes.json` and `out/ai-data.jsonl` | Run `fetch` | `out/raw-data.json` replaced; the other two files unchanged |
| DATA-04 | `out/changes.json` with process sections | `enrich` | Each change is appended as one line (with its `inputs`) to `out/ai-data.jsonl` after it finishes; `out/changes.json` unchanged |
| DATA-06 | Enrich stopped mid-run | Inspect `out/ai-data.jsonl`, `render` | Every change finished before the stop has its line; a cut last line is skipped by `render` |
| DATA-07 | No `releases` in `out/changes.json` | Run `enrich` or `render` | Exits with `no releases in out/changes.json: run process first` |
| DATA-07b | No `out/raw-data.json`, or without `ranges` | Run `process` | Exits with `no ranges in out/raw-data.json: run fetch first`; enrich without `commits` exits with `no commits in out/raw-data.json: run fetch first` |
| DATA-08 | File with all sections | Run `render` | `out/changes.json` unchanged; HTML has the page data with the AI text from `out/ai-data.jsonl` |
| DATA-09 | `out/ai-data.jsonl` covers every change | Run `all` | `enrich` empties the file and sends every change again (answered by the LLM cache proxy); the page shows the AI text |
| DATA-10 | No `out/ai-data.jsonl` | `render` | The page shows no AI text; no error |
| DATA-11 | Any run | List `out/` | No `out/ai-data-cache.json` and no `out/changelog.json` is written |
| DATA-12 | `out/changes.json` from an older version, with an `ai` section | `process` | The `ai` section is dropped; the page reads AI text only from `out/ai-data.jsonl` |
| AI-01 | Any | `common.py` | No `cache_path`, `load_cache`, `save_cache` |
| AI-02 | Config without `paths.ai` | Any step | `out/ai-data.jsonl` beside the config |
| AI-03 | `out/ai-data.jsonl` with two lines for `A-1`, a line that is not JSON, a line without `id`, a cut last line | `render` | `A-1` has the fields of both lines (the later wins); the bad lines are skipped |
| AI-04 | No `out/ai-data.jsonl` | `render` | No AI text; no error |
| REN-01 | `out/ai-data.jsonl` with `PTX-2` and a cut line for `PTX-9` | `render` | The page data has `PTX-2`'s description and title; no `PTX-9` |
| REN-02 | A change typed `other` (`tidy the build`) whose AI title starts with `Build` | `render` | Its type is `chore` (Add -> feature; Fix, Revert -> fix; Improve, Speed up, Secure, Upgrade, Configure, Migrate, Refactor, Remove -> improvement; Document, Test, Build -> chore); a change with another type keeps it |
| REN-03 | Any | `render`, open the page | `meta.generated` is `YYYY-MM-DD HH:MM UTC`; the header says `Built <time>, AI text for N tickets and changes.`; `meta.ticketPatterns` is the config's list and the page strips only those IDs from titles (`SHA-256`, `SL-16` stay); no `meta.firstFrom` |
| DATA-13 | Config without `paths.raw`, `paths.changes`, `paths.trackerCache` (an older config with only `paths.data`) | Any step | Defaults `out/raw-data.json`, `out/changes.json`, `out/tracker-data-cache.json` are used; `paths.data` is ignored |
| DATA-14 | `paths.raw` set to `data/raw.json` | `fetch` | The raw data is written there |
