# Page header and release timeline labels

The page title and heading carry the version range taken from the data: the lowest tagged release to the newest version,
tag or snapshot (`range()` in `template/changelog.html`). The subtitle says where a change is placed. In the release
timelines each version label stays inside its lane, and a label that would overlap the label kept on its right is hidden;
the marker's tooltip still names the version (`fitLabels()` / `declutter()`, rerun on resize). Unit tests:
`test_title_range_from_data`, `test_no_fixed_version_range`, `test_timeline_labels_fit` in `tests/test_template_script.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| HDR-01 | Config `title` = `Acme Changelog`; releases 1.0.0 … 1.1.3 tagged, develop snapshot `1.2.0-SNAPSHOT` | `fetch`, `process`, `render`, open the page | Heading `Acme Changelog: 1.0.0 → 1.2.0`; browser tab title `Acme Changelog 1.0.0 → 1.2.0` |
| HDR-02 | A new tag or snapshot (e.g. `4.6.0-SNAPSHOT`) in the data | `fetch`, `process`, `render`, open the page | Range ends at the new version without editing the template |
| HDR-03 | Closed line with the snapshot label `Never released (line closed)` | Open the page | That label is ignored for the range |
| HDR-04 | Any data | Read the subtitle | Counts, then: a change shows at the earliest tag that shipped it; one shipped on several lines shows on each, joined by a dashed connector |
| LBL-01 | Lanes with releases close in time (4.1.0 … 4.1.9, 4.0.x) | Open the page, look at the timelines | No two labels on the same side of a lane overlap; the newest labels are the ones kept |
| LBL-02 | Same | Hover a marker whose label is hidden | Tooltip shows `<version> · <date> · <n> tickets` |
| LBL-03 | Snapshot labels at the right end (`4.5.0-SNAPSHOT`, `4.3.13-SNAPSHOT`) | Open the page | Labels are fully inside the timeline box, not cut at the right edge |
| LBL-04 | Same | Resize the window narrower and wider | Labels are fitted again: hidden or shown to match the new width, never overlapping |
| LBL-05 | Search text that dims some markers | Type in the search box | Lanes redraw; labels are fitted again |
| LBL-06 | A line tagged on its branch tip's date: the snapshot ring sits on the new tag (`4.4.3` and `4.4.4-SNAPSHOT` on 2026-12-07, `4.4.2` label just left of the end) | Open the page | `4.4.4-SNAPSHOT` label shown (pulled inside the right edge), `4.4.2` label hidden: `fitLabels` places labels newest first (date order), not by left edge; unit test `test_timeline_newest_label_wins` |
