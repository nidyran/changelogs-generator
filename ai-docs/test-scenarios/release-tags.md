# Release tags that contain each change

Each change lists the release tags whose history holds at least one of its commits. A fix made for 4.3.2 is
therefore listed in 4.3.2, every later 4.3 tag, and every 4.4 tag that inherited or merged it. A ported copy
(cherry-pick) counts as one of the change's commits, so the tags holding the copy are listed too. Only ancestry is
used: no patch or diff.

- `fetch`: one `git rev-list --topo-order --parents <tag commits>` reads the whole graph. `common.tag_masks` hands each tag's bit down to its ancestors, merges included. `paths.raw` stores `tags` (the release tags in version order) and `inTags` (sha -> hex bit mask, only for range commits in at least one tag). One `rev-list` per tag took 77 s for platform-backend's 44 tags; the single walk takes 2.1 s.
- `process`: `entries[].tg` is the union of the masks of the change's commits, as tag names in version order. `[]` means the change is only on branches so far. With a `paths.raw` from an older `fetch` (no `inTags`), it logs a warning and writes no `tg`.
- `render`: the changes share few distinct lists (platform: 70 for 4017 changes). The page data holds each list once in `meta.tagSets`, and each change holds its index `tgi`; the page script puts `tg` back on load. Writing the lists out in full made the page go from 1.3 MB to 2.3 MB; with `meta.tagSets` it is 1343 KiB.
- Page: the hover card of a change shows `In N release tags: 4.3.2 – 4.3.12, 4.4.0 – 4.4.2`. A run covers consecutive tags of one line, and each version links to its release. A change on branches only shows `In no release tag yet`. Page data without `tg` shows no line.

Code: `tag_masks` in `src/common.py`; `src/fetch.py` (`tags`, `inTags`); `tags_of` in `src/process.py`; `src/render.py` (`meta.tagSets`); `TAGV`, `tagRuns`, `tagsLine` and the `tgi` restore after `const D` in `template/changelog.html`.
Unit tests: `TagMasksTest`, `PipelineTest.test_release_tags_of_changes` and `test_page_restores_release_tags` in `tests/test_changes.py`; `test_release_tags_line` in `tests/test_template_script.py`.

| ID | Preconditions | Steps | Expected Result |
|---|---|---|---|
| TAG-01 | Graph `a <- b <- c (1.0.0) <- d (1.0.1)`, side branch `a <- e` merged by `m` into `f (1.1.0)`, `g` after every tag | `tag_masks` | `a`, `b`, `c` in all three tags; `d` in 1.0.1 and 1.1.0; `e`, `m`, `f` in 1.1.0 only; `g` in none |
| TAG-02 | Pipeline repository: tag 1.0.1 on support/1.0.x; a develop commit cherry-picked to support before the tag; commits after the tag; develop-only and qa-only commits | `fetch`, `process` | PTX-1 and the cherry-picked change have `tg` `["1.0.1"]`; changes after the tag or only on develop or qa have `[]`; every entry has `tg` |
| TAG-03 | Lines 4.3.x (4.3.1 – 4.3.4) and 4.4.x (4.4.0, 4.4.1) | Hover a change in 4.3.2 – 4.3.4, 4.4.0, 4.4.1 | `In 5 release tags: 4.3.2 – 4.3.4, 4.4.0 – 4.4.1` (a run stops at the end of a line); non-consecutive tags are listed one by one; none gives `In no release tag yet` |
| TAG-04 | Rendered pipeline page | Open it, hover each change | The page data has no `"tg":` but has `"tagSets":`; the hover cards show `In 1 release tag: 1.0.1` or `In no release tag yet` |
| TAG-05 | platform-backend (44 tags), `fetch`, `process`, `render` without the tracker token | Hover `Sort public offer listings by offer order` (PTFM-3948) in 4.3.x | `In 3 release tags: 4.1.13, 4.3.12, 4.4.2`; the log shows `release tags: 24103/24631 commits` (2.1 s) and `3763/4017 changes are in at least one tag` |
| TAG-06 | `paths.raw` written before this change (no `inTags`) | `process`, `render` | Warning `has no inTags ... run fetch again`; no `tg`; the hover card has no release tag line |
