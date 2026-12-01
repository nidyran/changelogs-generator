# changelogs-generator

Builds a one-page HTML changelog of a product from its git history (release tags, support branches, develop),
GitLab merge requests and an LLM: release timelines per version line, each change once at the earliest release that
shipped it, AI descriptions, short titles and component tags. The issue tracker (Jira, ClickUp, …) is never called: the
page only links each ticket to its URL.
Plain Python 3 (standard library only), plus `git` and `glab` on the PATH.

Every product setting comes from one JSON config file: the page title, the repository, the version scheme, the tracker
link, the topics, the LLM prompts and the component tags. `config.json` is a generic example; put your own settings in
`config.local.json` (git-ignored), which `changelog.py` uses when it exists, or pass `--config FILE`.

## Pipeline

```
python changelog.py [--config FILE] extract   # git tags, support branches, develop -> "git" in out/changelog.json
python changelog.py [--config FILE] build     # git section -> meta, releases, entries, review in out/changelog.json
python changelog.py [--config FILE] tracker   # tracker ticket names and descriptions -> out/tracker-data-cache.json (tracker.api)
python changelog.py [--config FILE] enrich    # LLM descriptions, titles and tags -> out/ai-data-cache.json (inputs cached in "inputs")
python changelog.py [--config FILE] render    # out/changelog.json + out/ai-data-cache.json -> out/changelog.html
python changelog.py [--config FILE] all       # every step: extract + build + tracker + enrich + render (args go to enrich)
python changelog.py [--config FILE] all --no-enrich   # extract + build + render, no LLM
```

The steps' data lives in `out/changelog.json` (`paths.data`). Each step updates only its own top-level sections and keeps
the others. The AI results (description, short title and tags per change) are kept apart in `out/ai-data-cache.json`
(`paths.aiCache`), keyed by ticket ID: deleting or rebuilding `out/changelog.json` keeps them, and `enrich` asks the LLM only
about changes the cache does not cover yet. `render` reads both files without changing them: it takes the build sections
plus the cached AI results of the changes present in the changelog, and generates the HTML.

## New repository: from zero to the HTML page

Prerequisites: Python 3, `git`, `glab` logged in to the GitLab instance (`glab auth status`), and for `enrich` an
OpenAI-compatible LLM endpoint. Tracker access is not needed.

1. Clone the repository locally and fetch everything: `git fetch --tags origin` (support branches are read as `origin/...`).
2. Copy `config.json` to `config.local.json` (or any file passed with `--config`; paths are relative to the config file's folder) and set:
   - `title`: the page heading (the version range is added from the data)
   - `repo`, `gitlabUrl`, `glab`: local clone, GitLab project URL (MR links), glab executable
   - `tracker`: `name` (shown on the links), `taskUrl` (`{id}` is replaced by the ticket ID), `exemptPrefixes` (IDs with no link)
   - `topics`: topic name -> regex (case-insensitive, first match wins) grouping the changes of each release; the rest is "Other"
   - `versions.tagGlob` / `tagRegex` / `firstFrom`: release tags and where the first version starts
   - `versions.supportBranches`, `versions.develop`, `versions.closedLines`: maintained lines and the unreleased develop version
   - `dedup.ticketPatterns`, the list of regexes matching the repository's ticket IDs (required, no default: each project names its own trackers), and `dedup.excludePatterns`: the only commits left out (commit types follow conventional commits)
   - `llm.*`: endpoint, model, API-key env variable, `workers`, the prompts (name your product in them) and `changeTags`
3. `python changelog.py --config <cfg> extract`: tags, support branches and develop -> the `git` section of `paths.data`.
4. `python changelog.py --config <cfg> build`: -> the `meta`, `releases`, `entries`, `review` sections. `paths.trackerNotes` (release-note
   tickets exported from the tracker: `{tickets: [{id, title, type, versions, url}], sources: [{name, url}]}`) is optional;
   without it titles come from the commits and the tracker review tables are empty.
   It also reads each release's lineage from git (`releases[].fk`): each release header says where it started (details in its
   tooltip: last release in its history, new commits, releases of the previous head's line it does not include), and the
   release timelines draw a connector from the fork point on the parent line to the first release of each new line.
5. `python changelog.py --config <cfg> enrich` (optional): tracker ticket name and description, MR descriptions and commit messages -> LLM, `llm.workers` (10) in parallel -> `out/ai-data-cache.json` (`paths.aiCache`).
   Try `--dry-run <ID>` and `--limit N` first. This sends MR text and commit messages to the LLM endpoint.
6. `python changelog.py --config <cfg> render`: -> `paths.html` (from `paths.template`). The heading's version range
   (e.g. `1.0.0 → 1.2.0`) is taken from the releases, so the template needs no edit for a new version.
7. Open `out/changelog.html`.

`all` runs every step (extract, build, tracker, enrich, render) in one command and stops at the first failure; arguments after it go
to `enrich` (e.g. `all --workers 30`). `all --no-enrich` skips the tracker and LLM steps. Later updates: `all` again (enrich only asks the
LLM about new tickets).

## Config (`config.json`)

| Key | What |
|---|---|
| `repo`, `gitlabUrl`, `glab` | platform repo path, GitLab project URL, glab executable |
| `title` | page heading and browser title; the version range (e.g. `1.0.0 → 1.2.0`) is added from the releases |
| `tracker.name`, `tracker.taskUrl`, `tracker.exemptPrefixes` | the issue-tracker link on each ticket (`{id}` in the URL); prefixes listed get no link |
| `topics` | `{name: regex}`: groups the changes of a release by topic (case-insensitive, first match wins, else "Other") |
| `versions.tagGlob`, `versions.tagRegex`, `versions.firstFrom` | which tags are releases, and where the first release starts |
| `versions.supportBranches` | `[{line, branch}]`: each support line and its branch (unreleased work after the last tag) |
| `versions.environments` | optional `[{version, line, from, ref}]`: a branch of a test environment (e.g. `release/qa`) that is no support line. It gets a column of its own, labelled `version`, listing what `ref` has beyond `from` and is not already listed on a release, support branch or develop; it takes no part in backport detection |
| `versions.develop` | the develop line: version label, line, base tag, ref |
| `versions.closedLines` | lines no longer supported, with the message shown on the page |
| `dedup.*` | `excludePatterns` (a commit whose subject matches one is left out; every other non-merge commit is listed, with or without a ticket), `ticketPatterns` (required list of ticket regexes), commit type map, subject-match limits |
| `authors.aliases` | display name for a git author name or email, e.g. `"=": "Bilel Gharbi"`; build warns about names that are not a full name (`authors.validNameRegex`) |
| `paths.*` | every input and output file, relative to the config file's folder (`paths.trackerNotes`, tracker release notes, is optional; `paths.aiCache`, the AI results, defaults to `out/ai-data-cache.json`; `paths.trackerCache`, the tracker ticket data, defaults to `out/tracker-data-cache.json`) |
| `tracker.api` | optional: read each ticket's name and description from the tracker's REST API for the LLM: `url` (`{id}`), `headers` (`${VAR}` from the environment, e.g. the token), `name` and `desc` (dotted JSON paths), `workers` (4) |
| `llm.*` | endpoint, model, key env variable, prompts, limits, title keywords, component tags (`changeTags`, `maxTags`, `tagsSystemPrompt`) |

## AI descriptions and short titles (`enrich`)

Besides the description, `enrich` asks the LLM for a title per ticket that follows one pattern, `<Keyword> <Module>: <what changed>`
(e.g. `Fix Search: results are sorted by date again and the filter keeps its value after a reload`). The keywords and their meaning
are in `llm.titleKeywords` (Add, Fix, Improve, Speed up, Secure, Upgrade, Configure, Migrate, Refactor, Remove, Revert, Document,
Test, Build); the prompt is `llm.titleSystemPrompt` (`{keywords}` is replaced by the list). A title that does not follow the
pattern or is over `llm.titleMaxChars` (110) is asked for once more, and the better answer is kept (on pattern, then within
the limit, then shorter). `render` lists the titles still over the limit or off the pattern, with the command that redoes
only those (`enrich --force-titles <IDs>`). With `llm.replaceTitles` set to `true` the page shows the
AI title and the hover card the original. The page's `AI labels` button shows or hides all AI text (titles, descriptions, tags).

`enrich` also tags each change with the components it touches: 1 to `llm.maxTags` (3) names from `llm.changeTags`
(`{name: hint for the LLM}`; the example lists backend, api, frontend, database, infrastructure), guessed from the short title, the commit messages and the merge request titles (prompt: `llm.tagsSystemPrompt`).
A reply naming none of them is asked for once more. The page shows the tags next to each change and the search matches them; `render` drops
tags no longer in the config and logs how many changes are tagged. `--force-tags` redoes them, `--no-tags` skips them.

Ticketless changes, whatever their type or release, get the same description, title and tags as tickets, after them, under
`commit:<sha>` (their first commit) in the AI cache. They are written from that commit's message alone, with no merge request
or tracker lookup. They can far outnumber the tickets and each takes about 3 LLM calls, so the first run can be long: it keeps
its progress when stopped, and `enrich --limit N` runs it in batches. `enrich commit:<sha>` does only that change.

A change with no merge request and no tracker data (every ticketless change, and some tickets) is known only by its commit
messages, so the LLM tends to make up the rest. Its description uses `llm.commitOnlySystemPrompt` instead of `llm.systemPrompt`,
and `llm.commitOnlyRule` is added to the title and tags prompts. Both have defaults; the `--verbose` log marks these changes with
`(commit-only prompts)`. Text already in the cache is kept: redo it with `enrich --force <IDs>`.

`--force` first wipes the AI text it is about to redo: the whole AI cache (also changes no longer listed), or only the given IDs or
`--limit` changes. `--no-titles` / `--no-tags` keep the titles / tags; `--dry-run` or an unset variable in `llm.baseUrl` wipes nothing.
There is no backup. If the run is stopped, go on **without** `--force`: with it, everything is wiped again.

Every LLM call sends `llm.temperature` (default 0.2, from 0 to 2) and `llm.maxTokens` (default 2048, output tokens of one reply) when those keys are missing; `enrich --temperature T --max-tokens N` overrides them for one run.

### Run log

Every run starts with a `parameters:` block: the command and steps, verbosity, repository, versions, develop and environment ranges, dedup settings, tracker, LLM settings (model, endpoint, temperature, max tokens, workers, retries, and whether the key variable is set, never its value) and paths. `enrich` also logs the effective flags it ran with (`force`, `limit`, `ids` ...).
`enrich` only shows its progress: one `done/total` line per finished change, between its opening lines and its summary (which gives the first error when changes failed). Retries and the details of each change are listed only with `--verbose`. The other loops report progress as `n/total (percent), ~seconds left`. The log shows counts only: excluded commits per pattern, author aliases, one tracker line per ticket and the AI title and tags of each ticket are listed only with `--verbose` (`python changelog.py --verbose all`) or `CHANGELOG_VERBOSE=1`.
Every LLM call is retried until it succeeds, with no limit, on any failure: rate limit or other HTTP error, network error or
timeout, a malformed response, or an invalid reply (empty, or a JSON object such as a safety classifier's `{"User Safety": "safe"}`).
It waits 5 s, 10 s, 15 s... up to 60 s, or what `Retry-After` asks for (seconds or a date, at most 1 hour). `enrich` therefore does
not end, and `all` does not build the page, while a call keeps failing. Ctrl+C stops it; finished changes stay in the AI cache.
`llm.retries` (3) only limits the tracker requests.

For each ticket, `src/enrich.py` gathers, and caches in the `inputs` section of `out/changelog.json`:

- the GitLab merge requests mentioning the ID (`glab mr list --all --search <ID>`, run in `repo`)
- the full commit messages (subject and body) of the ticket's commits (truncated to `llm.maxTextChars`)

and, when `tracker.api` is set, the ticket's name and description from the issue tracker, cached in
`out/tracker-data-cache.json` (`paths.trackerCache`; `python changelog.py tracker` loads every ticket up front, `enrich`
loads the ones it needs). The token comes from the environment variable named in `tracker.api.headers`. Tickets already
in the AI cache keep their text: `enrich --force` writes it again with the tracker data.

It calls `POST <llm.baseUrl>/chat/completions` (OpenAI-compatible) and stores `{desc, model, at, inputs}` under the ticket ID
in `out/ai-data-cache.json` (`paths.aiCache`), saving after each ticket. The hover card on each change shows it with an `AI` badge. The card also lists the change's authors, taken from the git history by `extract` (`%aN`, `.mailmap` applied).

Example: `${LLM_BASE_URL:-localhost:8080/v1}`, model `auto` (`${VAR}` / `${VAR:-default}` are read from the environment;
`http://` is added when no scheme is given). An API key is sent only if the env variable named by `llm.apiKeyEnv` is set.

```
python changelog.py enrich --dry-run ABC-123   # gather inputs, print the prompt, no LLM call
python changelog.py enrich --limit 20            # next 20 tickets without a description
python changelog.py enrich ABC-123 --force     # redo one (description and short title)
python changelog.py enrich --force-titles         # redo every short title, keep the descriptions
python changelog.py enrich --no-titles            # no short titles
python changelog.py enrich --force-tags           # redo every component tag, keep descriptions and titles
python changelog.py enrich --no-tags              # no component tags
python changelog.py enrich --workers 5           # parallel LLM calls (default llm.workers = 5)
python changelog.py render
```

Note: `enrich` sends merge request text and commit messages to the configured LLM endpoint.
