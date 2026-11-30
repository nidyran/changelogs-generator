# Merge requests sent to the LLM

`enrich` asks `glab mr list --all --per-page 100 --search <ID>` and keeps (at most 5) the merge requests whose title,
description or source branch name the ticket ID as a whole. Logic: `mentions` and `merge_requests` in `src/enrich.py`.
Unit tests: `tests/test_merge_requests.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| MR-01 | MRs naming `PTFM-12`, `PTFM-123`, `SPTFM-12` (in the title or description) and a branch `feature/PTFM-12-a` | `enrich PTFM-12` | Only the first and the branch one are kept |
| MR-02 | An MR whose title ends with `PTFM-1` and whose description starts with `2` | `enrich PTFM-12` | Not kept: fields are not joined |
| MR-03 | A ticket named in more than 30 MRs | `enrich` | The request asks for 100 per page, so the matching MRs are not cut off by glab's default page of 30 |
