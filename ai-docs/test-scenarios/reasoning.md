# Reasoning: why a change was grouped and why it is, or is not, a backport

Logic: `Changes._find`, `_most_similar`, `relation`, `backports(..., why)` in `src/changes.py`; `x["why"]` written by `src/process.py` (config `dedup.explain`, default true); "Copy reasoning" button in the hover card of `template/changelog.html`.
Tests: `BackportsTest` (`test_why_*`, `test_message_with_three_new_words_*`) in `tests/test_changes.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| RSN-01 | A commit without ticket and a ported commit with the same ticketless message on a newer line | `process` | The change's `why` has one `joined - ...` line per commit and a `BACKPORT in <version> from <version>` line with the relation (`one has a ticket: messages compared, ratio ...`) |
| RSN-02 | The newer line's history contains the older commit | `process` | The `why` line says `not a backport, <sha> is in the history of line <line> (inherited or merged)` |
| RSN-03 | A commit whose message is no match for any change | `process` | Its `why` line says `new change` and names the closest message with its ratio and `dedup.similarity` (or `both changes have tickets` / `authored more than dedup.subjectMaxDays apart`) |
| RSN-04 | A message with 3 or more words no other change has | `process` | The similar change is still found: the candidates come from the rarest words the changes share |
| RSN-05 | `--verbose` | `process` | Every commit logs `grouping <why line>`; every change on several lines logs its backport verdicts. Default: only `backports: N changes (M ... checked)` |
| RSN-06 | `dedup.explain` false | `process`, `render` | No `why` in the page data, no "Copy reasoning" button |
| RSN-08 | A ticketless change (older version) and, later, a ticketed change whose second commit has a message similar to it (>= `dedup.similarity`) | `process` | The two changes become one: the earlier change survives with the ticket, all commits and every version; its `why` says `merged into the change of <sha>`; backports are checked across all its lines |
| RSN-07 | A change shown on the page | Hover the change, click "Copy reasoning" | The clipboard holds the tickets, commits, versions, marked backports and each `why` line |
