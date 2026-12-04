# Spec review: The docs say how a listing pages

Reviewed: [the spec](../spec.md) as committed on `dev` at `bd9bc4d1`, the draft of 2026-11-21. The review and the amendment were made in one pass, with no author to answer; that departs from the skill, which asks for a fresh reader, and every finding below is answered in the Disposition against the amended text. Read with it: [the cursor's spec](../../2026-11-21-a-listing-comes-back-a-page-at-a-time/spec.md), `AGENTS.md`, [how we work](../../../documentation/maintainers/how-we-work.md), `docs-app/README.md`, `scripts/docs_export.py`, and every published page under `documentation/`. Probes, run with the worktree's `src/` against the extension built from the identical `crates/`: a drain of `ls`, `tree` and `glob` with refused keys and limits; rows added and deleted between pages; a caller with partial rights; storage calls counted per page over two mounts; the tutorial's fences run in order. Box: 15 minutes, reached at the Disposition.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1, a glossary term "Page" marked in the `ls` docstring: holds. READ: `scripts/docs_export.py:23-37` refuses a `:term:` marker the glossary does not define, which is the refusal the spec reports. The term's content is not decided: M2.
2. Decision 2, a paragraph in `mounts.md` on a page's cost: holds in place. Two of its three claims are imprecise and one cost is missing: M1.
3. Decision 3, a drain loop in the first tutorial: holds. Whether its output blocks are true in a notebook is not said: L2.

## Acceptance criteria, countable as written

1. "`scripts/docs.sh check` passes, with the glossary term exported and linked from the docstring": countable, an exit code and an entry in the export. No criterion holds the tutorial's fence true, and no test runs a fence under `documentation/`. READ: `conftest.py:39-45` runs `README.md` and `docs/` alone. L2.

## The diagram and the scope

- Diagram: none, and none is needed; the change is to pages and one docstring marker.
- Scope: one landing. "Out: any change to the code" contradicts decision 1, which edits a docstring under `src/`: L1.
- Dependencies: the listing cursor, built on `dev` (READ: `src/vfs/cursor.py`, `tests/base/test_listing_cursor.py`); its branch is merged into `dev` (EXECUTED: `git merge-base --is-ancestor`).

## Scale and the production posture

- No statement, loop or structure is added. The docs must state a page's cost honestly at the reference deployment, where a mount is a storage and a `stat` is a round trip: M1.

## Constitution and AGENTS.md checks

- Primitives: Namespace and Mount are described, none is added. No code behaviour changes. A docstring marker adds no reference to a spec. Count never clock holds: every cost stated is a count of storage calls.

## Premortem

1. The mounts page states that a page asks only the mounts after its key, and a maintainer reading it misses that every mounted root is asked on every page. EXECUTED: M1.
2. A reader drains a listing and stops at the first short page, losing rows. READ: `src/vfs/base.py:890-891` says a page can be short and still carry a key. Folded into M2: the term must say when to stop.
3. A reader runs the tutorial in a notebook and sees a `Result(...)` repr where the page shows text. EXECUTED: L2.

## Findings, most severe first

1. **M1. The cost the spec would have `mounts.md` state is imprecise, and it leaves out a cost the code pays** ([The problem](../spec.md#the-problem), second bullet). "A page asks only the mounts whose paths lie after its key" is not what the code does: a mounted storage is skipped only when all of its paths sort before the key (`src/vfs/cursor.py:100-104`, `src/vfs/paths.py:368-386`), and a mount after the page is asked again from its start on every page. "A mount point's row obeys the key like any row" is true of the row and not of its `stat`. EXECUTED: over two mounts, `tree("/", limit=4)` drained in five pages and asked `stat` of both mounted roots on each page, ten calls for two rows; `ls` and `glob` did the same. `mounts.md` says that "no mounted root is asked for a path the caller does not get", which a page makes false. Evidence that closes it: the decision names the per-page `stat`, the old sentence is limited to an unpaged listing, and the defect is written as a draft spec.
2. **M2. The term's content is a choice left to the build** ([Decisions](../spec.md#decisions), decision 1). The definition names rows, `limit` and the next key, and leaves out what the key must be for each verb, the bounds of `limit`, what an invalid or foreign key answers, what a page does when rows change between calls, what a caller with partial rights sees, which calls take no page, and that a short page is no end. READ and EXECUTED, each fact as listed under What the code does today in the amended spec. Evidence that closes it: the decision lists what the description holds, and each fact is cited.
3. **L1. Scope says no code changes, and decision 1 edits a docstring.** Fix text: "In: ... one `:term:` marker in the `ls` docstring of `src/vfs/base.py`. Out: any change to behaviour."
4. **L2. The tutorial's output is not held true.** Steps 2 to 4 end a cell in a bare expression and show the text form, and a notebook shows the pydantic repr (EXECUTED: `Result` defines `__str__` and no `__repr__`, `_repr_pretty_` or `_repr_html_`). Fix text, decision 5: "Its cells call `print(...)`, so the output blocks are what a notebook shows", with a criterion that the new fences, run in order, print the blocks under them, and the older steps written as a draft spec of their own.
5. **L3. The verbs that do not page are not named.** Fix text, decision 6: "The docs say that `grep` and `search` take no page and stop there", because the cursor's spec left them out of scope at its line 59.

## Checked and found clean

- The problem's first claim: the glossary defines no "Page" (READ: `documentation/reference/glossary.md`, `glossary.json`), and no page under `documentation/` mentions `after`, `limit`, `next_after` or a listing page outside `planned-api/` (EXECUTED: a search of the tree).
- The problem's third claim: the first tutorial lists `/` whole (READ).
- The docstrings the spec cites hold `after`, `limit` and `next_after` (READ: `src/vfs/base.py:888-892`, `:926-927`, `:1437-1440`; `src/vfs/results/envelope.py:371-376`; `src/vfs/storage/protocol.py:140-148`).
- Every refusal the term will state: EXECUTED, each with kind `invalid` and the message quoted in the amended spec.
- Note, no rank: the sentence of `mounts.md` that mounted roots "are asked after the storages answer" reads as a rule for `glob`; `tree` asks its heads beside the storages (`src/vfs/listing.py:310-312`). It is left as it is and named in the defect spec's facts.

## Disposition

- M1. fixed: decision 3 states the per-page `stat` and limits the old sentence to an unpaged listing; decision 4 writes the defect as [a page asks no mounted root whose row it does not hold](../../2026-12-04-a-page-asks-no-mounted-root-whose-row-it-does-not-hold/spec.md). READ, confirmed.
- M2. fixed: decision 1 lists what the description holds, decision 2 places the key inside it, and What the code does today cites each fact. READ, confirmed.
- L1. fixed: Scope carries the fix text. READ, confirmed.
- L2. fixed: decision 5 carries the fix text, Tests names the fence check, and the older steps are [the first tutorial shows what a notebook prints](../../2026-12-04-the-first-tutorial-shows-what-a-notebook-prints/spec.md). READ, confirmed.
- L3. fixed: decision 6 carries the fix text. READ, confirmed.

## Verdict

Not yet: M1, the cost across mounts is imprecise and leaves out the per-page `stat`; M2, the term's content is left to the build. On `bd9bc4d1`.

2026-12-04, re-read on the amended draft: Fit to build. Nothing High or Medium stands: M1 and M2 are closed in the spec's text, the three write-ins are applied, and each Disposition line is confirmed.
