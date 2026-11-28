# AI titles from commit messages (build, enrich, render)

Titles no longer come from `data/sources/titles.json` (removed with `paths.titles`). `build` uses the commit subject;
`enrich` asks the LLM to correct its English or rewrite it from the commit messages; `render` puts the AI title on the page
(`llm.replaceTitles: true`). Logic: `title_prompt` in `src/enrich.py`; unit test: `tests/test_title_prompt.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| TTL-01 | Ticket with commits and an AI description | `enrich --dry-run <ID>` | Title prompt holds the current title, the commit messages, the MR titles and the description |
| TTL-02 | Ticket with commits, no description yet | `enrich --dry-run <ID>` | Title prompt holds the commit messages |
| TTL-03 | No `paths.titles` in config | Run `build` | Ticket titles equal the commit-based titles; no `reworded titles` count in the log |
| TTL-04 | Commit subject with typos | `enrich <ID>`, then `render` | Page shows the corrected title; hover card shows the original as `AI title was: …` |
| TTL-05 | Commit subject listing several tickets | `enrich <ID>`, then `render` | Page shows a title rewritten for that ticket from the commit messages |
| TTL-06 | Any run | `extract`, `build`, `enrich`, `render` | No issue-tracker API call is made |
