# Compare a version with another one

Each version box (tag or snapshot) has a **Compare** button next to **Copy changelog**. It opens a dialog that asks for
the other version, then shows what only one of the two has, both ways, grouped by type like the changelog. **Copy as
changelog** copies the comparison as Markdown and offers a shareable link (see `copy-version-changelog.md`). The **full git histories** of both versions are compared, not the changes
listed on their two boxes: 4.5.0-SNAPSHOT against 4.4.4-SNAPSHOT also counts what each inherited from older lines.

A change is a ticket with all its commits, or a ticketless change. A version has it when its history holds one of the commits:

- **In A, not in B**: only A has it. Marked `partly in B` when B has the change too, but A has more of its commits (e.g. a follow-up fix).
- **In both, as different commits (ported)**: each side has commits the other does not have, usually a cherry-pick. Listed in a closed section, and only counted in the copy. Git alone cannot tell a complete port from a partial one, so check this list when a backport may be incomplete.
- In both with the same commits: only counted.

`since X` after the date is the lowest version whose history holds the change, when it is not the compared version itself.
Tickets known only from the tracker have no commit, so they are in no history and are left out, like the commits matching
`dedup.excludePatterns`.

- `fetch`: the `rev-list` walk of the release tags (see `release-tags.md`) starts from every range head, unreleased branches included. `paths.raw` gets `inHeads` (sha -> hex bit mask, bit i = `ranges[i]`); `inTags` is its low bits, unchanged.
- `process`: `entries[].h` = the distinct masks of the change's commits. With a `paths.raw` from an older `fetch` (no `inHeads`) it logs a warning and writes no `h`.
- `render`: each distinct mask once in `meta.headSets`, as indexes in `releases`; each change holds its indexes `hs`. The platform page (3578 changes) grows from 11.14 to 11.20 MB.

Code: `HS`, `compare`, `compareMd`, `compareHtml`, `openCompare` and the `#cmp` dialog in `template/changelog.html`.
Unit tests: `PipelineTest.test_histories_of_changes`, `test_compare_versions` and `test_no_compare_button_without_histories` in `tests/test_changes.py`; `test_comparison` in `tests/test_version_md.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| CMP-01 | Tags, support, develop and environment branches | `fetch`, `process`, `render` | Each change's `hs` leads to every release and branch whose history holds one of its commits, unreleased ones included; a cherry-picked change has one list per commit |
| CMP-02 | Page built with `inHeads` | Click **Compare** on the develop snapshot's box | Dialog `Compare 4.5.0-SNAPSHOT with`, a list of every other version by line, newest first, snapshots with their branch; nothing chosen, no copy button yet |
| CMP-03 | Dialog open | Choose the 4.4.x snapshot | Counts, then `In 4.5.0-SNAPSHOT, not in 4.4.4-SNAPSHOT (n)` and the reverse, by type; each change with its title, tickets or commit linked, date, component tags and AI description |
| CMP-04 | Change merged into both lines; change cherry-picked to one of them | Compare the two lines | The merged one is only counted in both; the cherry-picked one is in the closed section `In both, as different commits (ported)` |
| CMP-05 | Ticket with one commit in both versions and a follow-up only in the first | Compare them | Listed under the first version, marked `partly in <other version>` |
| CMP-06 | Comparison with an older line | Click a version after `since` | The dialog closes and the page goes to that version |
| CMP-07 | The same two versions, started from the other box | Compare | The same two lists, swapped |
| CMP-08 | Comparison shown | **Copy as changelog**, paste in an editor | `## A compared with B`, a line with the counts, one `###` part per direction with `####` types and the bullets of **Copy changelog**; `partly in B` after the tickets; `No changes.` for an empty direction; button shows `Copied` for a moment |
| CMP-09 | `paths.raw` written before this feature | `process`, `render` | Warning `has no inHeads ... run fetch again`; the boxes have no **Compare** button |
| CMP-10 | AI labels off | Compare, copy | Original titles, no descriptions or tags, in the dialog and in the copy |
| CMP-11 | One change shown alone (clicked), dialog open | Press Esc twice | The first closes the dialog only, the second brings every change back. A click outside the dialog closes it too (browsers with `closedby` support) |
