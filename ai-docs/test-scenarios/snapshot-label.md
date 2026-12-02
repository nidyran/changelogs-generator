# Snapshot label of an unreleased range

An unreleased range (support branch, develop, environment branch) is labelled with the next snapshot version, `releases[].snap`.
Logic: `snapshot()` in `src/fetch.py` (stored in `paths.raw` as `snap`, copied by `process` into `releases[].snap`). It reads `pom.xml` at the branch tip (`git show <to>:pom.xml`):

1. `<revision>X.Y.Z-SNAPSHOT</revision>` (`.SNAPSHOT` is read the same) (CI-friendly pom whose `<version>` is `${revision}`), else
2. the first literal `<version>X.Y.Z-SNAPSHOT</version>`;

the value is used only when it starts with the range's line (`1.4.` for `1.4.x`). Otherwise the label is the `from` tag with the
patch + 1 and `-SNAPSHOT` (a guess). An environment branch (`versions.environments`) keeps its own `version` text.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| SNAP-01 | Branch pom has `<version>4.5.0-SNAPSHOT</version>`, line `4.5.x` | `fetch`, `process` | `snap` is `4.5.0-SNAPSHOT` |
| SNAP-02 | Branch pom has `<version>${revision}</version>` and `<revision>1.4.0-SNAPSHOT</revision>`, line `1.4.x`, `from` `1.3.2` | `fetch`, `process` | `snap` is `1.4.0-SNAPSHOT`, not `1.3.3-SNAPSHOT` |
| SNAP-03 | Support branch `support/1.3.x` with `<revision>1.3.3-SNAPSHOT</revision>` | `fetch`, `process` | `snap` is `1.3.3-SNAPSHOT` |
| SNAP-04 | Pom has both a `<revision>` and a dependency `<version>9.9.9-SNAPSHOT</version>` | `fetch`, `process` | The `<revision>` wins |
| SNAP-05 | Pom version is not a snapshot, is missing, or belongs to another line (`<revision>1.3.5-SNAPSHOT</revision>` on a `1.4.x` range) | `fetch`, `process` | Fallback: `from` patch + 1, e.g. `1.3.3-SNAPSHOT` for `from` `1.3.2` |
| SNAP-06 | `versions.environments` entry `QA (release/qa)` | `fetch`, `process` | `snap` is `QA (release/qa)` |
| SNAP-07 | Retail repo (`showcase-retail`), `origin/develop` | `fetch`, `process`, `render`, open the page | The develop card reads `1.4.0-SNAPSHOT` (Kestra run 2026-12-01, before the fetch/process split: build log shows `snapshot 1.4.0-SNAPSHOT`; page card not opened) |
| SNAP-08 | Support branch pom has `<version>1.2.1.SNAPSHOT</version>` (dot, as in retail `support/1.2.x`), last tag `1.2.1` | `fetch`, `process` | `snap` is `1.2.1-SNAPSHOT` from the pom, not `1.2.2-SNAPSHOT` from the tag; covered by `test_snapshot_label_reads_revision_property` (`1.0.2.SNAPSHOT` -> `1.0.2-SNAPSHOT`) |
