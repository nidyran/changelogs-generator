# Stable AI enrich prompts (LLM cache hits)

The LLM cache proxy keys a request on its whole body, so a prompt that changes for the same content misses the cache.
`enrich` builds one prompt per change, used for the description, the title and the tags calls: an optional
`Ticket title: <title>` line, then `Commit messages:` and the distinct full messages (subject and body) of the change's
commits, joined by `\n---\n`, truncated at `llm.maxTextChars`. A ticket's prompt holds the commits of every change
naming it; a ticketless change `commit:<sha>` holds all its commits. The messages carry no short hash or committer date,
each distinct message is sent once (a backport or a rebase changes neither), and the ticket IDs are removed from them
(`without_tickets`, using `dedup.ticketPatterns`), so a backport that names another ticket gives the same text. There are
no merge requests, no merge request state and no commit-only prompts.
Code: `src/enrich.py` (`without_tickets`, `messages`, `prompt`, `work`). Unit tests: `tests/test_stable_prompts.py`
(`WithoutTicketsTest`, `MessagesTest`), `tests/test_title_prompt.py` (`PromptTest`, `WorkTest`).

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| SAP-01 | A ticket with one commit with a subject and a body | `messages` | The text is the subject, a newline and the body; no short hash, no date |
| SAP-02 | A ticket with a commit and its backport (same message, other sha and date) | `messages` for both commits | The message appears once; the text equals the one for the original commit alone |
| SAP-03 | A ticket with distinct commit messages | `messages` | Each message once, in the given commit order, separated by `\n---\n` |
| SAP-05 | The same change enriched twice, or with the ticket title known / unknown | `prompt` | Identical text for the same input; `Ticket title: <title>\n\nCommit messages:\n<messages>` with a title, `Commit messages:\n<messages>` without (also for `None` or an empty title); nothing about merge requests or descriptions |
| SAP-06 | Kestra changelog flow run twice with no new commits or tracker title changes | Compare the proxy cache hits of the second run | Every enrich request is a cache hit |
| SAP-07 | `fix(PTX-1): save the lookup`, `PTX-1 - save the lookup`, `PTX-1: save the lookup`, `save the lookup (PTX-1)`, `[PTX-1] save the lookup`; `feat(SHW-1/PTX-2): add export`, `fix: SHW-3, PTX-4 both`, `fix: SHW-3 and PTX-4 both` | `without_tickets` | `fix: save the lookup`, then `save the lookup` four times; `feat: add export`, `fix: both`, `fix: both`: a list of IDs and its separators go together; no empty brackets, doubled spaces or leading separator |
| SAP-08 | A line holding only a ticket reference (`Refs PTX-2`, `Closes: PTX-2, SHW-9`) | `without_tickets` | The line is dropped (a message `fix: save`, a newline, `Closes: PTX-2, SHW-9` gives `fix: save`); lines without a ticket ID are left as written, with their spacing |
| SAP-09 | A message naming an ID that is not in `dedup.ticketPatterns` (`fix(ABC-1): keep it`) | `without_tickets` | The ID is kept |
| SAP-10 | A backport whose subject names another ticket (`fix(PTX-1): save`, `fix(SHW-7): save`) | `messages` | One message `fix: save` |
| SAP-11 | Ticket `PTX-1` named by two changes (original and a port), each with one commit | `work` | `commits` of both, in entry order; `messages` has both distinct messages; `title` is the cached tracker title, `None` when unknown |
| SAP-12 | Ticketless change of two commits | `work` | `commits` all its commits; `title` is `None`; the messages are joined in commit order |
| SAP-13 | Commits unknown to `out/raw-data.json`, or a text longer than `llm.maxTextChars` | `messages` | Unknown commits are skipped (empty text when none is known); a long text is cut at the limit and ends with `... [truncated]` |
