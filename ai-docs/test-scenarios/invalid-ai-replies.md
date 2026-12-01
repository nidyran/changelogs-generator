# Invalid AI replies (enrich, render)

With `llm.model: "auto"` the endpoint may route a call to a safety-classifier model, which answers with a verdict
such as `{"User Safety": "safe", "Response Safety": "safe"}` instead of text. Such a reply (any JSON object, or text
holding `"User Safety"` / `"Response Safety"`) is never kept. Logic: `valid_text` in `src/common.py`, used by
`complete` in `src/enrich.py`, `render.py` and `ai_coverage`; unit test: `tests/test_valid_text.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| INV-01 | LLM returns a safety verdict, then text | `enrich <ID>` | With `--verbose`, log `invalid reply from <model>: ...; retry 1 in 5s`; the text is stored |
| INV-02 | LLM returns many invalid replies in a row, then text | `enrich <ID>` | Retried until the text comes; only the text is stored |
| INV-03 | A stored `desc` or `title` is a safety verdict | `enrich` (no `--force`) | That ticket is redone (description, title or both) |
| INV-04 | A stored `desc` is a safety verdict | Run `render` | Page shows no AI description for it; coverage lists it as missing |
| INV-05 | A stored `title` is a safety verdict | Run `render` | Page keeps the commit-based title |
| INV-06 | A description starting with `{` that is not JSON (e.g. `{tenant} ...`) | `enrich <ID>` | Kept as valid text |
