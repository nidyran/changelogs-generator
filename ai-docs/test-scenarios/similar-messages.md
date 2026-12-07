# Similar commit messages: grouping and backports

Commits are grouped into one change by ticket, else by the same message, else by a similar message: the normalized
messages (no `feat(...):` prefix, ticket IDs, case or punctuation) have a `difflib` ratio of at least `dedup.similarity`
(`config.json`: 0.9; `1` = identical only). A similar message still has to pass the other grouping rules: at least
`dedup.subjectMinWords` words, authored within `dedup.subjectMaxDays` of the change's first commit, and it never joins two
changes that both have tickets. When several changes are close enough, the most similar one wins (the oldest on a tie).
Backports are decided per pair of commits of a change: by a shared ticket when both commits name tickets, else by a
similar message; the history rule (neither line reaches the other's commit, `reach` in `out/raw-data.json`) is unchanged.
Code: `Changes._find`, `_most_similar`, `related`, `backports`, `similar` in `src/changes.py`; `dedup.similarity` in the
config (`changelog.py` prints it in the `dedup` line of the parameters). Unit tests: `tests/test_changes.py`
(`SimilarityTest`, `PortWordingTest`, `BackportsTest`). See also `inclusion-and-backports.md` (GRP, BP rows).

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| SIM-01 | `dedup.similarity` 0.9; ticketless `fix: keep the user session alive while idle` on 1.0.0, then `keep the user session alive when idle` 3 days later on 1.1.0 (ratio 0.96) | `process` | One change: `commits` are both shas, `also` is `["1.1.0"]` |
| SIM-02 | `dedup.similarity` 1; the same first commit, then `keep the user session alive when idle` | `process` | Two changes (only identical messages join). `Keep the user session alive while idle.` (same message once normalized) still joins the first |
| SIM-03 | `dedup.similarity` 0.9; the first commit, then `fix: show the account balance on login` a day later, and `keep the user session alive when idle` 121 days later (`subjectMaxDays` 120) | `process` | Each is a change of its own: a different message does not join, a similar one past `subjectMaxDays` does not join |
| SIM-04 | `dedup.similarity` 0.5; `PTX-1 keep the user session alive while idle`, then `PTX-2 keep the user session alive when idle` | `process` | Two changes: a message never joins two different tickets |
| SIM-05 | `dedup.similarity` 0.8; `PTX-1 keep the user session open while idle` and `PTX-2 keep the user session alive while idle` (two changes, kept apart by their tickets), then the ticketless `keep the user session alive when idle` | `process` | The ticketless commit joins the `PTX-2` change (ratios 0.865 and 0.96): the most similar change wins |
| SIM-06 | `dedup.similarity` 0.7; ticketless `add correlation reference and max executions limit to OTP challenge` on 4.3.8, then 208 days later `PTX-4161 backport OTP correlation reference and max executions limit to 4.1.x` and `PTX-4161 drop {channel} from correlation template ...` on 4.1.x (`PortWordingTest`) | `process` | One change with ticket `PTX-4161`: the leading `backport` and trailing `to 4 1 x` are dropped before comparing (ratio 0.80) and a backport-worded message is exempt from `subjectMaxDays`; same result in either processing order |
| SIM-07 | As SIM-06 but both messages plain (no `backport`), 208 days apart, `subjectMaxDays` 120 | `process` | Two changes: only backport-worded messages bypass `subjectMaxDays` |
| SIM-08 | `dedup.similarity` 0.9; `PTX-7` change whose first message differs, a second `PTX-7` commit `keep the user session alive when idle`, then the ticketless `keep the user session alive when idle` | `process` | The ticketless commit joins the `PTX-7` change: every message of a change is compared, not only the first |
| SIM-09 | One change shipped in 4.3.8 (commit date 05-15), 4.3.9 (05-18) and 4.1.x (12-02) | `process`, `render` | Each version column shows the day the change was added there (`dv` per entry and ticket row in `out/raw-data.json`), not the day of the first commit processed. A change shipped in parallel lines (e.g. a backport) is one horizontal row across their columns, placed at the earliest date; each box shows its own effective date, with a `(+N d)` hint after the row date when it came later. Kept apart only when no date fits every version's range. Not covered by a unit test: check on the page |
| SBP-01 | Ticket `PTX-1` on both lines with different wording (`PTX-1 fix the login page` on 1.1.0, `PTX-1 rework the token store` on 1.0.1) | `process`, `render` | One change; `bp` is `{"1.0.1": ["1.1.0"]}`: a shared ticket makes it a backport whatever the wording |
| SBP-02 | No tickets: `fix: keep the user session alive while idle` on 1.1.0, `keep the user session alive when idle` on 1.0.1, `dedup.similarity` 0.9 | `process`, `render` | One change; `bp` is `{"1.0.1": ["1.1.0"]}`: a similar message makes it a backport |
| SBP-03 | One commit without ticket (`fix the login page redirect` on 1.1.0) and one with a ticket and the same message (`PTX-1 fix the login page redirect` on 1.0.1) | `process`, `render` | One change with ticket `PTX-1`; `bp` is `{"1.0.1": ["1.1.0"]}`: when one commit has no ticket, the message decides |
| SBP-04 | As SBP-01, but the newer line's history reaches the older line's commit (merged forward) | `process`, `render` | `bp` is `{}`: an inherited commit is not a backport |
