# Click a change: only that change and its backports

A click on a change hides every other change. What stays: the change, the same change on the other lines (its backports and
where it was ported from), their version cards and their columns, side by side. The boxes are on one horizontal row whatever
their dates; each keeps its own date. The date scale and the `line starts here` boxes are hidden, as the boxes are no longer
placed by date. The release timelines at the top stay.

The change is remembered by its ticket ids or commit, not by its title, so the `AI labels` switch does not lose it. When a line
shipped the change in several versions, the one shown is the same as on the full page.

Logic: `focus`, `focusKeys`, `setFocus` and the `focus` block of `render()` in `template/changelog.html`; unit test:
`test_click_shows_a_change_with_its_backports` in `tests/test_changes.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| FOC-01 | A change backported to other lines | Click its box (not its title link) | Only its boxes are left, one per line, in neighbouring columns on one row, joined by the dashed band; `Show all changes` appears next to `AI labels` |
| FOC-02 | A change shipped on lines whose version dates do not overlap (on the full page its boxes are on different rows) | Click it | Same as FOC-01: one row; each box shows its own date and `(+N d)` after the earliest one |
| FOC-03 | A change without backport | Click it | Only this change, under its version card |
| FOC-04 | FOC-01 done | Click one of the boxes, or `Show all changes`, or press Esc | Every change is back, scrolled to the place left; the button is hidden |
| FOC-05 | A `Similar titles` box with several changes | Click one of its changes, go back, then click the box beside its changes | First only the clicked change; then the whole box |
| FOC-06 | Any change | Click its title link, or a button; or select text in the box | The link or button works, the text is selected; the other changes stay |
| FOC-07 | Search `backport`, then a change clicked | Go back | While focused, all versions of the change show, also those the search hides; after, the search result is back |
| FOC-08 | FOC-01 done | Type in the search, or click a version or line name | The focus ends: the search result, or the version / line on the full page |
| FOC-09 | FOC-01 done, page with AI text | Click `AI labels` twice | The same change stays, with its original title, then its AI title |
