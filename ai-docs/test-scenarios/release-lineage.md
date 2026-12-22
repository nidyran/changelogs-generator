# Release lineage (where each release starts)

`fetch` compares each release (`to`) with the head before it (`frm`) and stores the result in `releases[].fk`; the page shows
it under each release header in all views as one short line (details in its tooltip), and the release timelines
draw where each line starts (`forks` in the template). Logic: `lineage` and `spans` in `src/common.py`, wired in `src/fetch.py` (stored in `paths.raw`, copied by `process` into `releases[].fk`);
page text: `lineage(r)` in `template/changelog.html`. Unit test: `tests/test_lineage.py`.

`fk` fields: `sha`/`date` of the fork point (`git merge-base frm to`), `base` = last release tag before it (`git describe`,
pre-release tags such as `-BETA1` excluded) and `after` = commits since that tag, `ahead` = commits only in `to`,
`behind` = commits of `frm` not in `to`, `missing` = releases of `frm`'s line after `base` and up to `frm` that have commits
not in `to`, as `first – last` spans per line. Commits matching `dedup.excludePatterns` are not counted.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| LIN-01 | `frm` is an ancestor of `to` (4.3.11 -> 4.3.12) | Run `fetch`, `process`, `render` | Header: `Started from 4.3.11`; tooltip: `4.3.11 is an ancestor of 4.3.12`, `Last release in its history: 4.3.11`, `42 new commits` |
| LIN-02 | `to` forked from an older point of `frm`'s history (4.3.12 -> 4.4.0) | Run `fetch`, `process`, `render` | Header: `Forked from the 4.3.x line on 2026-05-15 (55d2c07), 356 commits after 4.3.3` (`4.3.x` links to 4.3.12; when `frm` is a branch its name is shown instead; the part after the commit is left out when `base` is null or `after` is 0); tooltip: `Fork point: git merge-base 4.3.12 4.4.0`, `Last release in its history: 4.3.3 + 356 commits`, `76 new commits`, `Not included: 4.3.4.23102025 – 4.3.12, 99 commits of 4.3.12 (their fixes show here only if ported)` |
| LIN-03 | Only the release commit of `frm` is outside `to` (4.3.7 -> 4.3.8, 4.4.0 -> 4.4.1) | Run `fetch`, `process` | `behind` 0, `missing` empty; shown as LIN-01 |
| LIN-04 | A release of `frm`'s line before `base` is not an ancestor (4.3.1 for 4.4.0, base 4.3.3) | Run `fetch`, `process` | Not listed in `missing` |
| LIN-05 | No release tag before the fork point (4.0.0-ALPHA1 -> 4.0.0) | Run `fetch`, `process` | `base` null, `after` 0; the tooltip has no "Last release in its history" line |
| LIN-06 | `frm` and `to` share no history | Run `fetch`, `process` | `fk` null; no lineage line on the page |
| LIN-07 | Unreleased develop (4.4.2 -> develop) | Run `fetch`, `process`, `render` | Tooltip: `Not included: 4.4.0 – 4.4.2, 101 commits of 4.4.2 ...` |
| LIN-08 | Template edited | Run `python -m unittest discover -s tests` | `test_template_script` runs `node --check` on each `<script>` block of `template/changelog.html` and fails on a syntax error (an error there leaves the page empty); skipped when node is not installed |
| LIN-09 | A line whose first release starts from another line (4.4.0 from 4.3.12) | Open the page, look at the release timelines | A dashed connector leaves the 4.3.x lane at the fork date (2026-05-15, small circle), rises to the 4.4.x lane and runs to the 4.4.0 marker; hover: `4.4.0 started from 4.3.x at 55d2c07 (2026-05-15), after 4.3.3`. One connector per line: 4.1.x, 4.2.x, 4.3.x, 4.4.x, 4.5.x (develop, yellow: LIN-12) |
| LIN-10 | Window resized | Resize the browser | The connectors are redrawn at the new lane width |
| LIN-11 | Template edited | Run the unit tests | `test_lineage_text` checks the header line and the tooltip text of a forked and an ancestor release |
| LIN-12 | A line with no release yet, forked from another line (4.5.x: only the develop snapshot; `qa`) | Open the page, look at the release timelines | Its connector is yellow all the way from the fork point (the small circle on the parent lane stays blue) to the snapshot marker; no blue dashes along the line |
| LIN-13 | A line with a release and a snapshot after it (4.4.x) | Same | Blue connector up to its first release, solid line between its releases, yellow dashes from its last release to the snapshot |
| LIN-14 | A line with no release yet and no lineage data (`fk` null), or whose parent line is not on the page | Same | No connector; yellow dashes from the date of the version it is compared with to the snapshot |
| LIN-07 | Range of 16273 commits of which only 88 are new (platform 4.2.3: 7717 already in other releases, 8468 excluded) | Run `fetch`, `process`, `render` | Below the header: `Only 88 of its 16,273 commits are new here: 7,717 are shown in other releases, 8,468 are excluded (ci, docs, version bumps).` |
| LIN-08 | `ahead` under 100, or at least a tenth of the commits are new, or no `st` (old data file) | Run `render` | No note |
