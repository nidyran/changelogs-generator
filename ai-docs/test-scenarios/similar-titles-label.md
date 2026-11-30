# Label of the boxes that show similar titles together

In the columns view, neighbouring changes of one version whose titles share a two-word phrase are drawn in one box. This is
display only: they stay separate changes in the data. The box says so and names the shared words. Common words are ignored,
and words are compared on their first 7 letters but shown in full. Changes shared across lines are never boxed this way.
Logic: `bigr()`, `mergeSeq()` and `whyTag()` in `template/changelog.html`. Unit test: `test_similar_titles_label` in
`tests/test_template_script.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| SIM-01 | Neighbouring changes `Bump Design system to latest version` and `consume the design system as @platform/csa-design-system` | `render`, open the page | One box: `2 separate changes`, then `Similar titles: design system` above the two titles |
| SIM-02 | Same | Hover the label | Tooltip: separate changes, shown together only because neighbouring titles share these words; they may be unrelated |
| SIM-03 | A third change that shares another phrase with the box | Open the page | The label lists both phrases; the titles need not all contain each one |
| SIM-04 | More than three shared phrases | Open the page, hover the label | Three phrases and `+N`; the tooltip lists them all |
| SIM-05 | Shared words longer than 7 letters | Open the page | The words are shown in full |
| SIM-06 | A change on its own, or shared across lines | Open the page | No `Similar titles` label |
| SIM-07 | Dark theme | Open the page | The label and its words are readable |
