# Changelog CLI options

`python changelog.py [global options] <step> [step options]`

## Global options

Put them before the step name. They work with every step.

| Option | Effect | Default |
|---|---|---|
| `--config FILE` | Config file to use (must come first) | `config.local.json` if it exists, else `config.json` |
| `--verbose` | Lists every excluded commit, author alias and ticket instead of counts | off (`CHANGELOG_VERBOSE=1` also turns it on) |

## Step options

| Step | Option | Type | Default / effect |
|---|---|---|---|
| `fetch` | none | | Reads git (tags, branches, commits) into `paths.raw`, then the ticket titles of the tracker into `paths.trackerCache` |
| `process` | none | | Builds the changes from `paths.raw` into `paths.changes` (no git, no network, no LLM) |
| `enrich` | `--model M` | str | `llm.model` (exits with an error if neither is set) |
| `enrich` | `--base-url U` | str | `llm.baseUrl` |
| `enrich` | `--workers N` | int | `llm.workers`, else 5 (LLM calls in parallel) |
| `enrich` | `--temperature T` | float | `llm.temperature`, else 0.2 |
| `enrich` | `--max-tokens N` | int | `llm.maxTokens`, else 2048 (output tokens per reply) |
| `render` | none | | Renders `paths.changes` (with its `ai` section) into `paths.html` |
| `all` | `--no-enrich` | flag | Runs only fetch, process and render (no LLM) |
| `all` | any enrich option | | Passed on to the enrich step (`all` runs fetch, process, enrich, render) |

Sources: `changelog.py` (steps, `--config`, `--verbose`, `all`), `src/enrich.py:241-247` (enrich options).
