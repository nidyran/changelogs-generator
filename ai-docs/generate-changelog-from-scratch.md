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
| `versions.develop` | unreleased develop version: label, line, base tag (`from`), ref |
| `versions.closedLines` | lines no longer supported, with the message shown |
| `dedup.ticketRegex` | ticket IDs of the repository (default: any `ABC-123`) |
| `dedup.noiseRegex`, `dedup.commitTypes` | commits to drop, conventional-commit type map |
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
2. **Noise filter**: commits whose subject matches `dedup.noiseRegex` (release plugin, merges, version bumps, WIP) are dropped.
3. **Tickets**: IDs matching `dedup.ticketRegex` in the commit **subject** (the body is not read).
4. **Type**: from the conventional-commit prefix (`feat`, `fix`, ...; `!` or `BREAKING` -> breaking), else from the first verb.
5. **Authors**: every commit's author (`%aN`/`%aE`, so the repository's `.mailmap` applies) is added to its change's `authors` as a key (lower-case email, else the name), one per email, first-seen order. `people[key]` in `git.json` keeps the email and every name written with it, with commit counts.
6. **Deduplication into changes** (released ranges are processed first, oldest first), a commit joins an existing change when it shares:
   - a ticket ID, or
   - a `git patch-id` (same code change, e.g. a cherry-pick), or
   - for ticketless commits of at least `subjectMinWords` words: the same normalized subject within `subjectMaxDays`
   
   A change lives at its first version; the other versions it shipped in go to `also`.
   A commit with several tickets is one change carrying them all. Ticketless commits stay one change each.

## 4. Build: -> `meta`, `releases`, `entries`, `review` sections

```bash
python changelog.py --config <cfg> build
```

- groups changes per release and lists each release's tickets
- ticket titles come from the commit subjects (no reworded-titles file; the tracker is never called)
- adds the tracker link to each ticket (`tracker.taskUrl`)
- reads each release's lineage from git into `releases[].fk`: the fork point with the head before it (`git merge-base`), the last release before the fork (`base`, `after` commits), new commits (`ahead`), commits of the previous head left out (`behind`) and the releases of its line left out (`missing`); release and version commits (`dedup.noiseRegex`) are not counted. The page shows it under each release header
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
python changelog.py --config <cfg> enrich                  # every ticket without a description
```

- **per ticket**, not per change: ticketless changes get no description and no short title
- **title**: a second LLM call (`llm.titleSystemPrompt`) writes a title following `<Keyword> <Module>: <what changed>`, the keyword being one of `llm.titleKeywords` (Add, Fix, Improve, Speed up, Secure, Upgrade, Configure, Migrate, Refactor, Remove, Revert, Document, Test, Build; the list replaces `{keywords}` in the prompt). Its inputs are the commit-based title, the type, the commit messages, the MR titles and the description. A title over `llm.titleMaxChars` (110) or not following the pattern is asked for once more; the better answer is kept: on the pattern first, then within the limit, then (both over it) the shorter one; otherwise the rewrite. `render` lists the stored titles still over the limit or off the pattern, with the `enrich --force-titles <IDs>` command that redoes only those. The answer is cleaned (first line only, no quotes, markdown, `Title:` prefix, ticket IDs or trailing period) and stored as `title`, `titleModel`, `titleAt` beside `desc`
- **retries**: every LLM call is retried up to `llm.retries` (3) times on any failure (HTTP error, network error or timeout, malformed response, invalid reply), waiting `Retry-After` or 5 s, 10 s, 15 s; after that the ticket is logged as failed and nothing is stored for it
- a ticket is to do when it lacks a description or a title: tickets already described only get the title call
- each written title is logged as `'old title'` -> `'new title' (N chars)`
- inputs, cached in the `inputs` section: the merge requests mentioning the ID (`glab mr list --search`) and the full commit messages
- 5 parallel LLM calls (`--workers N` / `llm.workers`); each description is saved as soon as it is written
- tickets with no MR and no commit message are skipped
- `--force` redoes descriptions and titles, `--force-titles` redoes the titles only, `--no-titles` writes descriptions only, `--refresh-inputs` ignores the cache
- sends MR text and commit messages to the LLM endpoint

## 6. Render: -> `out/changelog.json`, `out/changelog.html`

```bash
python changelog.py --config <cfg> render
```

Reads `out/changelog.json` and `out/ai-data-cache.json` without changing them and builds the page data from the build sections and the cached AI results of the tickets they contain (`git` and `inputs` stay out of the page). With `llm.replaceTitles` set to `false` the page keeps the original ticket titles and the hover card shows the AI short title under an `AI title` badge. With `true` (the value in config.json) it replaces each ticket's `ti` with its AI short title and keeps the replaced one in `ti0`; the hover card shows it as `AI title was: …`. It then generates the page from `template/changelog.html`.

## 7. Open the page

`out/changelog.html`

Hovering a change shows its card: ticket links, commits, the authors of the ticket's commits (or of the commit, for a ticketless change; at most 6 names, then `+N`) and the AI description.

## Shortcuts and updates

- `python changelog.py --config <cfg> all` = extract + build + enrich + render; args after `all` go to enrich; `all --no-enrich` skips the LLM
- later updates: `all` again (enrich only asks the LLM about new tickets)

## Progress output

Every step prints flushed progress lines prefixed with the time elapsed in that step (`[mm:ss]`, from `common.log`), and `changelog.py` prints `== [n/N] <step>` and `== <step> done in Xs`.
`extract` logs each range as `[i/N] <version>: <from>..<to>, <total> commits`. During its slowest part (`git log -p | git patch-id`, streamed) it prints `patch-ids: <done>/<total> commits` every 5 s (`PROGRESS_SECONDS`). It then logs the commits that are new, already seen or noise, and how long the range took.
The first range (`4.0.0-ALPHA1..4.0.0`, about 2000 commits and 765k inserted lines) takes by far the longest. Commits with an empty diff get no patch-id, so `<done>` can end below `<total>`.
