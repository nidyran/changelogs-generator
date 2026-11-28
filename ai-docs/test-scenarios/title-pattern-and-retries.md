# Title pattern and LLM retries (enrich)

AI titles follow `<Keyword> <Module>: <what changed>`, the keyword from `llm.titleKeywords`; every LLM call is retried up
to `llm.retries` (3) times on any failure. Logic: `title_ok`, `short_title`, `best_title`, `title_issues`, `complete` in `src/enrich.py`; render report in `src/render.py`; unit tests:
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
| TP-01 | LLM answers `Fix Lookups: saving works` | `enrich <ID> --force-titles` | Title stored after one call |
| TP-02 | LLM answers off pattern, then on pattern | `enrich <ID> --force-titles` | Second call says `does not follow`; the on-pattern title is stored |
| TP-03 | LLM answers off pattern twice | `enrich <ID> --force-titles` | Second answer stored (both off pattern) |
| TP-04 | First answer on pattern but over 110 characters, second off pattern | `enrich <ID> --force-titles` | First answer kept |
| TP-07 | Both answers on pattern and over 110 characters | `enrich <ID> --force-titles` | Second call says `too long`; the shorter answer is stored |
| TP-08 | First answer on pattern and too long, rewrite on pattern and within the limit | `enrich <ID> --force-titles` | Rewrite stored |
| TP-09 | First answer off pattern, rewrite empty | `enrich <ID> --force-titles` | First answer stored |
| TP-10 | Stored titles over `llm.titleMaxChars` or off pattern (e.g. PTFM-1711, 146 chars) | `render` | Log `AI short titles to redo: N ...`, one line per ticket (`PTFM-1711: 146 chars`, `off pattern`) and `redo them: python changelog.py enrich --force-titles <IDs> && python changelog.py render` |
| TP-11 | Every stored title fine | `render` | No `AI short titles to redo` lines |
| TP-05 | Keyword without module or text (`Fix: ...`, `Fix Lookups:`) | Pattern check | Rejected |
| TP-06 | `llm.titleSystemPrompt` contains `{keywords}` | Start `enrich` | Placeholder replaced by every keyword and its meaning |
| RT-01 | First call succeeds | `enrich <ID>` | One call, no retry |
| RT-02 | HTTP 400, network error, safety verdict, then text | `enrich <ID>` | Retried 3 times, logged `<error>; retry n/3 in <s>s`; text stored |
| RT-03 | Response not JSON, or without `choices` | `enrich <ID>` | Retried like any other failure |
| RT-04 | 4 failures in a row | `enrich <ID>` | `LLM call failed after 3 retries: <last error>`; ticket logged as failed, other workers continue |
| RT-05 | HTTP 429 with `Retry-After: 30` | `enrich <ID>` | Next try after 30 s |
