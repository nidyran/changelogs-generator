# AI description coverage (render)

`render` reports how many changelog tickets have an AI description, per release, and lists the missing IDs.
Logic: `ai_coverage` in `src/common.py`; unit test: `tests/test_ai_coverage.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| COV-01 | Every ticket has an AI entry with `desc` | Run `render` | `AI coverage: N/N ..., 0 missing`; no per-release or missing lines |
| COV-02 | Some tickets have no AI entry, or an entry with only `title` | Run `render` | Those tickets are counted as missing; each incomplete release logged as `<v>: ok/n`; missing IDs listed in release order |
| COV-03 | A ticket appears in two releases, without description | Run `render` | Counted once in the total and listed once as missing |
| COV-04 | `out/ai-data.jsonl` holds IDs not in the changelog | Run `render` | Unknown IDs do not count toward coverage |
| COV-05 | More than 30 tickets missing | Run `render` | First 30 IDs listed, followed by `...` and the `enrich` hint |
