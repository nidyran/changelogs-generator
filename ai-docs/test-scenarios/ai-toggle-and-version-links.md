# AI labels button and version links

**AI labels** (button beside `Hotfix tags`) shows or hides everything written by AI: short titles, descriptions, component
tags, and their search matches. It is on when the page opens and is not remembered. The text stays in the page data; to
leave it out of the file, render without `out/ai-data.jsonl`. Changes are grouped by title, so they are grouped again on each switch.

A click on a version number or tag goes to the top of that version: its topmost change on the page. Logic: `setAI`,
`group`, `goTo` and `vlink` in `template/changelog.html`; unit tests: `test_ai_labels_toggle`,
`test_ai_button_hidden_without_ai_text` and `test_version_click_goes_to_its_top` in `tests/test_changes.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| AIT-01 | `out/ai-data.jsonl` with titles, descriptions and tags; `llm.replaceTitles` is `true` | `render`, open the page | `AI labels` is on; AI titles and tags show, descriptions are in the hover cards |
| AIT-02 | Same | Click `AI labels` | Original titles of tickets and ticketless changes; no tag, `AI` badge or AI description; searching a word used only in AI titles or tags finds nothing |
| AIT-03 | AI labels off | Click it again | The page is the same as in AIT-01 |
| AIT-04 | `llm.replaceTitles` is `false` | Switch off | Titles do not change; AI titles, descriptions and tags disappear |
| AIT-05 | No AI text in the page | Open the page | The button is not shown |
| NAV-01 | A version with changes | Click its timeline marker, or the version number or git tag (range when unreleased) on its card | The page scrolls to the top of that version, below the sticky headers, and the version is highlighted |
| NAV-02 | The topmost change is at most half a window below the top of the version's card | Same | The card header is at the top, with that change below it |
| NAV-03 | The topmost change is further down | Same | That change is at the top |
| NAV-04 | Version named in `Started from`, or line / version named in `Forked from`, or in the hover card (`Also in`, `Shipped in`) | Click it | As NAV-01; a version that is not on the page is plain text |
| NAV-05 | `Hotfix tags` off | In a hover card or `Started from`, click a hotfix version | `Hotfix tags` turns on, then as NAV-01 |
| NAV-06 | A search that hides the version | Click its dimmed marker | The search is cleared, then as NAV-01 |
| NAV-07 | A search that shows only some changes of the version | Click the version | Goes to the topmost change that matches; the search is kept |
| NAV-08 | A version with no changes | Click it | Goes to its card |

## Order of the changes in a version

The newest change by date is on top. Each version holds the dates after the previous release of its line, up to its own
date (the newest date on the page when it is unreleased and its line is active). Dates are per change, not per commit.
Logic: `place`, `real` and the slots in `render()`; unit test: `test_newest_change_is_on_top` in `tests/test_changes.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| ORD-01 | A change dated on or before the previous release | Open the page | It is at the bottom of the version's range (the day after the previous release on the ruler) and shows its own date |
| ORD-02 | Several changes at the same place | Same | Newest date first |
| ORD-03 | A change shared by several versions, older than the range of one of them | Same | One row, the lowest one in the range of all of them; it shows its earliest date, not the date of the row |
| ORD-04 | 4.1.x and 4.3.x unreleased, 4.4.1, 4.3.10, 4.3.9, 4.3.5 | Click each version | The change it goes to, or the first one under its card header, has the newest date of the version |
