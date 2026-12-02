# AI titles from commit messages (process, enrich, render)

Titles no longer come from `data/sources/titles.json` (removed with `paths.titles`). `process` uses the commit subject;
`enrich` asks the LLM to correct its English or rewrite it from the commit messages; `render` puts the AI title on the page
(`llm.replaceTitles: true`). Logic: `short_title`, `prompt`, `work` in `src/enrich.py`; unit tests: `tests/test_title_prompt.py` (`PromptTest`, `WorkTest`),
`tests/test_ticketless.py`. The title call gets the same prompt as the description and tags calls (see `stable-ai-prompts.md`).

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| TTL-01 | Ticket with commits and a cached tracker title | `enrich` | The title prompt is `Ticket title: <title>`, then `Commit messages:` and the commit messages; the same prompt as for the description and the tags; no current title, merge request or description in it |
| TTL-02 | Ticket with commits, no tracker title | `enrich` | The title prompt is `Commit messages:` and the commit messages |
| TTL-03 | No `paths.titles` in config | Run `process` | Ticket titles equal the commit-based titles; no `reworded titles` count in the log |
| TTL-04 | Commit subject with typos | `enrich`, then `render` | Page shows the corrected title; hover card shows the original as `AI title was: …` |
| TTL-05 | Commit subject listing several tickets | `enrich`, then `render` | Page shows a title rewritten for that ticket from the commit messages |
| TTL-06 | Any run | `process`, `enrich`, `render` | No issue-tracker API call is made (only `fetch` calls it) |
