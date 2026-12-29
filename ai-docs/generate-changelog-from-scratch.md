# Generating the changelog page from scratch

How `changelogs-generator` turns a git repository into `out/changelog.html`, as the code works today.

## Prerequisites

- Python 3 (standard library only) and `git`
- For AI descriptions: an OpenAI-compatible endpoint (`llm.baseUrl`)
- Optional issue-tracker access (`tracker.api`): only the ticket titles are read; the page links each ticket to its tracker URL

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
| `repo`, `gitlabUrl` | local clone, GitLab project URL |
| `tracker.name`, `tracker.taskUrl`, `tracker.exemptPrefixes` | the tracker link (`{id}` in the URL); listed prefixes get no link |
| `topics` | `{name: regex}` grouping each release's changes (case-insensitive, first match wins, else Other) |
| `versions.tagGlob`, `versions.tagRegex` | which tags are releases (the first release range is the whole history up to the first tag). A component tag is skipped with a warning: a tag off every support branch and develop whose `pom.xml` is at another version's snapshot (`test-scenarios/release-tags.md`) |
| `versions.supportBranches` | `[{line, branch}]` for each maintained line |
| `versions.environments` | optional `[{version, line, from, ref}]`: a test-environment branch (e.g. `release/qa`), shown as an unreleased column of its own, never a backport source or target |
| `versions.develop` | unreleased develop version: label, line, base tag (`from`), ref |
| `versions.closedLines` | lines no longer supported, with the message shown |
| `dedup.ticketPatterns` | required list of regexes matching the ticket IDs of the repository, at most one capture group each (the ID; none = the whole match). No default: `fetch` and `process` stop when it is missing or empty, so look-alikes such as `SHA-256` or `SL-16` are never tickets |
| `dedup.excludePatterns` | list of regexes searched in the commit subject (case ignored): a commit matching one is left out; an empty list keeps everything |
| `dedup.subjectMinWords`, `dedup.subjectMaxDays`, `dedup.similarity` | limits for grouping commits by message (section 4); `similarity` 0.9 in the example, 1 = identical messages only |
| `dedup.commitTypes` | conventional-commit type map |
| `authors.aliases`, `authors.validNameRegex` | display name for an author name or email (e.g. `"=": "Bilel Gharbi"`); what counts as a full name |
| `tracker.api` | optional: `url` (`{id}`), `headers` (`${VAR}` from the environment), `name` (dotted path of the ticket title), `workers` (4) |
| `llm.*` | endpoint, model, API-key env variable, `workers`, system prompt (names the product) |

## 3. Fetch: git and the tracker -> `out/raw-data.json`

```bash
python changelog.py --config <cfg> fetch
```

The only step that reads git. It writes `paths.raw` (`out/raw-data.json`), rewritten whole:
`ranges` (each with `snap`, the snapshot label of an unreleased range, and `fk`, its lineage), `rangeCommits` (version -> shas, newest first),
`commits` (sha -> day, author time, author name and email with `.mailmap` applied, subject, body), `reach` (per line, the range shas
reachable from it), `tags` (the release tags in version order), `inTags` (sha -> hex bit mask of the tags whose history holds it,
from one `rev-list --topo-order --parents` walk; see `test-scenarios/release-tags.md`) and `inHeads` (the same for every range's head,
unreleased branches included, bit i = `ranges[i]`; see `test-scenarios/compare-versions.md`). Every non-merge commit is kept; `dedup.excludePatterns` are applied by `process`, so changing them needs no new fetch
(only the commit counts in `fk` leave out the commits they match when `fetch` runs).

- **Ranges, not the whole history**: each release tag from the previous tag (all tags sorted by version; the first starts at the root commit); each support branch from the last tag of its line to the branch (unreleased); develop from `versions.develop.from` to `versions.develop.ref` (unreleased); environment branches likewise; merge commits are excluded (`--no-merges`)
- **Lineage** (`fk`): the fork point with the head before it (`git merge-base`), the last release before the fork (`base`, `after` commits), new commits (`ahead`), commits of the previous head left out (`behind`) and the releases of its line left out (`missing`); commits matching `dedup.excludePatterns` are not counted. The page shows it under each release header
- **Ticket titles**: with `tracker.api` set, the titles of the tickets named by the subjects of the commits that are not excluded are read from the tracker (token in the environment variable named in `tracker.api.headers`) into `paths.trackerCache` (`{ID: "title"}`, `null` for a ticket not found; scenarios: `test-scenarios/tracker-data.md`). A ticket is fetched once; a failed request is logged and the others go on; an unset or refused token stops the title loading (logged), and `fetch` still succeeds

## 4. Process: `out/raw-data.json` -> `meta`, `releases`, `entries`, `review`, `sources` of `out/changes.json`

```bash
python changelog.py --config <cfg> process
```

No git, no network, no LLM. `process` writes `paths.changes` (`out/changes.json`) and replaces only its own top-level sections
(`meta`, `releases`, `entries`, `review`, `sources`), keeping the others. The AI results (description, short title, tags) live in the `ai`
section of the same file, written by `enrich`, so running `process` again never loses them (deleting the file does).

1. **Ranges**: taken from `paths.raw` (see section 3)
2. **Exclusions**: commits of `paths.raw` whose subject matches one of `dedup.excludePatterns` (release commits, version bumps and starts, `Merge branch` subjects, rebases and conflict fixes, `ci:` commits, test, sonar and docs commits, review replies, cleanup of unused code, messages without details such as `fix` or `enhancement`, patch and test releases) are left out, and each pattern's subjects are logged. The last nine patterns keep any subject that names a PTFM or SHWRT ticket; the docs and test patterns also keep mixed messages (for example `docs: ... feat: ...`). Nothing else is filtered: not by ticket, type or title length.
3. **Tickets**: IDs matching one of `dedup.ticketPatterns` in the commit **subject** (the body is not read).
4. **Type**: from the conventional-commit prefix (`feat`, `fix`, ...; `!` or `BREAKING` -> breaking), else from the first verb.
5. **Authors**: every commit's author (`%aN`/`%aE`, so the repository's `.mailmap` applies) is added to its change's `authors` as a key (lower-case email, else the name), one per email, first-seen order. The `people` map keeps the email and every name written with it, with commit counts.
6. **Deduplication into changes** (released ranges are processed first, oldest first), a commit joins an existing change when it shares:
   - a ticket ID, or
   - the same normalized message and author time (a cherry-pick keeps its author date), or
   - from `subjectMinWords` words on: the same or a similar normalized message (`difflib` ratio at least `dedup.similarity`, the best ratio wins; 1 = identical only), within `subjectMaxDays` of the change's first commit

   A message never joins two changes that both have tickets. No patch or diff is read.
   
   A change lives at its first version; the other versions it shipped in go to `also`.
   A commit with several tickets is one change carrying them all. A ticketless commit that matches nothing is its own change.
7. **Backports**: a version is marked when a newer line has a different, related commit, and neither
   line's history (`reach` in `paths.raw`) contains the other's commit. Two commits of a change are related by ticket when both name tickets (one in common), otherwise by a similar message. Commits inherited from a common branch and fixes merged into
   the newer line are not marked. Stored in `backports`, then `entries[].bp` (`{version: [newer versions]}`); the page shows a
   `backport` badge. Each change also lists the release tags whose history holds one of its commits: `entries[].tg`
   (`[]` = only on branches so far), shown in the hover card as runs (`4.3.2 – 4.3.12, 4.4.0 – 4.4.2`). A port is inferred, not proven: two separate fixes for one ticket, or sharing a common message, can be
   marked, and a port with another message and no shared ticket is not.

Then, in the same step:

- groups changes per release and lists each release's tickets
- ticket titles come from the commit subjects (no reworded-titles file)
- adds the tracker link to each ticket (`tracker.taskUrl`)
- resolves each author key to a display name in `entries[].au`:
  1. an alias in `authors.aliases`, looked up by email, then by each name used with that email (case ignored)
  2. else the most used name of that email that matches `authors.validNameRegex` (at least two words of letters), so `nidhal.ben-yarou` becomes `Nidhal Ben Yarou` when both share an email
  3. else the name as written, reported as invalid
  
  Names that differ only in case are merged into the most used spelling. `process` logs every rename (`'raw' -> 'shown' (alias | same email | same name, other case)`). It also prints a `WARNING` listing each invalid name with its email and commit count, which is what to map in `authors.aliases`. Those names (without emails) also go to `review.invalidAuthors`, which the page's Review section shows.
- names the unreleased snapshot version from the `snap` label that `fetch` read from the branch's `pom.xml`
- `paths.trackerNotes` (release-note tickets exported from the tracker) is optional: without it, titles and types come from the commits
- copies `title`, the tracker name and `topics` into `meta` for the page

## 5. Enrich (optional): AI descriptions, short titles and tags -> `out/ai-data.jsonl`

Each change's prompt is an optional `Ticket title: <tracker title>` (from `paths.trackerCache`, filled by `fetch`), then `Commit messages:` and every distinct full commit message (subject and body, from `paths.raw`) with the ticket IDs removed, joined by `---` and truncated at `llm.maxTextChars`. The same prompt is used for the description, title and tags calls. No merge request or tracker description is read (a ticketless change has no ticket title).

```bash
python changelog.py --config <cfg> enrich                  # every ticket and ticketless change, every run
```

- **per ticket** (the prompt uses the commits of every change naming it), then **per ticketless change** of any type or release (key `commit:<sha>`, its first commit): same description, short title and tags, from all the commits of the change, no tracker title (scenarios: `test-scenarios/ticketless-changes.md`)
- **title**: a second LLM call (`llm.titleSystemPrompt`) writes a title following `<Keyword> <Module>: <what changed>`, the keyword being one of `llm.titleKeywords` (Add, Fix, Improve, Speed up, Secure, Upgrade, Configure, Migrate, Refactor, Remove, Revert, Document, Test, Build; the list replaces `{keywords}` in the prompt). Its inputs are the same prompt as the description's (ticket title and commit messages). A title over `llm.titleMaxChars` (110) or not following the pattern is asked for once more; the better answer is kept: on the pattern first, then within the limit, then (both over it) the shorter one; otherwise the rewrite. `render` lists the stored titles still over the limit or off the pattern (run `enrich` again to redo them). The answer is cleaned (first line only, no quotes, markdown, `Title:` prefix, ticket IDs or trailing period) and stored as `title`, `titleModel`, `titleAt` beside `desc`
- **retries**: every LLM call is retried until it succeeds, with no limit, on any failure (rate limit or other HTTP error, network error or timeout, malformed response, invalid reply), waiting `Retry-After` (at most 1 hour) or 5 s, 10 s, 15 s... up to 60 s. The run does not end, and the page is not built, while a call keeps failing; Ctrl+C stops it. `llm.retries` (3) only limits the tracker requests
- **output**: `paths.ai` (`out/ai-data.jsonl`), one JSON line per change (`id`, `desc`, `title`, `tags`, models, times, `inputs`), appended as each change finishes; emptied when `enrich` starts, so nothing survives a re-run (repeated prompts are answered by the LLM cache proxy); `process` drops an `ai` section left in `out/changes.json` by an older version
- **no tracker title** (ticketless changes, tickets the tracker did not name): the description uses `llm.commitOnlySystemPrompt` (else `llm.systemPrompt`), and `llm.commitOnlyRule` is appended to the title and tags prompts
- every change is sent on every run: description, title and tags
- the log shows one `done/total` line per finished change; retries, skipped changes and errors are listed only with `--verbose`, but the summary gives the first error
- with `--verbose`, each written title is logged as `'old title'` -> `'new title' (N chars)`
- parallel LLM calls (`--workers N` / `llm.workers`, else 5); each change's line is written as soon as it is done (a failed change keeps what it got)
- changes with no commit message are skipped
- options: `--model`, `--base-url`, `--workers`, `--temperature`, `--max-tokens` only; to redo AI text, run `enrich` again
- sends commit messages and ticket titles to the LLM endpoint

## 6. Render: `out/changes.json` -> `out/changelog.html`

```bash
python changelog.py --config <cfg> render
```

Reads `paths.changes` without changing it and builds the page data from the `process` sections and the cached AI results of the tickets they contain. With `llm.replaceTitles` set to `false` the page keeps the original ticket titles and the hover card shows the AI short title under an `AI title` badge. With `true` (the value in config.json) it replaces the `ti` of each ticket and ticketless change with its AI short title and keeps the replaced one in `ti0`; the hover card shows it as `AI title was: …`. It then generates the page from `template/changelog.html`.

## 7. Open the page

`out/changelog.html`

Clicking a change shows it alone with its backports, side by side on one row; a second click, `Show all changes` or Esc brings the others back. Hovering a change shows its card: ticket links, commits, the authors of the ticket's commits (or of the commit, for a ticketless change; at most 6 names, then `+N`) and the AI description. `AI labels` shows or hides all AI text. Clicking a version number or tag goes to the top of that version.

## Shortcuts and updates

- `python changelog.py --config <cfg> all` = fetch + process + enrich + render; args after `all` go to enrich; `all --no-enrich` = fetch + process + render
- later updates: `all` again (enrich only asks the LLM about new tickets)

## Progress output

Every step prints flushed progress lines prefixed with the time elapsed in that step (`[mm:ss]`, from `common.log`), and `changelog.py` prints `== [n/N] <step>` and `== <step> done in Xs`.
`fetch` logs each range as `[i/N] <version>: <from>..<to>, <total> commits`. It then logs the commits that are new, already seen or excluded, and how long the range took. At the end it lists each exclusion pattern with its commit count and subjects, then the number of changes with a backport.
