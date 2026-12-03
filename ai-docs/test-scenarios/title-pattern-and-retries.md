# Title pattern and LLM retries (enrich)

AI titles follow `<Keyword> <Module>: <what changed>`, the keyword from `llm.titleKeywords`; every LLM call is retried
until it succeeds, whatever the failure (`llm.retries` only limits the tracker requests). Logic: `title_ok`, `short_title`, `best_title`, `title_issues`, `complete`, `retry_after` in `src/enrich.py`; render report in `src/render.py`; unit tests:
`tests/test_title_pattern.py`, `tests/test_complete_retries.py`.

| Keyword | Use for |
|---|---|
| Add | a new capability, screen, endpoint or option |
| Fix | a bug fix; say what now works |
| Improve | an existing behaviour made better (usability, messages, validation, logging) |
| Speed up | a performance gain |
| Secure | a security fix or hardening |
| Upgrade | a dependency, framework or version bump |
| Configure | a new or changed configuration property or default |
| Migrate | a database or data migration (Liquibase, scripts) |
| Refactor | an internal restructuring without behaviour change |
| Remove | a removed or deprecated feature, option or code |
| Revert | a change that was undone |
| Document | documentation only |
| Test | tests only |
| Build | build, packaging or CI only |

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| TP-01 | LLM answers `Fix Lookups: saving works` | `enrich` (ticket without a title) | Title stored after one call |
| TP-02 | LLM answers off pattern, then on pattern | `enrich` (ticket without a title) | Second call says `does not follow`; the on-pattern title is stored |
| TP-03 | LLM answers off pattern twice | `enrich` (ticket without a title) | Second answer stored (both off pattern) |
| TP-04 | First answer on pattern but over 110 characters, second off pattern | `enrich` (ticket without a title) | First answer kept |
| TP-07 | Both answers on pattern and over 110 characters | `enrich` (ticket without a title) | Second call says `too long`; the shorter answer is stored |
| TP-08 | First answer on pattern and too long, rewrite on pattern and within the limit | `enrich` (ticket without a title) | Rewrite stored |
| TP-09 | First answer off pattern, rewrite empty | `enrich` (ticket without a title) | First answer stored |
| TP-10 | Stored titles over `llm.titleMaxChars` or off pattern (e.g. ABC-1711, 146 chars) | `render` | Log `AI short titles to redo: N ...`, one line per ticket (`ABC-1711: 146 chars`, `off pattern`) and `redo them: remove their "title" from `ai` in the data file, then python changelog.py enrich && python changelog.py render` |
| TP-11 | Every stored title fine | `render` | No `AI short titles to redo` lines |
| TP-05 | Keyword without module or text (`Fix: ...`, `Fix Lookups:`) | Pattern check | Rejected |
| TP-06 | `llm.titleSystemPrompt` contains `{keywords}` | Start `enrich` | Placeholder replaced by every keyword and its meaning |
| RT-01 | First call succeeds | `enrich` | One call, no retry |
| RT-02 | HTTP 400, network error, safety verdict, then text | `enrich` | Retried 3 times, logged with `--verbose` as `<error>; retry n in <s>s`; text stored |
| RT-03 | Response not JSON, without `choices`, or cut off | `enrich` | Retried like any other failure |
| RT-04 | 50 failures in a row (e.g. HTTP 429), then text | `enrich` | Retried until it succeeds, waiting 5 s, 10 s, 15 s... up to 60 s; text stored, nothing counted as failed |
| RT-05 | HTTP 429 with `Retry-After: 30` | `enrich` | Next try after 30 s |
| RT-06 | HTTP 429 with `Retry-After` as a date | `enrich` | Next try at that date; a past date or unreadable value gives the usual wait |
| RT-07 | HTTP 429 with `Retry-After` over 1 hour | `enrich` | Next try after 1 hour |
| RT-08 | LLM endpoint down | `all`, then Ctrl+C | `enrich` keeps retrying and `render` does not start; Ctrl+C stops the run once the requests under way end; finished changes are in `ai` in the data file |

## LLM sampling settings

`llm.temperature` (default 0.2, 0 to 2) and `llm.maxTokens` (default 2048, whole number from 1) are sent with every call as `temperature` and `max_tokens`;
`enrich --temperature T --max-tokens N` overrides them for one run. Logic: `setting` in `src/enrich.py`; tests: `LlmSettingsTest` in `tests/test_complete_retries.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| LLM-01 | `llm.temperature` and `llm.maxTokens` missing (or `null`) | `enrich` | Requests carry `temperature` 0.2 and `max_tokens` 2048 |
| LLM-02 | `llm.temperature` 0, `llm.maxTokens` 512 | `enrich` | Requests carry 0 and 512 (0 is a value, not missing) |
| LLM-03 | `--temperature 0.7 --max-tokens 300` with other values in the config | `enrich` | The flags win for that run |
| LLM-04 | `llm.temperature` 3, `"hot"` or `true`; `llm.maxTokens` 0, 12.5 or -5 | `enrich` | Stops before any call: `llm.<name> must be a ... number from <lo> to <hi>` |
| LLM-05 | `llm.reasoningEffort` `"none"` (shipped `config.json`) | `enrich` | Requests carry `reasoning_effort: "none"` (reasoning off where the model supports it) |
| LLM-06 | `llm.reasoningEffort` missing or `null` | `enrich` | Requests have no `reasoning_effort` field (the model's default applies) |
| LLM-07 | `llm.reasoningEffort` `"off"`, `"max"`, `""`, `0` or `true` | `enrich` | Stops before any call: `llm.reasoningEffort must be one of none, minimal, low, medium, high` |
