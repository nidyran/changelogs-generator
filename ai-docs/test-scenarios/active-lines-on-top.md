# Active unreleased lines head their column (columns view)

In the columns view each card sits on the row of its date. An unreleased card (`releases[].un`) of a line that is still
active (not in `versions.closedLines` -> `meta.closedLines`) sits on the top row, the newest date in the changelog, even
when its last commit is older. Its changes keep their own dates. Logic: `TOP` and `c.hi` in `render()` of
`template/changelog.html`; unit test: `test_active_unreleased_card_on_top` in `tests/test_template_script.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| ACT-01 | `4.1.x (unreleased)` last commit 2026-11-23, newest date 2026-11-26, 4.1.x not closed | `render`, open the page | `4.1.14-SNAPSHOT` card on the top row (grid row 2), same row as `4.2.8-SNAPSHOT`, `4.3.13-SNAPSHOT`, `4.4.3-SNAPSHOT`, `4.5.0-SNAPSHOT`; header still says `last commit 2026-11-23` |
| ACT-02 | Same | Look at the 4.1.x column | Its changes stay on their own date rows (2026-11-23 and older), under the card |
| ACT-03 | `4.0.x` in `closedLines`, its unreleased last commit 2023-09-06 | Open the page | `Never released (line closed)` card stays on the 2023-09-06 row |
| ACT-04 | Tagged release of an active line | Open the page | Stays on its tag date row; the range of the unreleased card above it starts after that date |
