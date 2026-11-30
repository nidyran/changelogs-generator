# Component tags on each change (AI, `enrich`)

`enrich` asks the LLM which platform components each change touches and stores 1 to `llm.maxTags` (3) names from
`llm.changeTags` under `ai[<ID>].tags` (with `tagsModel`, `tagsAt`). The tags and their hints, the prompt
(`llm.tagsSystemPrompt`, `{tags}` and `{max}` replaced) and the limit are config. Inputs: the short title (or the ticket
title), the type, the commit messages and the merge request titles. The page lists every ticketless change, but only
those of releases without tickets (types feature, fix, improvement, breaking) are tagged too, under `ai["commit:<sha>"]`, with no MR lookup. `render` drops tags no longer in the config
and logs the coverage; the page shows the tags as chips next to each change's topic, and the search matches them.
Code: `parse_tags`, `change_tags`, `main` in `src/enrich.py`; `render.py` (`meta.tags`, the tag order); `tagsOf`, `tagHue`, `tagChip` in `template/changelog.html`.
Unit tests: `tests/test_change_tags.py`, `test_tags_of_a_change` and `test_tag_colors` in `tests/test_template_script.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| TAG-01 | `llm.changeTags` lists the tags (the example config: backend, api, frontend, database, infrastructure), tickets without `tags` | `python changelog.py enrich` | Summary line counts the tag sets to do; each ticket logs `tags: <a>, <b>`; `ai[<ID>].tags` holds 1 to 3 configured names, most affected first |
| TAG-02 | Same | `enrich --dry-run ABC-123` | Prints the `--- tags prompt` with Title, Type, Commit messages, Merge request titles; no LLM call, nothing written |
| TAG-03 | LLM reply `Tags: Api; Backend.` | Run `enrich` on that ticket | Stored `["api","backend"]` (case, prefix and punctuation ignored, reply order kept) |
| TAG-04 | LLM reply names no configured tag | Run `enrich` | Asked once more with the previous answer quoted; if still none, logs `the LLM named none of llm.changeTags; no tags written` and the next `enrich` tries again |
| TAG-05 | LLM reply names 4 or more tags | Run `enrich` | Only the first `llm.maxTags` (3) kept |
| TAG-06 | Release with no tickets (e.g. 4.0.1) | `enrich` | Its feature/fix/improvement/breaking commits are tagged under `ai["commit:<sha>"]`; no description or title is written for them; no `glab` call |
| TAG-07 | All tickets tagged | `enrich --force-tags ABC-123` | Only that ticket's tags are redone; description and title kept |
| TAG-08 | Tickets without tags | `enrich --no-tags` | No tag call; descriptions and titles as before |
| TAG-09 | LLM fails on the tags call after the title was written | Run `enrich` | Ticket counted failed; the new title is still saved |
| TAG-10 | A tag removed from `llm.changeTags` | `render` | That tag no longer shows on the page; other tags stay |
| TAG-11 | Some changes untagged | `render` | Logs `AI tags: N/M tickets and K/L ticketless changes tagged; tag the rest: python changelog.py enrich && python changelog.py render` |
| TAG-12 | Tagged changes | Open the page | Each change shows its tags as chips after its topic; a merged item shows the tags of all its changes once; hovering a chip says it was tagged by an LLM |
| TAG-13 | Same | Type `api` in the search box | Changes tagged `api` are listed |
| TAG-14 | `llm.changeTags` empty or missing | `enrich`, `render` | No tag calls, no tag log line, no chips |
| TAG-15 | Tagged changes, `llm.changeTags` lists N tags | `render`, open the page in light and dark theme | Each tag has its own color (hue `index × 360 / N`, in `llm.changeTags` order), the same color everywhere on the page; chip text stays readable in both themes |
| TAG-16 | A stored tag later removed from `llm.changeTags` | `render` | The tag is dropped (TAG-10); a tag not in the list would show as a plain, uncolored chip |
