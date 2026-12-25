# What the closing check sees

Captured at `0b0dbfda` on 2026-12-25 by `timeout 300 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-10/what_the_closing_check_sees.py`.

- files covered: 436; states tried: 9
- the check before the sweep: exit 1; ['not the sentence of the list: 2026-11-17-search-applies-its-file-filters-to-rows-in-hand/spec.md', 'files covered: 436; faults: 388'] 
- the sweep: exit 0; ['files covered: 436; faults: 0'] 
- the check after the sweep: exit 0; ['files covered: 436; faults: 0'] 
- files that lost a line: 0
- the sweep a second time: exit 1; [] nothing written: a state sentence stands already in 2026-11-17-search-applies-its-file-filters-to-rows-in-hand/spec.md
- one sentence with another number: exit 1; ['not the sentence of the list: 2026-11-17-search-applies-its-file-filters-to-rows-in-hand/spec.md', 'files covered: 436; faults: 1'] 
- one sentence taken out: exit 1; ['not the sentence of the list: 2026-11-20-vfs-serves-sqlite-and-postgres-only/spec.md', 'files covered: 436; faults: 1'] 
- a sentence on a file listed as not built: exit 1; ['a sentence that the list does not give: 2026-11-21-a-grep-under-many-sessions-on-sqlite-serves-fewer-calls-than-one-session/spec.md', 'files covered: 436; faults: 1'] 
- a file left out of the list: exit 1; ['not in the list: 2026-11-17-search-applies-its-file-filters-to-rows-in-hand/spec.md', 'files covered: 436; faults: 1'] 

## One sentence of each state

- built: Built on 2026-12-11, by pull request 130. What follows was written before that and is not changed.
- in part: Built in part on 2026-12-11, by pull request 130: one half. Not built: the other half.
- as another page: Built on 2026-12-07, by pull request 125, and on 2026-12-11, by pull request 130, as [the plan](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/plan.md), which holds where the two differ.
- in part as another page: Built in part on 2026-12-11, by pull request 130, as [the plan](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/plan.md), which holds where the two differ. Not built: its decision 4.
- closed: Closed on 2026-12-25 without being built: the edge stays.
- early: Built before 2026-12-08, as [the inventory of that day](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/data/inventory.json) records. vfs serves no MCP resource, sends no resource link and has no `vfs://` address: these were built and removed within pull request 130. [The list of stale lines](../2026-12-11-specs-that-still-describe-mcp-resources-are-brought-up-to-date/spec.md) names each place where this page says otherwise.
- early in part: Built in part before 2026-12-08, as [the inventory of that day](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/data/inventory.json) records: one half. Not built: the other half.
- stale alone: Checked on 2026-12-25. Where this page says `step.paths` for every path a step acts on, the code says `step.reach`; `paths` is the caller's own argument.
