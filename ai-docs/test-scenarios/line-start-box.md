# "Line starts here" box (columns view)

The columns (vertical) view has one column per line (`4.5.x`, `4.4.x`, `qa`, ...). Each column ends with a dashed box that says
where the line starts, taken from the line's oldest release (earliest date, a tag before an unreleased range on the same date):
the fork point and the tag or branch the line was cut from. Logic: `lineStart(l, rs)` in `template/changelog.html` (uses the
release's `frm` and `fk` from `process`), placed in the last grid row by `render()`. Unit test: `test_line_start_box` in
`tests/test_template_script.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| LST-01 | Line `4.4.x`, oldest release `4.4.0` with `fk.behind > 0` (4.3.12 has commits not in it) | Open the page, scroll to the bottom of the columns | The `4.4.x` column ends with `LINE STARTS HERE` / `4.4.x forked at 55d2c07 (2026-05-15) from the 4.3.x line`; `4.3.x` is a link to 4.3.12 |
| LST-02 | Line whose oldest release has `fk.behind = 0` (`4.1.x` from `4.0.3`) | Same | `4.1.x started from 4.0.3 (2023-07-12)` |
| LST-03 | A line with no tag yet (`4.5.x` develop, `qa` environment) | Same | The box is taken from its unreleased range: `from` is the base (`4.4.2`, `1.3.2`) |
| LST-04 | Line without lineage data (old data file) but with `frm` | Same | `<line> started from <frm>`, no date; the tooltip reads `Starts from <frm>` |
| LST-05 | A release without `frm` | Same | No box for that line |
| LST-06 | Hover the box | Hover | The tooltip is the lineage tooltip of the card: fork point, last release in its history, new commits, commits not included |
| LST-07 | Search text typed that hides the line's oldest card | Type in the search box | The box stays (it uses all releases, not the filtered cards) |
| LST-08 | A closed line (`4.0.x`) | Open the page | Same box at the bottom of its dotted rail |
| LST-09 | Line `4.1.x`, oldest release `4.1.0` started from `4.0.3` (`fk.date` 2023-07-12), 3 of its changes dated before it (2023-07-04) | Open the page, columns view | No `4.1.x` change is shown below 2023-07-12: the 3 older changes sit on 2023-07-13 (their own date stays on the item). Logic: the oldest card's `lo` in `render()` = `fk.date`, else the date of the `frm` tag, else unbounded. Unit test: `test_line_starts_after_its_fork` |
| LST-10 | Line `4.4.x`, oldest release `4.4.0` forked from the history of `4.3.12` at 55d2c07 (2026-05-15) | Same | No `4.4.x` change below 2026-05-15 (the fork date, as the box says), not 4.3.12's tag date |
