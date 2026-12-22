# changelogs-generator

Builds a one-page HTML changelog of a product from its git history (release tags, support branches, develop),
the issue tracker's ticket titles and an LLM: release timelines per version line, each change once at the earliest release that
shipped it, AI descriptions, short titles and component tags. The tracker (Jira, ClickUp, …) is only asked for ticket titles
(optional, `tracker.api`); the page links each ticket to its URL.
Plain Python 3 (standard library only), plus `git` on the PATH.

Every product setting comes from one JSON config file: the page title, the repository, the version scheme, the tracker
link, the topics, the LLM prompts and the component tags. `config.json` is a generic example; put your own settings in
`config.local.json` (git-ignored), which `changelog.py` uses when it exists, or pass `--config FILE`.

## Pipeline

```
python changelog.py [--config FILE] fetch     # git tags, branches, commits + tracker ticket titles -> out/raw-data.json, out/tracker-data-cache.json
python changelog.py [--config FILE] process   # out/raw-data.json -> meta, releases, entries, review in out/changes.json (no git, no LLM)
python changelog.py [--config FILE] enrich    # LLM descriptions, titles and tags -> out/ai-data.jsonl
python changelog.py [--config FILE] render    # out/changes.json -> out/changelog.html
python changelog.py [--config FILE] all       # every step: fetch + process + enrich + render (args go to enrich)
python changelog.py [--config FILE] all --no-enrich   # fetch + process + render, no LLM
```

`fetch` is the only step that reads git (and the tracker); `out/raw-data.json` (`paths.raw`) is rewritten whole and holds the ranges,
every non-merge commit (subject and body), which commits each range holds and which are reachable from each line. `process` and
`enrich` work from it, so changing `dedup.*` needs only `process` again.
`process` writes `out/changes.json` (`paths.changes`) and updates only its own top-level sections, keeping the others (an `ai`
section left by an older version is dropped). The AI results (description, short title and tags per change) are in `paths.ai` (`out/ai-data.jsonl`):
one JSON line per change (`{"id": "<ticket ID or commit:<sha>>", ...}`), appended as each change finishes. `enrich` empties it when it
starts and sends every change again, so no AI result survives a re-run; repeated prompts are answered by the LLM cache proxy in front of
the model, not by the generator. `render` reads both files without changing them (a later line for the same change adds to it, a cut
last line is skipped) and generates the HTML.

## New repository: from zero to the HTML page

Prerequisites: Python 3, `git`, and for `enrich` an OpenAI-compatible LLM endpoint. Tracker access (`tracker.api`) is optional: it only adds ticket titles.

1. Clone the repository locally and fetch everything: `git fetch --tags origin` (support branches are read as `origin/...`).
2. Copy `config.json` to `config.local.json` (or any file passed with `--config`; paths are relative to the config file's folder) and set:
   - `title`: the page heading (the version range is added from the data)
   - `repo`, `gitlabUrl`: local clone, GitLab project URL
   - `tracker`: `name` (shown on the links), `taskUrl` (`{id}` is replaced by the ticket ID), `exemptPrefixes` (IDs with no link)
   - `topics`: topic name -> regex (case-insensitive, first match wins) grouping the changes of each release; the rest is "Other"
   - `versions.tagGlob` / `tagRegex`: release tags; the first release lists the whole history up to its tag (from the project's first commit)
   - `versions.supportBranches`, `versions.develop`, `versions.closedLines`: maintained lines and the unreleased develop version
   - `dedup.ticketPatterns`, the list of regexes matching the repository's ticket IDs (required, no default: each project names its own trackers), and `dedup.excludePatterns`: the only commits left out (commit types follow conventional commits)
   - `llm.*`: endpoint, model, API-key env variable, `workers`, the prompts (name your product in them) and `changeTags`
3. `python changelog.py --config <cfg> fetch`: tags, support branches, develop and every commit -> `paths.raw`; then the ticket titles of the tickets named by the commit subjects -> `paths.trackerCache` (only with `tracker.api`; a failed request is logged and the others go on; an unset or refused token stops the title loading, not `fetch`).
4. `python changelog.py --config <cfg> process`: -> the `meta`, `releases`, `entries`, `review` sections of `paths.changes`. `paths.trackerNotes` (release-note
   tickets exported from the tracker: `{tickets: [{id, title, type, versions, url}], sources: [{name, url}]}`) is optional;
   without it titles come from the commits and the tracker review tables are empty.
   Each release's lineage (`releases[].fk`) is read from git by `fetch`: each release header says where it started (details in its
   tooltip: last release in its history, new commits, releases of the previous head's line it does not include), and the
   release timelines draw a connector from the fork point on the parent line to the first release of each new line.
5. `python changelog.py --config <cfg> enrich` (optional): the tracker ticket title and the full commit messages -> LLM, `llm.workers` in parallel -> the `ai` section of `out/changes.json`.
   This sends commit messages to the LLM endpoint.
6. `python changelog.py --config <cfg> render`: -> `paths.html` (from `paths.template`). The heading's version range
   (e.g. `1.0.0 → 1.2.0`) is taken from the releases, so the template needs no edit for a new version.
7. Open `out/changelog.html`.

`all` runs every step (fetch, process, enrich, render) in one command and stops at the first failure; arguments after it go
to `enrich` (e.g. `all --workers 30`). `all --no-enrich` skips the LLM step. Later updates: `all` again (enrich only asks the
LLM about new tickets).

## Config (`config.json`)

| Key | What |
|---|---|
| `repo`, `gitlabUrl` | platform repo path, GitLab project URL |
| `title` | page heading and browser title; the version range (e.g. `1.0.0 → 1.2.0`) is added from the releases |
| `tracker.name`, `tracker.taskUrl`, `tracker.exemptPrefixes` | the issue-tracker link on each ticket (`{id}` in the URL); prefixes listed get no link |
| `topics` | `{name: regex}`: groups the changes of a release by topic (case-insensitive, first match wins, else "Other") |
| `versions.tagGlob`, `versions.tagRegex` | which tags are releases (the first release starts at the root commit). A component tag is skipped with a warning: a tag off every support branch and develop whose `pom.xml` is at another version's snapshot |
| `versions.supportBranches` | `[{line, branch}]`: each support line and its branch (unreleased work after the last tag) |
| `versions.environments` | optional `[{version, line, from, ref}]`: a branch of a test environment (e.g. `release/qa`) that is no support line. It gets a column of its own, labelled `version`, listing what `ref` has beyond `from` and is not already listed on a release, support branch or develop; it takes no part in backport detection |
| `versions.develop` | the develop line: version label, line, base tag, ref |
| `versions.closedLines` | lines no longer supported, with the message shown on the page |
| `dedup.*` | `excludePatterns` (a commit whose subject matches one is left out; every other non-merge commit is listed, with or without a ticket), `ticketPatterns` (required list of ticket regexes), commit type map, subject-match limits (`subjectMinWords`, `subjectMaxDays`, `similarity`: a commit joins a change whose first message is at least that similar, from 0 to 1, 1 = identical only; optional, default 0.7 like `llm.temperature`, so a flow need not declare it) |
| `authors.aliases` | display name for a git author name or email, e.g. `"=": "Bilel Gharbi"`; process warns about names that are not a full name (`authors.validNameRegex`) |
| `paths.*` | every input and output file, relative to the config file's folder (`paths.trackerNotes`, tracker release notes, is optional; defaults: `paths.raw` `out/raw-data.json`, `paths.changes` `out/changes.json`, `paths.trackerCache` `out/tracker-data-cache.json`) |
| `tracker.api` | optional: read each ticket's title from the tracker's REST API for the LLM: `url` (`{id}`), `headers` (`${VAR}` from the environment, e.g. the token), `name` (dotted JSON path of the title), `workers` (4) |
| `llm.*` | endpoint, model, key env variable, prompts, limits, title keywords, component tags (`changeTags`, `maxTags`, `tagsSystemPrompt`, `tags`: false = no tags) |

## AI descriptions and short titles (`enrich`)

Besides the description, `enrich` asks the LLM for a title per ticket that follows one pattern, `<Keyword> <Module>: <what changed>`
(e.g. `Fix Search: results are sorted by date again and the filter keeps its value after a reload`). The keywords and their meaning
are in `llm.titleKeywords` (Add, Fix, Improve, Speed up, Secure, Upgrade, Configure, Migrate, Refactor, Remove, Revert, Document,
Test, Build); the prompt is `llm.titleSystemPrompt` (`{keywords}` is replaced by the list). A title that does not follow the
pattern or is over `llm.titleMaxChars` (110) is asked for once more, and the better answer is kept (on pattern, then within
the limit, then shorter). `render` lists the titles still over the limit or off the pattern, with the command that redoes
them (run `enrich` again: it asks about every change). With `llm.replaceTitles` set to `true` the page shows the
AI title and the hover card the original. The page's `AI labels` button shows or hides all AI text (titles, descriptions, tags).

`enrich` also tags each change with the components it touches: 1 to `llm.maxTags` (3) names from `llm.changeTags`
(`{name: hint for the LLM}`; the example lists backend, api, frontend, database, infrastructure), guessed from the commit messages and the ticket title (prompt: `llm.tagsSystemPrompt`).
A reply naming none of them is asked for once more. The page shows the tags next to each change and the search matches them; `render` drops
tags no longer in the config and logs how many changes are tagged. `llm.tags: false` turns them off.

Ticketless changes, whatever their type or release, get the same description, title and tags as tickets, after them, under
`commit:<sha>` (their first commit) in `paths.ai`. They are written from all the commit messages of the change, with no tracker lookup.
They can far outnumber the tickets and each takes about 3 LLM calls; a run sends them all, so its length depends on the LLM cache
proxy answering the repeated prompts. A change with no tracker title gets `llm.commitOnlySystemPrompt` (else `llm.systemPrompt`) for
its description, and `llm.commitOnlyRule` appended to the title and tags prompts, so the model does not guess beyond the commits.

Every call of a change (description, title, tags) gets the same prompt: an optional `Ticket title: <tracker title>` line, then `Commit messages:` and every distinct full commit message (subject and body, from `paths.raw`) with the ticket IDs removed, joined by `---` and truncated at `llm.maxTextChars`. A ticket's prompt uses the commits of every change naming it. Changes with no commit message are skipped. Only the IDs matched by `dedup.ticketPatterns` are removed, so `SHA-256` or `UTF-8` stay in the text.

Every LLM call sends `llm.temperature` (default 0.4, from 0 to 2) and `llm.maxTokens` (default 2048, output tokens of one reply) when those keys are missing; `enrich --temperature T --max-tokens N` overrides them for one run. `llm.reasoningEffort` (`none`, `minimal`, `low`, `medium` or `high`; shipped as `none`) is sent as `reasoning_effort`; without it the field is not sent and the model's default applies.

### Run log

Every run starts with a `parameters:` block: the command and steps, verbosity, repository, versions, develop and environment ranges, dedup settings, tracker, LLM settings (model, endpoint, temperature, max tokens, workers, retries, and whether the key variable is set, never its value) and paths. `enrich` also logs the LLM settings it ran with (model, endpoint, temperature, max tokens, workers).
`enrich` only shows its progress: one `done/total` line per finished change, between its opening lines and its summary (which gives the first error when changes failed). Retries and the details of each change are listed only with `--verbose`. The other loops report progress as `n/total (percent), ~seconds left`. The log shows counts only: excluded commits per pattern, author aliases, one tracker line per ticket and the AI title and tags of each ticket are listed only with `--verbose` (`python changelog.py --verbose all`) or `CHANGELOG_VERBOSE=1`.
Every LLM call is retried until it succeeds, with no limit, on any failure: rate limit or other HTTP error, network error or
timeout, a malformed response, or an invalid reply (empty, or a JSON object such as a safety classifier's `{"User Safety": "safe"}`).
It waits 5 s, 10 s, 15 s... up to 60 s, or what `Retry-After` asks for (seconds or a date, at most 1 hour). `enrich` therefore does
not end, and `all` does not build the page, while a call keeps failing. Ctrl+C stops it; the lines of the finished changes stay in `paths.ai` until the next `enrich`.
`llm.retries` (3) only limits the tracker requests.

The ticket titles come from `paths.trackerCache` (`{ID: "title"}`, `null` for a ticket the tracker does not know or refused with an unread prefix; older `{name, desc}` entries are read as their name), filled by `fetch`. The token comes from the environment variable named in `tracker.api.headers`. Every `enrich`
uses the titles cached at that time.

It calls `POST <llm.baseUrl>/chat/completions` (OpenAI-compatible) and stores `{desc, model, at, inputs}` (`inputs`: commit count, whether a ticket title was used) under the ticket ID
as one line of `paths.ai`, appended as soon as the change is done. The hover card on each change shows it with an `AI` badge. The card also lists the change's authors, taken from the git history by `fetch` (`%aN`, `.mailmap` applied).

Example: `${LLM_BASE_URL:-localhost:8080/v1}`, model `auto` (`${VAR}` / `${VAR:-default}` are read from the environment;
`http://` is added when no scheme is given). An API key is sent only if the env variable named by `llm.apiKeyEnv` is set.

```
python changelog.py enrich --model M --base-url U   # another model or endpoint than llm.model / llm.baseUrl
python changelog.py enrich --temperature 0.5 --max-tokens 1024   # override llm.temperature / llm.maxTokens for one run
python changelog.py enrich --workers 5           # parallel LLM calls (default llm.workers = 5)
python changelog.py render
```

Note: `enrich` sends commit messages and ticket titles to the configured LLM endpoint.
