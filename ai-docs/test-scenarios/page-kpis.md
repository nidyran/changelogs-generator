# Key figures at the top of the page

Under the subtitle, the page header shows a row of key figures (`meta.kpis`, computed by `kpis()` in `src/common.py`
during `render`, drawn by `kpiTiles()` in `template/changelog.html`). Each tile's tooltip gives the detail. `render`
also logs them on one `KPIs:` line. The LLM request count comes from `enrich`: each record of `out/ai-data.jsonl`
carries `calls` (requests sent for that change) and `retries` (failed ones that were sent again); `enrich` ends with
`<n> LLM request(s) sent, <m> of them failed and retried`. The noise figure comes from `process`: `meta.commits` holds
the distinct commits of every range (`scanned`; ranges overlap, so a commit is counted once) and those excluded by
`dedup.excludePatterns` (`excluded`).
Unit tests: `tests/test_kpis.py`, `test_requests_counted` in `tests/test_complete_retries.py`.

| Tile | Value | Tooltip |
|---|---|---|
| release tags | releases that are not unreleased lines | `<n> tagged releases on <m> version lines` |
| commits | distinct commits of the listed changes (excluded and duplicate commits are not counted) | `<n> commits in <m> listed changes` |
| `<tracker>` tickets | distinct ticket IDs of the changelog | |
| `<tracker>` link rate | commits of changes that name a ticket / all listed commits | also the share of changes naming a ticket |
| LLM calls | sum of `calls` over every record of the last `enrich` run (`n/a` when no record has it) | changes counted, failed and retried requests |
| unreleased changes | changes whose versions (`v` and `a`) hold no tag: only on the develop snapshot or environment branches | tickets not in any tag, then one line per unreleased version with its changes |
| noise filtered | `excluded` / `scanned` of `meta.commits` (`n/a` when `process` predates the count) | both counts |

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| KPI-01 | `process` done, tracker `ClickUp` | `render`, open the page | Seven tiles under the subtitle: release tags, commits, ClickUp tickets, ClickUp link rate, LLM calls, unreleased changes, noise filtered; numbers with thousands separators |
| KPI-02 | `out/ai-data.jsonl` written by an older `enrich` (no `calls`) or missing | `render`, open the page | LLM calls tile shows `n/a`; `render` logs `LLM requests unknown (no count in the AI results: run enrich)` |
| KPI-03 | LLM endpoint failing then recovering | `enrich`, then `render` | `enrich` ends with the requests sent and how many were retried; the tile shows the same total, its tooltip the retries |
| KPI-04 | Any data | Hover each tile | Tooltip gives the detail (lines, changes, change link rate, retries) |
| KPI-05 | Any data | Scroll the page | Tiles stay in the sticky header; the column headers sit right under it (`--hh` follows the header height) |
| KPI-06 | A change on develop also ported to a support line and tagged there | `process`, `render` | Not counted in unreleased changes; its ticket not in unreleased tickets |
| KPI-07 | `out/changes.json` written before `meta.commits` existed | `render` only | Noise tile shows `n/a`; `render` logs `noise unknown (no commit counts in the changes: run process)`; after `process` + `render` it shows a percentage |
| KPI-08 | Same commit in several ranges (support line and develop) | `process`, `render` | Counted once in `scanned` (and in `excluded` when it matches a pattern) |
