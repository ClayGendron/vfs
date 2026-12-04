# The docs say how a listing pages

A draft, written on 2026-11-21 by the documentation check of [a listing comes back a page at a time](../2026-11-21-a-listing-comes-back-a-page-at-a-time/spec.md). That work changed docstrings only, because a page under `documentation/` is written under a person's guidance. Amended on 2026-12-04 against `dev` at `bd9bc4d1`, after [the spec review of that day](reviews/2026-12-04-spec-review.md). It serves no roadmap story.

## The outcome wanted

A reader of the published docs learns that `ls`, `tree` and `glob` page, what the key is, what a page does when rows change between calls, what it refuses, and what a page costs across mounts, without reading the API reference first.

## Builds on

The listing cursor, built on `dev`: `src/vfs/cursor.py`, `src/vfs/results/paging.py`, the keyset pages of `src/vfs/storage/backends/database/keyset.py`, and the docstrings of `AsyncVirtualFileSystem.ls`, `tree` and `glob` (`src/vfs/base.py:865-935`, `:1395-1466`).

## What the code does today

Every fact below was checked on `dev` at `bd9bc4d1`; EXECUTED means a probe ran against the worktree's `src/`.

- The three listing verbs take `after` and `limit`, keyword-only, default `None`, on every face (`tests/base/test_listing_cursor.py:336-342`). `grep` takes no `after`, and the `limit` of `search` is the most results, default 10 (`src/vfs/base.py:1631`, `:1644`). A cursor on `grep`, `search` or `traverse` was left out of the cursor's scope (`agents/2026-11-21-a-listing-comes-back-a-page-at-a-time/spec.md:59`).
- The key is a plain path, the path of the last row of a page, returned as `Result.next_after` and `None` when the listing is done (`src/vfs/results/envelope.py:371-376`, `:386`). The text form ends `more: after=<key>` (`src/vfs/results/render.py:72`).
- A page holds the rows strictly after the key, in path order, at most `limit`, and no row after the frontier, the smallest key a storage gave back (`src/vfs/results/paging.py:49-80`). So a page can be short and still carry a key (`src/vfs/base.py:888-891`).
- `limit` is from 1 to 2,147,483,647, with no default (`src/vfs/params.py:161-163`, `:69`). EXECUTED: 0 and 2,147,483,648 are refused with `invalid`.
- The key of `ls` must name a child of the directory, of `tree` a path strictly beneath its root, and `glob` takes any key (`src/vfs/cursor.py:71-89`, `src/vfs/results/paging.py:83-97`). EXECUTED: a foreign key is refused with `invalid`, "the key is not in this listing"; a key that is no path with `invalid`, "after is no path"; a key that names no row resumes after where it would sort.
- `ls` of `observations`, and `glob` with `observations` or `max_count`, are refused when they pass a page (`src/vfs/params.py:452-456`, `:529-533`).
- No snapshot is kept between pages. EXECUTED: after the first page of `/notes` (`a.md`, `b.md`), a file added before the key was not seen, the deletion of the key's own file did not stop the next page, a file added after the key was seen, and a file deleted after the key was not.
- Each page is checked against the caller's rights afresh (`src/vfs/base.py:891`). The database storage fills a page to `limit` with rows the caller may see (`src/vfs/storage/backends/database/keyset.py:1-20`). EXECUTED: a caller granted 6 of 40 files drained them in three full pages of 2, and a key it was never shown resumed after it.
- Across mounts, a mounted storage whose paths all sort before the key is not asked for rows (`src/vfs/cursor.py:100-104`, `src/vfs/paths.py:368-386`). A storage with the `listing_cursor` trait pages itself; any other is asked for its whole listing on each page (`src/vfs/cursor.py:105-109`). EXECUTED: every page of `ls`, `tree` and `glob` asked `stat` of every mounted root the listing reached, whether or not its row was on the page.

## The problem

The published docs say nothing of pages. The glossary has no term for one, so the `ls` docstring cannot mark it. `documentation/maintainers/mounts.md` counts the storage calls of a listing and not of a page, and one of its sentences, that no mounted root is asked for a path the caller does not get, is false for a page. No tutorial shows a listing read a page at a time.

## Decisions

1. **A glossary term "Page" holds the rules.** It is written in `documentation/reference/glossary.md` and `glossary.json`, and marked as `:term:` in the docstrings of `ls`, `tree` and `glob` (`src/vfs/base.py:888`, `:926`, `:1438`), as `documentation/maintainers/how-we-document.md` asks of every use of a term in a docstring. Its description says what a page is, how `next_after` is used and when to stop, what the key must be for each verb, the bounds of `limit`, what a page does when rows change, what a caller with partial rights sees, and which calls take no page. Reason: the glossary's form is a description with "its rules, an example and its edges", and every other page can link to it.
2. **The key is defined inside the term "Page", not as a term of its own.** Reason: "key" is used only of a page, and one term keeps one meaning in one place.
3. **A rule in `mounts.md` says what a page costs across mounts,** placed after the rule that counts a listing's calls. It states the per-page `stat` of every mounted root as the code does it today, and the sentence before it says that an unpaged `glob` asks no mounted root for a path the caller does not get, and that `ls` and `tree` ask every mounted root they reach. Reason: the page documents what is true, and the cost is real.
4. **The per-page `stat` is written as a defect in a draft spec of its own,** [a page asks no mounted root whose row it does not hold](../2026-12-04-a-page-asks-no-mounted-root-whose-row-it-does-not-hold/spec.md). No code changes here.
5. **Step 5 of the first tutorial lists a directory a page at a time:** three files, one page of two printed, then a loop over `next_after` that collects every path. Its cells call `print(...)`, so the output blocks are what a notebook shows. Reason: Steps 2 to 4 show text a notebook does not print, a defect written as [the first tutorial shows what a notebook prints](../2026-12-04-the-first-tutorial-shows-what-a-notebook-prints/spec.md), and the new step must not repeat it.
6. **The docs say that `grep` and `search` take no page and stop there.** Reason: their lack of a page is a recorded scope decision of the cursor's spec, not a defect, so no promise is made about them.

## Tests

- `scripts/docs.sh check` exits 0. The export holds the term `page`, and its `code` lists `AsyncVirtualFileSystem.ls`, `tree` and `glob`. The browser tests of the check run in the `Docs site` workflow of the pull request.
- The two new Python fences of `documentation/tutorials/build-your-first-file-system.md`, run in order after the page's earlier fences on `dev`, print exactly the two `text` blocks under them. No test under `tests/` runs a fence under `documentation/`, so this is run by hand and recorded in the commit message.
- `uv run ruff check src/ tests/` and `uv run ruff format --check src/ tests/` exit 0, because `src/vfs/base.py` changes.

## Scope

In: `documentation/reference/glossary.md`, `documentation/reference/glossary.json`, `documentation/maintainers/mounts.md`, `documentation/tutorials/build-your-first-file-system.md`, the `:term:` markers in the `ls`, `tree` and `glob` docstrings of `src/vfs/base.py`, and three tests in `tests/base/test_listing_cursor.py` that hold the Page entry's promises on rows deleted and rights revoked between pages and on a key the caller was never shown. Out: any change to behaviour; the per-page `stat` and the notebook output, each in its own draft spec; a page for `grep`, `search` or `traverse`.

## Not checked

The pages were not drawn in a browser by hand. The module docstrings of `src/vfs/cursor.py` and `src/vfs/results/paging.py` keep "page" unmarked. The house rule asks for the marker in private docstrings too; it is left undone here because the docs export does not refuse it, and it departs from that rule.

## Choices to confirm

- Where the rules live. Taken: the glossary term. Not taken: a new how-to page, which would add a page to `navigation.json` and say the same things a second time.
- The key. Taken: defined inside "Page". Not taken: a term "Key" or "Cursor" of its own.
- The marker. Taken: all three public listing docstrings, as the house rule on terms in docstrings asks. Not taken: `ls` alone, which departs from that rule.
- The per-page `stat`. Taken: documented as it is, with a draft spec to change it. Not taken: leaving the old sentence, which a page makes false.
- The tutorial's output. Taken: `print(...)` in the new step. Not taken: a bare expression, which shows the `Result` repr in a notebook.

## One line

The glossary, the mounts page and the first tutorial say how a listing pages, as the code does it today.
