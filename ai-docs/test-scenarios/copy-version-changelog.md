# Copy a version's changelog as Markdown

Each version box (tag such as `4.3.4`, or snapshot such as `4.4.3-SNAPSHOT`) has a **Copy changelog** button at the
right of its header. It copies the changes of that version to the clipboard as Markdown, grouped by type (Breaking
changes, Features, Fixes, Improvements, Chores, then any other type). Each change is one bullet: its title in bold, its
tickets linked to the tracker (a ticketless change: `no ticket, commit <sha>` linked to GitLab), then the AI description
and the component tags, when known. The changes are the ones the box lists (`changes(r)`), whatever the search box holds.
With the AI labels off the copy has no descriptions or tags and uses the original titles, as the page does.
Code: `versionMd()`, `changesMd()` and the `button[data-cpv]` click handler in `template/changelog.html`. Unit tests:
`tests/test_version_md.py`.

Example:

```markdown
## 4.3.4 (2025-10-20)

### Fixes

- **Fix Login: the token is kept after a refresh** ([PTFM-1](https://app.clickup.com/t/37265841/PTFM-1))
  The login keeps the session token after a page refresh.
  Tags: `backend`, `api`
```

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| CPV-01 | Tagged version with tickets and AI results | Click **Copy changelog** on its box, paste in an editor | `## <version> (<date>)`, then one `###` section per type present; each ticket linked; AI description under the title; `Tags:` with the component tags; button shows `Copied` for a moment |
| CPV-02 | Unreleased line (develop snapshot) | Same on its box | Heading `## 4.4.3-SNAPSHOT (unreleased, last commit <date>)` |
| CPV-03 | Change grouping several tickets with the same AI description | Copy | All tickets linked on the bullet; the description once; tags merged without duplicates |
| CPV-04 | Ticketless change | Copy | `(no ticket, commit [abcdef12](<gitlabUrl>/-/commit/<sha>))`; its AI description and tags from `commit:<sha>` |
| CPV-05 | AI labels switched off | Copy | Original titles, no descriptions, no `Tags:` lines |
| CPV-06 | Version with no changes | Copy | Heading, then `No changes.` |
| CPV-07 | Search text that hides some changes of the box | Copy | Every change of the version is copied, not only the visible ones |
| CPV-08 | Clipboard blocked by the browser | Click the button | Button shows `Copy failed` for a moment; nothing else changes |
