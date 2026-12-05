# Which commits are listed, how they are grouped, and the backport badge

Every non-merge commit is listed, with or without a ticket, unless its subject matches one of `dedup.excludePatterns`.
Only commit metadata and ancestry are used; no patch or diff is read. Logic: `src/changes.py`, used by `src/fetch.py` (exclusion for the
lineage counts) and `src/process.py`; page: `changes(r)` and `bpTag` in `template/changelog.html`. Unit tests: `tests/test_changes.py`
(`SimilarityTest`, `BackportsTest`, `PipelineTest` runs fetch, process and render on a small repository). Grouping by similar
message and pairwise backports: `similar-messages.md`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| INC-01 | A ticketless commit of any type (e.g. `chore: tidy the build`) in a release that has tickets | `fetch`, `process`, `render` | Listed in that release |
| INC-02 | A commit with a one-word message (e.g. `typo`) | Same | Listed |
| INC-03 | A commit with an empty message | `fetch`, `process` | Kept, titled `(no commit message)` |
| INC-04 | `versions.develop.ref` is `origin/develop`; the local `develop` is behind it | `fetch`, `process` | The commits only on `origin/develop` are listed (run `git fetch` first) |
| INC-05 | Any listed commit, also one grouped under a ticket with another title | Search its full subject (with the `feat(...):` prefix), short hash or 40-character hash | Its change is found |
| EXC-01 | `chore(): release 4.3.0`, `chore: set version to 4.3.4-SNAPSHOT`, `Merge branch 'a' into 'develop'` | `process` | Left out; the log lists each pattern with its commit count and subjects |
| EXC-02 | `feat(): merge groups`, `fix: wip fixing docker build`, `fix: release script version commit` | `process` | Listed |
| EXC-04 | `chore: start 4.3.8-SNAPSHOT`, `chore(): rebase from develop`, `feat(): resolve conflict`, `ci: fix pages`, `fix(): fix integration test`, `feat(PTFM-418): sonar enhancement`, `chore(): patch 4.2.2` | `process` | Left out |
| EXC-05 | `chore: update Java version to 21`, `feat(): resolve conflict + fix unit test`, `feat(): fix integration test PTFM-2370`, `fix(): fix about controller from patch 4.2.2` | `process` | Listed |
| EXC-06 | A ticket with a `sonar enhancement` commit and other commits | `fetch`, `process` | The ticket stays, without that commit; excluded commits are not in the release's lineage counts either |
| EXC-07 | `chore(): v 4.1.4`, `chore: rebasing`, `fix: pipeline`, `docs: prepare release notes`, `test: mock audit ports`, `fix: code smells`, `fix(): fix remarks`, `delete unused files`, `feat(): enhancement` | `process` | Left out |
| EXC-08 | The same kinds of subject with a ticket: `docs: customer devices management concept PTFM-2854`, `docs(release_note): file upload  ptfm-2932`, `feat(PTFM-418): enhancement` | `process` | Listed |
| EXC-09 | Mixed messages or ones that say what changed: `docs: fixing some docs and made some sonar fixes`, `fix(process): enhancements`, `fix(chakra-react-select): upgrade version to 5.0.2`, `Feature/ptfm 1537` | `process` | Listed |
| EXC-10 | A ticket grouped by message with an earlier ticketless `fix and enhancement` commit | `process` | Without that commit, the ticket takes the version and date of its first remaining commit |
| EXC-11 | Version and build plumbing without a ticket: `Version`, `chore: set version 4.1.14-SNAPSHOT`, `Update latest version in antora.yml`, `chore: upgrade DS version`, `chore(deps): update @platform/web-bankerise-ui to version 1.0.15`, `change: branch for gitlab-ci`, `Make sure build passes`, `dummy commit`, `fix(ci): change wget to curl`, `chore(cicd): added nexus publish job` | `process` | Left out |
| EXC-12 | Documentation and housekeeping without a ticket: `Update docs - revert to latest`, `Doc release note`, `Edit CHANGELOG.md`, `feat(docs): added antora documentation site`, `fix(lint): lint all applications`, `chore: sync changes with develop`, `fix: rebase regression`, `release: corporate v1.3.7` | `process` | Left out |
| EXC-13 | The same words inside a product change or with a ticket: `fix: sync changes with develop PTFM-33`, `feat(cicd): changelog generation PTFM-5`, `fix: update docs table in the customer profile`, `feat(ci-score): show the credit score`, `fix(docs-viewer): open the pdf in a new tab`, `feat(): update version of the keycloak client PTFM-12` | `process` | Listed |
| EXC-03 | `excludePatterns` empty or missing | `process` | No non-merge commit is left out |
| EXC-14 | `excludePatterns` `^Merge branch '` and `^docs:` (no ticket guard in them); `ticketPatterns` `(?i)\b((?:ABC|XY)[-_ ]\d+)\b`; subjects `Merge branch 'feature/ABC-1653' into 'support/4.1.x'`, `docs: guide abc 12`, `docs(XY_3): api`, then `Merge branch 'develop' into 'main'`, `docs: guide`, `docs: SHA-256 notes` | `process` | The three naming a ticket are listed (the guard is in the code); the last three are left out |
| SQ-01 | A squash commit `Merge branch 'feature/PTX-7' into 'develop'` whose body starts with `Feature/ptx 7 add the login page` | `fetch`, `process` | Listed under ticket `PTX-7`, titled and typed from the first body line (`feature`) |
| SQ-02 | Subjects `Feature/gw-device` and `Bugfix/login redirect` | `process` | Typed `feature` and `fix` from the branch prefix (through `typeMap`) |
| SQ-03 | A real merge subject `Merge branch 'develop' into 'main'` (no ticket) | `process` | Left out by `excludePatterns` |
| GRP-01 | Two commits with the same ticket and different messages | `process` | One change |
| GRP-02 | Two ticketless commits with the same message of 3+ words, 100 days apart, then one 400 days after the first | `process` | The first two are one change, the third is another |
| GRP-03 | Two commits with the same one-word message | `process` | One change only when the author time is identical |
| GRP-04 | Same message, different tickets | `process` | Two changes |
| GRP-10 | A commit re-applied by a bad merge request or rebase: new sha, same message and author time, committed months later on the same line (a long message, then a one-word one), with `dedup.similarity` 1 and 0.9 | `process` | Each pair is one change listing both shas, no extra version; `--no-merges` in `fetch` and `dedup.excludePatterns` (rebase, merge, conflict subjects) still leave the merge and fix-up commits out |
| GRP-05 | A ticketless commit, then the same message with a ticket | `process` | One change, with that ticket |
| GRP-06 | A change with ticket `PTX-1`, then a commit naming `PTX-1` and `PTX-2` | `process` | One change listing both tickets; a later commit naming only `PTX-2` joins it |
| GRP-07 | `ticketPatterns` `["\b((?:PTFM|SHWRT)-\d+)\b"]`, subjects `fix(PTFM-12): SHA-256 and SL-16 for SHWRT-3`, `feat: ECDSA P-256, ORA-02264, SPTFM-3470` | `process` | Tickets `PTFM-12` and `SHWRT-3` only; the look-alikes are not tickets |
| GRP-08 | Several patterns: `(?<=\bCU-)[a-z0-9]+\b` (no group) and `\b(BKR-\d+)\b` | `process` | `CU-869fmwng2` gives the ID `869fmwng2` (the whole match), `BKR-7` gives `BKR-7` (the group) |
| GRP-11 | `ticketPatterns` `(?i)\b((?:PTFM|SHWRT)[-_ ]\d+)\b` and `(?<=\bCU-)[a-z0-9]+\b`; subjects `Feature/ptfm 2416`, `feat(PTFM_428)`, `ptfm-12`, `CU-ab12` | `process` | Tickets `PTFM-2416`, `PTFM-428`, `PTFM-12` (one spelling: upper-case letters, `-`, digits) and `ab12` (kept as written); `ptfm 2416` and `PTFM-2416` are one ticket |
| GRP-09 | `ticketPatterns` missing, empty, not a list, an empty string, or a pattern with two capture groups | `process` | Stops at once with a message naming `dedup.ticketPatterns`; nothing is written |
| BP-01 | A develop commit cherry-picked to a support branch (ticketless, long or one-word message) | `fetch`, `process`, `render` | `bp` is `{"<support version>": ["<develop version>"]}`; the badge shows on the support version only and its tooltip names the develop version |
| BP-02 | Separate commits with the same ticket and different messages on the two lines | Same | Marked as in BP-01 |
| BP-03 | A commit made before the support branch was created, with a follow-up for the same ticket on develop | Same | Not marked |
| BP-04 | One commit merged into both lines | Same | Not marked |
| BP-05 | Type `backport` in the page search | Search | Only changes with the badge match, plus any whose own text contains the word |
| DIFF-01 | `GIT_TRACE` set to a file | `fetch`, `process`, `render` | The trace has no `patch-id`, `git diff`, `format-patch`, `git cherry`, or `git log` with a patch or stat option |
| ENV-01 | `versions.environments` has `{version: "QA (release/qa)", line: "qa", from: "1.0.1", ref: "release/qa"}`; the branch is ahead of develop | `fetch`, `process`, `render` | An unreleased release on line `qa`, labelled with its `version`, listing only the commits not already on develop, a support branch or a tag |
| ENV-02 | A commit on `release/qa` with the same ticket as a develop/support change | `fetch`, `process` | The change keeps its backport badge between the support line and develop only; `qa` is neither source nor target |
| ENV-03 | A commit in both develop and `release/qa` | `process` | Listed under develop (environment ranges are processed last) |
| ENV-04 | A line without a number (`qa`) next to `1.10.x`, `1.9.x`, `1.2.x` | `render` | Columns: `qa`, `1.10.x`, `1.9.x`, `1.2.x` |
| ENV-05 | `versions.environments` missing | `process` | No environment column |
