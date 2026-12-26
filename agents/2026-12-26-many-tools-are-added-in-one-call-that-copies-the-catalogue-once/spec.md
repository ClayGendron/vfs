# Many tools are added in one call that copies the catalogue once

A draft, written on 2026-12-26 against `dev` at `0b0dbfda`. It is not reviewed, and nothing is built. It serves no roadmap story; it records a cost found while the test suite's slowest tests were measured, in [study 02 of the pull-request test spec](../2026-12-25-a-pull-requests-tests-finish-in-five-minutes/studies/02-cheaper-tests-halve-the-postgres-legs-and-save-a-seventh-of-the-python-legs.md).

## The outcome wanted

A host that registers many tools at its start pays for each tool's own schema and manual, and for one copy of the catalogue, however many tools it adds.

## Builds on

- The catalogue of `/bin`, built on `dev`: `Catalogue` in `src/vfs/catalogue.py`, an immutable snapshot that a registration swaps under `_tool_lock`.
- `add_tool` in `src/vfs/base.py:1741` and its synchronous twin in `src/vfs/sync.py:383`.
- It waits for nothing.

## What the code does today

- `add_tool` calls `Catalogue.with_added` (`src/vfs/catalogue.py:162`), which compiles the tool and then copies the mapping of entries, the names, the paths and the tool names, each whole.
- A snapshot is never changed after it is made, so a call that reads the catalogue while a tool is added reads one state of it. The copy is what buys that.
- Adding `n` tools one at a time therefore copies in proportion to `n` squared.

## The facts

- EXECUTED on 2026-12-26 with `spikes/02/addtool.py` of the pull-request test spec, on a shared four-core machine, 10,000 tools of one parameter: 0.89 ms a call over the first 2,000, then 1.38, 1.47, 1.71 and 2.03 ms over each 2,000 after. The whole took 15 s.
- EXECUTED in the same run: over 500 calls past 10,000 tools, under a profiler, `with_added` held 1.37 s, of which 0.85 s was compiling the tool and the rest the four copies.
- EXECUTED for study 02 on another day: 1.2 ms a call at first and 2.9 ms at the end, about 20 s of the 41 to 45 s that `tests/base/test_tools.py::test_ten_thousand_tools_rights_and_page_counts` takes.
- READ: no page of the documentation adds more than one tool at a time, and no public call adds more than one.

## The problem

At a few hundred tools the copy is lost in the compile. At 10,000, the size the tests hold the tools' listing to, it is about half of the start. It is paid once a process and by no verb call, so it is a small fault. It is written down because the shape is quadratic and the start is what a host waits on.

## Choices this leaves

- **A call that adds many.** `add_tools(tools)` compiles each and swaps one snapshot. It is additive, it can refuse the whole list on the first bad tool and leave the catalogue unchanged, and it is one more name on the public surface.
- **`add_tool` that takes one or many.** No new name. The call's refusals must then say which tool was refused.
- **A snapshot that shares its parts.** A persistent map makes each addition cheap with no change to the surface. It is the largest change, and it slows each read of the catalogue, which every call to a tool makes.
- **Nothing.** The cost is 15 s for 10,000 tools and about 0.2 s for 200.

## Tests

- A count of the copies: 1,000 tools added in one call make one new snapshot.
- A list whose last tool is refused leaves the catalogue as it was, and the refusal names the tool.
- `test_ten_thousand_tools_rights_and_page_counts` with its tools added in one call.

## Not checked

- How many tools a real host registers.
- The cost of the start's write of the entries, which is chunked and was not measured here.

## One line

Each `add_tool` copies the whole catalogue, so 10,000 tools copy it 10,000 times, and one call that adds many would copy it once.
