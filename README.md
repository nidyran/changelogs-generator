# changelogs-generator

Builds the Bankerise platform changelog page (4.0.0 → 4.5.0) from git, GitLab merge requests and an LLM. ClickUp is never called: the page only links each ticket to its ClickUp URL.
Plain Python 3 (standard library only), plus `git` and `glab` on the PATH.
Every setting comes from one JSON config file (`config.json` by default).

## Pipeline

```
python changelog.py [--config FILE] extract   # git tags, support branches, develop -> "git" in out/changelog.json
python changelog.py [--config FILE] build     # git section -> meta, releases, entries, review in out/changelog.json
python changelog.py [--config FILE] enrich    # LLM descriptions and titles -> "ai" (inputs cached in "inputs")
python changelog.py [--config FILE] render    # out/changelog.json -> out/changelog.html
python changelog.py [--config FILE] all       # extract + build + render
```

All data lives in one file, `out/changelog.json` (`paths.data`). Each step updates only its own top-level sections
and keeps the others, so `build` never drops the AI text. `render` reads the file without changing it: it takes the build
sections plus `ai`
(only for tickets present in the changelog), writes that copy to `out/changelog.json`, and generates the HTML from the copy.

## New repository: from zero to the HTML page

Prerequisites: Python 3, `git`, `glab` logged in to the GitLab instance (`glab auth status`), and for `enrich` an
OpenAI-compatible LLM endpoint. ClickUp access is not needed.

1. Clone the repository locally and fetch everything: `git fetch --tags origin` (support branches are read as `origin/...`).
2. Copy `config.json` (e.g. `configs/<repo>.json`; paths are relative to the config file's folder) and set:
   - `repo`, `gitlabUrl`, `glab`: local clone, GitLab project URL (MR links), glab executable
   - `clickupTeamId`, `clickupTaskUrl`, `clickupExemptPrefixes`: only for the ClickUp link on each ticket
   - `versions.tagGlob` / `tagRegex` / `firstFrom`: release tags and where the first version starts
   - `versions.supportBranches`, `versions.develop`, `versions.closedLines`: maintained lines and the unreleased develop version
   - `dedup.ticketRegex` matching the repository's ticket IDs (noise regex and commit types follow conventional commits)
   - `llm.*`: endpoint, model, API-key env variable, `workers`, and the system prompt (it names the product: adapt it)
3. `python changelog.py --config <cfg> extract`: tags, support branches and develop -> the `git` section of `paths.data`.
4. `python changelog.py --config <cfg> build`: -> the `meta`, `releases`, `entries`, `review` sections. `paths.clickup` (ClickUp release-page data) is optional;
   without it titles come from the commits and the ClickUp review tables are empty.
   It also reads each release's lineage from git (`releases[].fk`): each release header says where it started (details in its
   tooltip: last release in its history, new commits, releases of the previous head's line it does not include), and the
   release timelines draw a connector from the fork point on the parent line to the first release of each new line.
5. `python changelog.py --config <cfg> enrich` (optional): MR descriptions and commit messages -> LLM, `llm.workers` (10) in parallel -> the `ai` section.
   Try `--dry-run <ID>` and `--limit N` first. This sends MR text and commit messages to the LLM endpoint.
6. `python changelog.py --config <cfg> render`: -> `paths.html` (from `paths.template`). The heading's version range
   (e.g. `4.0.0 → 4.5.0`) is taken from the releases, so the template needs no edit for a new version.
7. Open `out/changelog.html`.

`all` runs extract, build and render, but not `enrich`. Later updates: `all`, then `enrich` (new tickets only), then `render`.

## Config (`config.json`)

| Key | What |
|---|---|
| `repo`, `gitlabUrl`, `glab` | platform repo path, GitLab project URL, glab executable |
| `clickupTeamId`, `clickupTaskUrl`, `clickupExemptPrefixes` | used only to build the ClickUp link on each ticket; prefixes listed get no link |
| `versions.tagGlob`, `versions.tagRegex`, `versions.firstFrom` | which tags are releases, and where 4.0.0 starts |
| `versions.supportBranches` | `[{line, branch}]`: each support line and its branch (unreleased work after the last tag) |
| `versions.develop` | the develop line: version label, line, base tag, ref |
| `versions.closedLines` | lines no longer supported, with the message shown on the page |
| `dedup.*` | release-noise regex, ticket regex, commit type map, subject-match limits |
| `authors.aliases` | display name for a git author name or email, e.g. `"=": "Bilel Gharbi"`; build warns about names that are not a full name (`authors.validNameRegex`) |
| `paths.*` | every input and output file, relative to the config file's folder (`paths.clickup`, release-page data, is optional) |
| `llm.*` | endpoint, model, key env variable, prompts, limits, title keywords, component tags (`changeTags`, `maxTags`, `tagsSystemPrompt`) |

## AI descriptions and short titles (`enrich`)

Besides the description, `enrich` asks the LLM for a title per ticket that follows one pattern, `<Keyword> <Module>: <what changed>`
(e.g. `Fix Lookups: saving a value in a simple lookup works and the Add new button stays visible`). The keywords and their meaning
are in `llm.titleKeywords` (Add, Fix, Improve, Speed up, Secure, Upgrade, Configure, Migrate, Refactor, Remove, Revert, Document,
Test, Build); the prompt is `llm.titleSystemPrompt` (`{keywords}` is replaced by the list). A title that does not follow the
pattern or is over `llm.titleMaxChars` (110) is asked for once more, and the better answer is kept (on pattern, then within
the limit, then shorter). `render` lists the titles still over the limit or off the pattern, with the command that redoes
only those (`enrich --force-titles <IDs>`). With `llm.replaceTitles` set to `true` the page shows the
AI title and the hover card the original.

`enrich` also tags each change with the platform components it touches: 1 to `llm.maxTags` (3) names from `llm.changeTags`
(backend, gateway, message center, flowable, bankerise studio, form.io, customer service agent, ebanking; each with a hint
for the LLM), guessed from the short title, the commit messages and the merge request titles (prompt: `llm.tagsSystemPrompt`).
A reply naming none of them is asked for once more. The ticketless changes listed for releases without tickets are tagged
too, under `ai["commit:<sha>"]`. The page shows the tags next to each change and the search matches them; `render` drops
tags no longer in the config and logs how many changes are tagged. `--force-tags` redoes them, `--no-tags` skips them.

Every LLM call is retried up to `llm.retries` (3) times on any failure: HTTP error, network error or timeout, a malformed
response, or an invalid reply (empty, or a JSON object such as a safety classifier's `{"User Safety": "safe"}`).

For each ticket, `src/enrich.py` gathers, and caches in the `inputs` section of `out/changelog.json`:

- the GitLab merge requests mentioning the ID (`glab mr list --all --search <ID>`, run in `repo`)
- the full commit messages (subject and body) of the ticket's commits (truncated to `llm.maxTextChars`)

It calls `POST <llm.baseUrl>/chat/completions` (OpenAI-compatible) and stores `{desc, model, at, inputs}` under the ticket ID
in the `ai` section of `out/changelog.json`, saving after each ticket. The hover card on each change shows it with an `AI` badge. The card also lists the change's authors, taken from the git history by `extract` (`%aN`, `.mailmap` applied).

Default: Bifrost at `${HTTP_HOSTNAME:-localhost}:3002/v1`, model `auto` (`${VAR}` / `${VAR:-default}` are read from the environment;
`http://` is added when no scheme is given). An API key is sent only if the env variable named by `llm.apiKeyEnv` is set.

```
python changelog.py enrich --dry-run PTFM-4059   # gather inputs, print the prompt, no LLM call
python changelog.py enrich --limit 20            # next 20 tickets without a description
python changelog.py enrich PTFM-4059 --force     # redo one (description and short title)
python changelog.py enrich --force-titles         # redo every short title, keep the descriptions
python changelog.py enrich --no-titles            # no short titles
python changelog.py enrich --force-tags           # redo every component tag, keep descriptions and titles
python changelog.py enrich --no-tags              # no component tags
python changelog.py enrich --workers 5           # parallel LLM calls (default llm.workers = 5)
python changelog.py render
```

Note: `enrich` sends merge request text and commit messages to the configured LLM endpoint.
