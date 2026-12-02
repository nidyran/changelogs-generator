# AI text of ticketless changes

`enrich` writes a description, short title and tags for every ticketless change the page lists, whatever its type or
release, after the tickets. They are stored in `ai` in `out/changes.json` under `commit:<sha>` (first commit, 10
characters). The prompt is the change's commit messages only (every commit of the change, subject and body, ticket IDs
removed, no `Ticket title:` line), the same one as for a ticket, see `stable-ai-prompts.md`. `render` uses the text as it
does for tickets.
Code: `ticketless` in `src/common.py`, `work` and `main` in `src/enrich.py`, `src/render.py`; `setAI`, `aiTitle`, `aiDesc` and
`tipHtml` in `template/changelog.html`. Unit tests: `tests/test_ticketless.py` (`TicketlessTest`, `EnrichTicketlessTest`),
`tests/test_title_prompt.py` (`WorkTest`), `test_ai_labels_toggle` in `tests/test_changes.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| TKL-01 | Ticketless commits of any type (also `chore`, `other`), in releases with and without tickets | `enrich` | Each gets `desc`, `title` and `tags` under `commit:<sha>`; tickets are done first; no tracker call for them; `inputs` is `{commits: N, ticketTitle: false}` |
| TKL-02 | Ticketless change with only `tags` in `ai` (from an older run) | `enrich` | Its description and title are written; its tags are kept |
| TKL-03 | Ticketless change with description, title and tags | `enrich` | Not sent to the LLM |
| TKL-05 | `llm.replaceTitles` is `true` | `render`, open the page, hover the change | The AI title shows; the card shows `AI title was: <commit title>` and the AI description |
| TKL-06 | `llm.replaceTitles` is `false` | Same | The commit title shows; the card shows the AI title and description |
| TKL-07 | TKL-05 | Click `AI labels` twice | The commit title without AI text, then the AI title again |
| TKL-08 | Several changes with the same title in one release, with no AI title replacing it | Hover the item | The AI text of the first 6 changes |
| TKL-10 | A ticketless change of two commits, `fix: bbb one` and `bbb two` with a body | `enrich` | One prompt for the three calls: `Commit messages:\nfix: bbb one\n---\nbbb two\nbody bbb`; with `--verbose` the log reads `commit:<sha>: 2 commit(s); description + title + tags` |
| TKL-11 | A ticket with a tracker title | `enrich` | Its prompt starts with `Ticket title: <title>`, then the same `Commit messages:` block; the ticketless prompt has no such line |
| TKL-12 | A change whose commits have no message in `out/raw-data.json` | `enrich` | Not sent; counted in `N skipped`; nothing written to `ai` |
| TKL-13 | Commit `refactor: remove method X from class Y` | Remove its `ai` section entry, `enrich`, read the text | Only says what was removed; nothing about benefits or upgrading |
| TKL-18 | `enrich` stopped halfway | `enrich` | Only the missing text is written |
| TKL-19 | Any | `enrich --force`, `--force-titles`, `--force-tags`, `--no-titles`, `--no-tags`, `--dry-run`, `--refresh-inputs`, `--limit 1` or an ID | Refused by argparse (exit 2); only `--model`, `--base-url`, `--workers`, `--temperature`, `--max-tokens` are accepted |
| TKL-09 | Some ticketless changes without AI text | `render` | The `AI short titles`, `page data` and `AI tags` log lines count tickets and ticketless changes separately |
