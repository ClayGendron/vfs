# A listing drops its hidden children in the statement

A draft, written on 2026-12-17 against `dev` at `29591618`. It is not reviewed, and nothing is built. It is work the code review of the grants read through the closure recorded and left (`reviews/2026-12-17-code-review-grants-read-through-the-closure.md`, "The listing" and "Left as found, and why", in the work directory `agents/2026-12-16-google-drive-scale-performance/` on the open branch `perf/arch-1-grant-materialization` at `1b55afef`). This spec waits for that branch to land.

## The outcome wanted

`ls` of a directory whose children are mostly hidden from the caller receives bytes in proportion to the children it returns, on Postgres. The rows returned, their order and the page cursor are unchanged.

How it is seen: the benchmark's `rights_ls_users_gdrive_1000` row receives a few thousand bytes where it receives about 410,000 today, counted by the harness.

## Builds on

The listing statement of the branch above (`src/vfs/storage/backends/database/roads.py`, `children_with_roads`). On Postgres it reads a directory's children and, in the same statement, settles for each hidden directory whether it is on the road to something the caller may see. Its verdict has three values: on a road, not on a road, or not settled, in which case the base's road check runs for that child.

## What the code does today

Read and measured on that branch at `fb642216` and `1b55afef`.

- The statement returns every child of the directory, visible or not, with its verdict. Python keeps the visible children and the hidden directories that are on a road, and drops the rest.
- On `/users` of the benchmark corpus, one `ls` by a member receives about 410,000 bytes, as on the base. The deleted stored-rows design received 6,225.
- The same `ls` is 7 statements and 375 to 1,858 blocks, where the base took 9 to 10 statements and 31,213 to 37,272 blocks. Blocks follow the roads found; bytes still follow the directory.
- Over the wire protocol every `ls` is a page: `limit` defaults to 32,768 (`src/vfs/mcp/verb_tool.py`).

## The problem

A directory of 2,500 home folders, of which the caller sees a handful, is the ordinary case of a shared drive. The caller pays for 2,500 rows on the wire to be shown five. On a server 20 to 50 ms away about 410,000 bytes is several congestion-window round trips on a fresh connection, on a verb that is among the three calls in four that are reads. The cost must follow what is returned.

## Decisions

1. **The statement filters where the verdict is settled.** A child that is visible, or a hidden directory settled as on a road, is returned. A hidden child settled as not on a road is not returned. A hidden directory whose verdict is not settled is returned with its null verdict, so the base's check can still run for it. Reason: only a settled verdict may drop a row; a null one silently dropped would hide a road.
2. **A page reports where its read stopped.** A page is cut by `limit` over the children read, and filtering in the statement makes "the last child read" differ from "the last child returned". The statement returns the read position beside the rows, as one extra column or one extra row, and the cursor is minted from it. Reason: the cursor must resume after the last child read, or a page of mostly hidden children is read again.
3. **A page may be short and is never empty unless the directory is spent.** The page reads up to `limit` children and returns those that survive. Where none survive and children remain, the read continues inside the call under the existing row ceiling. Reason: a caller must not be handed an empty page with a cursor.
4. **SQLite is unchanged.** It takes the base's listing and road check; no bytes cross a network there.

## Cost

Per verb call. Bytes received fall from every child to the children returned plus the unsettled ones. Blocks are unchanged: the statement already reads every child to settle the roads. Statements stay at 7.

## Tests

Written first, each seen failing:

- A counted test on the Postgres leg: an `ls` of a directory of 2,000 hidden children and 3 visible ones receives rows for the 3 and for the unsettled, asserted on rows fetched, never on time.
- The existing differential tests of the listing against the base's `ls`, whole and paged at 1, 2, 7 and 100 a page and under a row ceiling, stand unchanged: the answer does not move.
- A leak test: two worlds that differ only in what lies beneath a hidden child not on a road return the same rows, the same cursor and the same number of statements.
- A page of only hidden children followed by a visible one returns the visible one and a cursor after it.

## Scope

In: `roads.py`, the listing glue in `listings.py`, the cursor's read position. Out: `tree` and `glob`, which keep the base's road check; SQLite.

## Not checked

- What an unsettled child costs when a directory holds many of them (many children trashed first, for example); the review did not reach it.
- Whether the read position can ride in the cursor as it is, or the cursor's format changes.

## Choices to confirm

- **How the read position is returned.** Taken: one extra column, repeated on each row, with a final row of nulls when no row survives. The other option is a second statement that reads the position, which costs a round trip.

## One line

A listing of a directory of mostly hidden children ships every child and drops them in Python; drop the settled hidden ones in the statement and return where the read stopped, so bytes follow the answer.
