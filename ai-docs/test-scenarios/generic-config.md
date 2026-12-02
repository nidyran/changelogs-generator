# Product settings in config, not in code

The engine names no product. `config.json` is a generic example; a product's settings live in `config.local.json`
(git-ignored), which `changelog.py` uses when it exists, or in a file passed with `--config`. `process` copies the page
settings into `meta`: `title`, `tracker` (the tracker's name), `firstFrom` (`versions.firstFrom`) and `topics`.
Code: `changelog.py`; `process.py` (`TRK`, `URL`, `meta`, `review.trackerOnly`); `template/changelog.html` (title, `TOPICS`,
`TRK`, review section). Unit tests: `tests/test_generic_config.py`, `tests/test_change_tags.py`,
`tests/test_changes.py` (`FirstFromTest`: FF-01..03; `versions.firstFrom` is read by `src/fetch.py`).

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| GEN-01 | `config.local.json` exists | `python changelog.py render` | First line `config: …\config.local.json` |
| GEN-02 | No `config.local.json` | `python changelog.py render` | First line `config: …\config.json` (the example) |
| GEN-03 | `config.local.json` exists | `python changelog.py --config other.json render` | `other.json` is used |
| GEN-04 | `git status` in a clone | Create `config.local.json` | Not listed: `*.local.json` is git-ignored |
| GEN-05 | Config `title` = `Acme Changelog` | `process`, `render`, open the page | Heading `Acme Changelog: <first> → <last>`; browser title the same without the colon |
| GEN-06 | `tracker` = `{name: "Jira", taskUrl: "https://x.atlassian.net/browse/{id}", exemptPrefixes: ["OPS-"]}` | `process`, `render`, hover a change with ticket `ABC-1` | Hover card link `Jira ↗` to `https://x.atlassian.net/browse/ABC-1`; a ticket `OPS-2` has no tracker link |
| GEN-07 | No `tracker` in the config | `process`, `render` | No tracker links; the Review section has no tracker tables and its note does not mention a tracker |
| GEN-08 | `paths.trackerNotes` points to a tracker export | `process`, open the Review section | Tables `<tracker> tickets with no matching git commit` and `Version differs between git and <tracker>`, and `<tracker> sources` |
| GEN-09 | `topics` = `{"API": "api\\b|endpoint", "UI": "screen"}` | `process`, `render` | Changes are grouped under API, UI and Other in each release; a topic regex is case-insensitive, the first match wins |
| GEN-10 | `versions.firstFrom` = `1.0.0-RC1` | `process`, `render`, open the Review section | Note ends with `The first release counts from 1.0.0-RC1.` |
| GEN-12 | `versions.firstFrom` missing or empty | `process`, `render`, open the Review section | Note ends with `The first release counts from the start of the history.` |
| FF-01 | `versions.firstFrom` missing; commits before the first release tag, including the root commit | `fetch`, `process` | The first release lists every commit up to its tag, back to the root commit; its range has `frm` `""` and no lineage (`fk` null); `meta.firstFrom` is `""`; the parameters block says `first from the start of the history` |
| FF-02 | `versions.firstFrom` = `""` | Same | As FF-01 |
| FF-03 | `versions.firstFrom` = a tag before the first release (e.g. `1.0.0-ALPHA1`) | Same | The first release lists only the commits after that tag; later ranges are the same with or without `firstFrom` |
| GEN-11 | Example `config.json` | `python -m unittest discover -s tests` | Title, tracker URL with `{id}`, topics (all compile), change tags and `paths.trackerNotes` are set; no product or tracker name appears in `changelog.py`, `src/*.py` or the template |
