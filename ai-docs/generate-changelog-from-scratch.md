# Generating the changelog page from scratch

How `changelogs-generator` turns a git repository into `out/changelog.html`, as the code works today.

## Prerequisites

- Python 3 (standard library only), `git`, and `glab` logged in to the GitLab instance (`glab auth status`)
- For AI descriptions: an OpenAI-compatible endpoint (`llm.baseUrl`)
- No issue-tracker access: the page only links each ticket to its tracker URL

## 1. Prepare the repository

```bash
git clone <repo-url> <local-path>
git -C <local-path> fetch --tags origin   # support branches are read as origin/...
```

## 2. Write the config

Copy the example `config.json` to `config.local.json` (git-ignored, used by `changelog.py` when present; or pass `--config FILE`;
paths in it are relative to the config file's folder) and set:

| Key | Set to |
|---|---|
| `title` | page heading (the version range is added from the data) |
| `repo`, `gitlabUrl`, `glab` | local clone, GitLab project URL (MR links), glab executable |
| `tracker.name`, `tracker.taskUrl`, `tracker.exemptPrefixes` | the tracker link (`{id}` in the URL); listed prefixes get no link |
| `topics` | `{name: regex}` grouping each release's changes (case-insensitive, first match wins, else Other) |
| `versions.tagGlob`, `versions.tagRegex`, `versions.firstFrom` | which tags are releases, and where the first release range starts |
| `versions.supportBranches` | `[{line, branch}]` for each maintained line |
| `versions.environments` | optional `[{version, line, from, ref}]`: a test-environment branch (e.g. `release/qa`), shown as an unreleased column of its own, never a backport source or target |
| `versions.develop` | unreleased develop version: label, line, base tag (`from`), ref |
| `versions.closedLines` | lines no longer supported, with the message shown |
| `dedup.ticketPatterns` | required list of regexes matching the ticket IDs of the repository, at most one capture group each (the ID; none = the whole match). No default: `extract` stops when it is missing or empty, so look-alikes such as `SHA-256` or `SL-16` are never tickets |
| `dedup.excludePatterns` | list of regexes searched in the commit subject (case ignored): a commit matching one is left out; an empty list keeps everything |
| `dedup.subjectMinWords`, `dedup.subjectMaxDays` | limits for grouping commits by message (section 3) |
| `dedup.commitTypes` | conventional-commit type map |
| `authors.aliases`, `authors.validNameRegex` | display name for an author name or email (e.g. `"=": "Bilel Gharbi"`); what counts as a full name |
| `llm.*` | endpoint, model, API-key env variable, `workers` (10), system prompt (names the product) |

## 3. Extract: git ranges -> `git` section of `out/changelog.json`

All steps share one data file, `out/changelog.json` (`paths.data`). Each step replaces only its own top-level
sections and keeps the others: extract `git`; build `meta`, `releases`, `entries`, `review`, `sources`; enrich `inputs`.
The AI results (description, short title, tags) go to a separate cache file, `out/ai-data-cache.json` (`paths.aiCache`), so
rebuilding or deleting `out/changelog.json` never loses them.

```bash
python changelog.py --config <cfg> extract
```

1. **Ranges, not the whole history**
   - each release tag: from the previous tag (all tags sorted by version; the first starts at `firstFrom`)
   - each support branch: from the last tag of its line to the branch (unreleased)
   - develop: from `versions.develop.from` to `versions.develop.ref` (unreleased)
   - merge commits are excluded (`--no-merges`)
2. **Exclusions**: commits whose subject matches one of `dedup.excludePatterns` (release commits, version bumps and starts, `Merge branch` subjects, rebases and conflict fixes, `ci:` commits, test, sonar and docs commits, review replies, cleanup of unused code, messages without details such as `fix` or `enhancement`, patch and test releases) are left out, and each pattern's subjects are logged. The last nine patterns keep any subject that names a PTFM or SHWRT ticket; the docs and test patterns also keep mixed messages (for example `docs: ... feat: ...`). Nothing else is filtered: not by ticket, type or title length.
3. **Tickets**: IDs matching one of `dedup.ticketPatterns` in the commit **subject** (the body is not read).
4. **Type**: from the conventional-commit prefix (`feat`, `fix`, ...; `!` or `BREAKING` -> breaking), else from the first verb.
5. **Authors**: every commit's author (`%aN`/`%aE`, so the repository's `.mailmap` applies) is added to its change's `authors` as a key (lower-case email, else the name), one per email, first-seen order. `people[key]` in `git.json` keeps the email and every name written with it, with commit counts.
6. **Deduplication into changes** (released ranges are processed first, oldest first), a commit joins an existing change when it shares:
   - a ticket ID, or
   - the same normalized message and author time (a cherry-pick keeps its author date), or
   - from `subjectMinWords` words on: the same normalized message, within `subjectMaxDays` of the change's first commit

   A message never joins two changes that both have tickets. No patch or diff is read.
   
   A change lives at its first version; the other versions it shipped in go to `also`.
   A commit with several tickets is one change carrying them all. A ticketless commit that matches nothing is its own change.
7. **Backports**: a version is marked when a newer line has a different commit with the same ticket or message, and neither
   line's history (`git rev-list`) contains the other's commit. Commits inherited from a common branch and fixes merged into
   the newer line are not marked. Stored in `backports`, then `entries[].bp` (`{version: [newer versions]}`); the page shows a
   `backport` badge. A port is inferred, not proven: two separate fixes for one ticket, or sharing a common message, can be
   marked, and a port with another message and no shared ticket is not.

## 4. Build: -> `meta`, `releases`, `entries`, `review` sections

```bash
python changelog.py --config <cfg> build
```

- groups changes per release and lists each release's tickets
- ticket titles come from the commit subjects (no reworded-titles file; the tracker is never called)
- adds the tracker link to each ticket (`tracker.taskUrl`)
- reads each release's lineage from git into `releases[].fk`: the fork point with the head before it (`git merge-base`), the last release before the fork (`base`, `after` commits), new commits (`ahead`), commits of the previous head left out (`behind`) and the releases of its line left out (`missing`); commits matching `dedup.excludePatterns` are not counted. The page shows it under each release header
- resolves each author key to a display name in `entries[].au`:
  1. an alias in `authors.aliases`, looked up by email, then by each name used with that email (case ignored)
  2. else the most used name of that email that matches `authors.validNameRegex` (at least two words of letters), so `nidhal.ben-yarou` becomes `Nidhal Ben Yarou` when both share an email
  3. else the name as written, reported as invalid
  
  Names that differ only in case are merged into the most used spelling. Build logs every rename (`'raw' -> 'shown' (alias | same email | same name, other case)`). It also prints a `WARNING` listing each invalid name with its email and commit count, which is what to map in `authors.aliases`. Those names (without emails) also go to `review.invalidAuthors`, which the page's Review section shows.
- an older `git.json` (author names, no `people`) still works: each name counts as its own person
- names the unreleased snapshot version from the branch's `pom.xml`
- `paths.trackerNotes` (release-note tickets exported from the tracker) is optional: without it, titles and types come from the commits
- copies `title`, the tracker name, `versions.firstFrom` and `topics` into `meta` for the page

## 5. Enrich (optional): AI descriptions, short titles and tags -> `out/ai-data-cache.json`

With `tracker.api` set, each ticket's name and description are read from the issue tracker (token in the environment
variable named in `tracker.api.headers`), cached in `paths.trackerCache`, and sent to the LLM with the commit messages
and merge requests. `python changelog.py --config <cfg> tracker` loads them all first (scenarios: `test-scenarios/tracker-data.md`).

```bash
python changelog.py --config <cfg> enrich --dry-run <ID>   # check one prompt, no LLM call
python changelog.py --config <cfg> enrich --limit 20       # test batch
python changelog.py --config <cfg> enrich                  # every ticket and ticketless change with something missing
```

- **per ticket**, then **per ticketless change** of any type or release (key `commit:<sha>`, its first commit): same description, short title and tags, from that commit's message only, no MR or tracker lookup (scenarios: `test-scenarios/ticketless-changes.md`)
- **commit-only prompts**: a change, with or without a ticket, that has no MR and no tracker data uses `llm.commitOnlySystemPrompt` for its description, and `llm.commitOnlyRule` is added to its title and tags prompts, so the LLM does not make up causes, benefits or upgrade advice
- **title**: a second LLM call (`llm.titleSystemPrompt`) writes a title following `<Keyword> <Module>: <what changed>`, the keyword being one of `llm.titleKeywords` (Add, Fix, Improve, Speed up, Secure, Upgrade, Configure, Migrate, Refactor, Remove, Revert, Document, Test, Build; the list replaces `{keywords}` in the prompt). Its inputs are the commit-based title, the type, the commit messages, the MR titles and the description. A title over `llm.titleMaxChars` (110) or not following the pattern is asked for once more; the better answer is kept: on the pattern first, then within the limit, then (both over it) the shorter one; otherwise the rewrite. `render` lists the stored titles still over the limit or off the pattern, with the `enrich --force-titles <IDs>` command that redoes only those. The answer is cleaned (first line only, no quotes, markdown, `Title:` prefix, ticket IDs or trailing period) and stored as `title`, `titleModel`, `titleAt` beside `desc`
- **retries**: every LLM call is retried until it succeeds, with no limit, on any failure (rate limit or other HTTP error, network error or timeout, malformed response, invalid reply), waiting `Retry-After` (at most 1 hour) or 5 s, 10 s, 15 s... up to 60 s. The run does not end, and the page is not built, while a call keeps failing; Ctrl+C stops it. `llm.retries` (3) only limits the tracker requests
- a ticket is to do when it lacks a description or a title: tickets already described only get the title call
- the log shows one `done/total` line per finished change; retries, skipped changes and errors are listed only with `--verbose`, but the summary gives the first error
- with `--verbose`, each written title is logged as `'old title'` -> `'new title' (N chars)`
- inputs, cached in the `inputs` section: the merge requests mentioning the ID (`glab mr list --search`) and the full commit messages
- 5 parallel LLM calls (`--workers N` / `llm.workers`); each description is saved as soon as it is written
- tickets with no MR and no commit message are skipped
- `--force` wipes the previous AI text first (the whole cache, or only the given IDs / `--limit` changes), then redoes descriptions, titles and tags; after a stopped run, go on without it; `--force-titles` redoes the titles only, `--no-titles` writes descriptions only, `--refresh-inputs` ignores the cache
- sends MR text and commit messages to the LLM endpoint

## 6. Render: -> `out/changelog.json`, `out/changelog.html`

```bash
python changelog.py --config <cfg> render
```

Reads `out/changelog.json` and `out/ai-data-cache.json` without changing them and builds the page data from the build sections and the cached AI results of the tickets they contain (`git` and `inputs` stay out of the page). With `llm.replaceTitles` set to `false` the page keeps the original ticket titles and the hover card shows the AI short title under an `AI title` badge. With `true` (the value in config.json) it replaces the `ti` of each ticket and ticketless change with its AI short title and keeps the replaced one in `ti0`; the hover card shows it as `AI title was: …`. It then generates the page from `template/changelog.html`.

## 7. Open the page

`out/changelog.html`

Hovering a change shows its card: ticket links, commits, the authors of the ticket's commits (or of the commit, for a ticketless change; at most 6 names, then `+N`) and the AI description. `AI labels` shows or hides all AI text. Clicking a version number or tag goes to the top of that version.

## Shortcuts and updates

- `python changelog.py --config <cfg> all` = extract + build + enrich + render; args after `all` go to enrich; `all --no-enrich` skips the LLM
- later updates: `all` again (enrich only asks the LLM about new tickets)

## Progress output

Every step prints flushed progress lines prefixed with the time elapsed in that step (`[mm:ss]`, from `common.log`), and `changelog.py` prints `== [n/N] <step>` and `== <step> done in Xs`.
`extract` logs each range as `[i/N] <version>: <from>..<to>, <total> commits`. It then logs the commits that are new, already seen or excluded, and how long the range took. At the end it lists each exclusion pattern with its commit count and subjects, then the number of changes with a backport.
