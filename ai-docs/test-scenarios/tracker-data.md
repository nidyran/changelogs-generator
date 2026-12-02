# Tracker ticket titles for the LLM

`src/tracker.py` reads each ticket's title from the issue tracker's REST API (`tracker.api` in the config) and caches
it in `paths.trackerCache` (default `out/tracker-data-cache.json`; a ClickUp setup can use `out/clickup-data-cache.json`)
as `{ticket ID: "title" | null}`, `null` for a ticket the tracker does not know. `fetch` loads the titles of the tickets
named by the subjects of the commits it keeps (`fetch_titles`); `enrich` puts a ticket's title in the prompt as
`Ticket title: <title>` before the commit messages, for the description, the short title and the tags. Titles only add to
the prompts: nothing in `fetch` or `enrich` stops because a title is missing. There is no tracker step, no tracker
command and no `--refresh`. The engine names no tracker: URL, headers (token from an environment variable) and the JSON
path of the title are config.
Code: `src/tracker.py` (`Tracker`, `fetch_titles`, `load_titles`, `cache_path`, `expand`, `field`), `src/fetch.py`,
`src/enrich.py` (`prompt`, `work`). Unit tests: `tests/test_tracker.py` (`TrackerTest`, `FetchTitlesTest`),
`tests/test_title_prompt.py` (`PromptTest`, `WorkTest`), `tests/test_generic_config.py`.

ClickUp example (`config.local.json`):

```json
"api": {"url": "https://api.clickup.com/api/v2/task/{id}?custom_task_ids=true&team_id=<team>",
        "headers": {"Authorization": "${CLICKUP_API_TOKEN}"}, "name": "name", "workers": 4}
```

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| TRK-01 | `tracker.api` set, token variable set, empty tracker cache | `python changelog.py fetch` | `tracker: N ticket title(s) to load …`; progress lines (`--verbose`: one line per ticket with its title); `out/clickup-data-cache.json` holds `{ID: "title"}` and nothing else per ticket; final line `tracker: N loaded, M not found, K failed` |
| TRK-02 | Every ticket cached | `fetch` | `tracker: 0 ticket title(s) to load`; no request |
| TRK-04 | Token variable not set, a ticket not cached | `fetch` | Logs `tracker: tracker.api uses ${CLICKUP_API_TOKEN}, which is not set: …` and `tracker: going on without the titles not cached yet`; no more requests; fetch writes `paths.raw`, the last tracker line ends with `, stopped`, exit 0 |
| TRK-05 | Token variable not set, every needed ticket cached | `fetch`, `enrich` | Both run; the cached titles are used, no request |
| TRK-06 | Wrong token | `fetch` | Logs `tracker: tracker.api refused the request (HTTP 401 …): check the token in tracker.api.headers` and goes on without the titles; exit 0 |
| TRK-06b | Some tickets of prefix `ABC` already read; the tracker refuses (HTTP 401/403) a ticket `TYPO-1` whose prefix was never read (ClickUp: `"Team not authorized"` for an unknown custom ID prefix) | `fetch` | `TYPO-1: refused (HTTP 401 …); prefix never read, cached as not found` with `--verbose`; cached as `null`, not asked again; the loading goes on. A refusal for a prefix already read, or before any ticket was read, stops the loading as in TRK-06 |
| TRK-07 | Ticket ID unknown to the tracker (HTTP 404), or a reply with an empty title | `fetch` | `<ID>: not found` with `--verbose`; cached as `null`, not asked again; enrich uses the commit messages only |
| TRK-08 | Tracker rate limit hit (HTTP 429) | `fetch` | The request waits (`Retry-After`, or until `X-RateLimit-Reset`, at most 120 s) and goes on; not counted as a retry |
| TRK-09 | Tracker unreachable | `fetch` | Each ticket retried `llm.retries` times, then `<ID>: tracker request failed after N retries: …`; nothing cached for it; the other tickets go on; fetch ends with `(their changes are enriched without a ticket title; run fetch again to retry)` and exits 0. `enrich` sends the ticket without a `Ticket title:` line |
| TRK-10 | ID with an exempt prefix (`ORA-`) or a ticketless change (`commit:<sha>`) | `fetch`, `enrich` | Never fetched; the enrich prompt has no `Ticket title:` line |
| TRK-11 | No `tracker.api` in the config | `fetch` | `tracker: no tracker.api in the config, no ticket titles`; enrich runs on commit messages only |
| TRK-12 | Cache written by an older version: `{name, desc, at}` and `{notFound: true}` entries | `fetch`, `enrich` | `{name, desc, at}` reads as its `name`, `{notFound}` as `null`; no request for them; the next save of the cache rewrites every entry as `"title"` / `null`; `desc` is not used |
| TRK-13 | Ticket whose commits have no message (empty subject and body) but a tracker title | `enrich` | Skipped (`no commit messages, skipped` with `--verbose`, counted in `N skipped`); no LLM call |
| TRK-14 | AI text written before the title was cached | Remove its entry from the `ai` section of `out/changes.json`, then `enrich` (or `all`) | Description, title and tags are written again with `Ticket title: <title>` in the prompt; `inputs.ticketTitle` is `true` |
| TRK-15 | `paths.trackerCache` not set | `fetch` | The cache is `out/tracker-data-cache.json` |
| TRK-16 | Ticket the tracker refuses (HTTP 401 for a read prefix, e.g. no access to the Space) | `fetch`, then `enrich` | Fetch goes on without the title (TRK-06); the ticket is enriched from its commit messages (`inputs.ticketTitle` `false`) and rendered with its AI text; not counted as failed |
