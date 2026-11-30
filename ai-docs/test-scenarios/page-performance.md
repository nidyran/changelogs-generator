# Page performance

The page draws every change (about 4,200 changes, 30,000 elements) so that Ctrl+F finds them all. To keep it responsive:

- **Hover card:** built once per change, 100 ms after the pointer stops on it; scrolling cancels it.
- **Search:** drawn 200 ms after the last keystroke. The changes of each release (`CH`) and their search text (`ST`) are
  kept; `group()` drops them, so the AI labels switch builds them again.
- **Paint:** changes (`.it`) have no `z-index` or `position`. Rails, frames and band lines are behind them (`z-index:-1` in
  the isolated `#cols`). The connector svg covers only its connectors.
- **Resize:** one pass per frame; `--hh` is set only when the header height changes.

Logic: `showTip`, `render`, `searchText`, `links`, `declutter` and `setHH` in `template/changelog.html`; unit tests:
`test_typing_renders_once`, `test_hover_card_is_built_once` and `test_resize_runs_once_per_frame` in `tests/test_changes.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| PRF-01 | Page open | Type a word quickly in the search | The page is drawn once, after the typing stops |
| PRF-02 | Search typed less than 200 ms ago | Click a version | Goes to the version; the page is not drawn again after that |
| PRF-03 | Page open | Move the pointer inside one change | The card opens once, after a short pause, and stays |
| PRF-04 | Card open | Move from the change to the card | The card stays open; its links and buttons work |
| PRF-05 | Pointer still over the changes | Scroll | No card opens while the page scrolls |
| PRF-06 | Page with AI text | Search an AI-only word, switch `AI labels` off, then on | Found, not found, found |
| PRF-07 | Page open | Look at frames, rails, band lines and the connector | Same look as before: frames and lines are behind the changes, and the connector joins its two changes |
| PRF-08 | Page open | Resize the window | Timeline labels, fork lines and connectors are redrawn in place; column headers stay below the page header |
