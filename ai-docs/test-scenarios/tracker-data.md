# Tracker ticket data for the LLM (name and description)

`src/tracker.py` reads each ticket's name and description from the issue tracker's REST API (`tracker.api` in the
config) and caches them in `paths.trackerCache` (default `out/tracker-data-cache.json`; a ClickUp setup can use
`out/clickup-data-cache.json`), keyed by ticket ID. `enrich` passes them to the LLM with the merge requests and commit
messages for the description, the short title and the tags. The engine names no tracker: URL, headers (token from an
environment variable), and the JSON paths of the name and description are config.
Code: `src/tracker.py` (`Tracker`, `cache_path`, `expand`, `field`), `src/enrich.py` (`tracker_part`, `prompt`,
`title_prompt`, `tags_prompt`, `one`), `changelog.py` (`tracker` step). Unit tests: `tests/test_tracker.py`,
`tests/test_title_prompt.py` (`TrackerInPromptsTest`), `tests/test_generic_config.py`.

ClickUp example (`config.local.json`):

```json
"api": {"url": "https://api.clickup.com/api/v2/task/{id}?custom_task_ids=true&team_id=<team>",
        "headers": {"Authorization": "${CLICKUP_API_TOKEN}"}, "name": "name", "desc": "text_content", "workers": 4}
```

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| TRK-01 | `tracker.api` set, token variable set, empty tracker cache | `python changelog.py tracker` | `N ticket(s) to load`; one line per ticket with its name and description length; `out/clickup-data-cache.json` holds `{name, desc, at}` per ticket |
| TRK-02 | Every ticket cached | `python changelog.py tracker` | `0 ticket(s) to load`; no request |
| TRK-03 | Ticket cached | `python changelog.py tracker <ID> --refresh` | The ticket is fetched again and its cache entry replaced |
| TRK-04 | Token variable not set, a ticket not cached | `tracker` or `enrich` | Stops with `tracker.api uses ${CLICKUP_API_TOKEN}, which is not set: set it, or remove tracker.api from the config` |
| TRK-05 | Token variable not set, every needed ticket cached | `enrich` | Runs; the cached tracker data is used, no request |
| TRK-06 | Wrong token | `tracker` | Stops with `tracker.api refused the request (HTTP 401 …): check the token in tracker.api.headers` |
| TRK-06b | Some tickets of prefix `ABC` already read; the tracker refuses (HTTP 401/403) a ticket `TYPO-1` whose prefix was never read (ClickUp: `"Team not authorized"` for an unknown custom ID prefix) | `tracker` | `TYPO-1: refused (HTTP 401 …); prefix never read, cached as not found` with `--verbose`; cached as `{"notFound": true, "refused": true}`, not asked again; the run goes on. A refusal for a prefix already read, or before any ticket was read, stops as in TRK-06 |
| TRK-07 | Ticket ID unknown to the tracker | `tracker <ID>` | `<ID>: not found`; cached as `{"notFound": true}`, not asked again; enrich uses the commits and MRs only |
| TRK-08 | Tracker rate limit hit (HTTP 429) | `tracker` | The request waits (`Retry-After`, or until `X-RateLimit-Reset`, at most 120 s) and goes on; not counted as a retry |
| TRK-09 | Tracker unreachable | `tracker` | Each ticket retried `llm.retries` times, then `<ID>: tracker request failed after N retries: …`; nothing cached for it; exit 1. In `enrich` the ticket is still sent to the LLM without tracker data (`<ID>: no tracker data, written from MRs and commits: …` with `--verbose`), not counted as failed |
| TRK-10 | ID with an exempt prefix (`ORA-`) or a ticketless change (`commit:<sha>`) | `tracker`, `enrich` | Never fetched; enrich prompts have no tracker part |
| TRK-11 | No `tracker.api` in the config | `tracker` | `no tracker.api in the config: no tracker data to load`; enrich runs as before |
| TRK-12 | Ticket cached with a name and description | `enrich --dry-run <ID>` | The description, title and tags prompts each contain `ClickUp ticket: <name>` and the description on the next line (`(no description)` when empty), plus the commit messages and MRs |
| TRK-13 | Ticket with no MR and no commit messages but tracker data | `enrich <ID>` | Not skipped: the LLM writes the text from the tracker data |
| TRK-14 | AI text written before tracker data existed | `enrich --force` (or `all --force`) | Descriptions, titles and tags are written again with the tracker data |
| TRK-15 | `paths.trackerCache` not set | `tracker` | The cache is `out/tracker-data-cache.json` |
| TRK-16 | Ticket the tracker refuses (HTTP 401 for a read prefix, e.g. no access to the Space) | `enrich <ID>` or `all` | `<ID>: no tracker data, written from MRs and commits: …` with `--verbose`; description, title and tags written by the LLM from MRs and commits; not counted as failed; the ticket is rendered with its AI text |
