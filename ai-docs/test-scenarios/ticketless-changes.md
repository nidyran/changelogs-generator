# AI text of ticketless changes

`enrich` writes a description, short title and tags for every ticketless change the page lists, whatever its type or
release, after the tickets. They are stored in the AI cache under `commit:<sha>` (first commit, 10 characters). The only
source is that commit's message: no merge request or tracker lookup. `render` uses them as it does for tickets.
Code: `ticketless` in `src/common.py`, `main` in `src/enrich.py`, `src/render.py`; `setAI`, `aiTitle`, `aiDesc` and
`tipHtml` in `template/changelog.html`. Unit tests: `tests/test_ticketless.py`, `test_ai_labels_toggle` in `tests/test_changes.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| TKL-01 | Ticketless commits of any type (also `chore`, `other`), in releases with and without tickets | `enrich` | Each gets `desc`, `title` and `tags` under `commit:<sha>`; tickets are done first; no `glab` or tracker call for them |
| TKL-02 | Ticketless change with only `tags` in the cache (from an older run) | `enrich` | Its description and title are written; its tags are kept |
| TKL-03 | Ticketless change with description, title and tags | `enrich`, then `enrich --force commit:<sha>` | Not sent to the LLM; then all three are redone |
| TKL-04 | Any | `enrich --dry-run commit:<sha>` | Prints its description, title and tags prompts; no LLM call |
| TKL-05 | `llm.replaceTitles` is `true` | `render`, open the page, hover the change | The AI title shows; the card shows `AI title was: <commit title>` and the AI description |
| TKL-06 | `llm.replaceTitles` is `false` | Same | The commit title shows; the card shows the AI title and description |
| TKL-07 | TKL-05 | Click `AI labels` twice | The commit title without AI text, then the AI title again |
| TKL-08 | Several changes with the same title in one release, with no AI title replacing it | Hover the item | The AI text of the first 6 changes |
| TKL-10 | A ticketless change, or a ticket with no merge request and no tracker data | `enrich` | Logged with `(commit-only prompts)` when `--verbose` is on; the description uses `llm.commitOnlySystemPrompt`, the title and tags prompts end with `llm.commitOnlyRule` (also when asked again) |
| TKL-11 | A ticket with a merge request or tracker data | `enrich` | The usual prompts, without the rule |
| TKL-12 | Neither setting in the config | `enrich` | The defaults in `src/enrich.py` are used |
| TKL-13 | Commit `refactor: remove method X from class Y` | `enrich --force commit:<sha>`, read the text | Only says what was removed; nothing about benefits or upgrading |
| TKL-14 | AI cache with text, also of a change no longer listed | `enrich --force` | The whole AI cache is wiped before the first LLM call, then written again; the unlisted change is gone |
| TKL-15 | Same | `enrich --force <ID>`, or `--force --limit 1` | Only the selected change is wiped and redone |
| TKL-16 | Same | `enrich --force --dry-run`; `enrich --force` with an unset variable in `llm.baseUrl` | Nothing is wiped; the second one stops with an error |
| TKL-17 | Same | `enrich --force --no-titles --no-tags` | Only the descriptions are wiped and redone; titles and tags are kept |
| TKL-18 | `enrich --force` stopped halfway | `enrich` | Only the missing text is written; none of the old text is left |
| TKL-09 | Some ticketless changes without AI text | `render` | The `AI short titles`, `page data` and `AI tags` log lines count tickets and ticketless changes separately |
