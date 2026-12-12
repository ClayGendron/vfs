# One unchanged descendant, four publication races

**EXECUTED** · On PostgreSQL 17.12 and SQLite 3.46.1, grep and search always returned the intended paths across the tested moves, access changes, deletion, restore and purge. **A hidden edit nevertheless changed search metadata after a rebuild.** The same descendant stayed at version 1 throughout its lifetime. That version alone cannot tell a future path or visibility index when a cached membership is obsolete.

## A hidden rewrite changes the exported statistics

**EXECUTED** · A named caller could read beneath `/vault`, including a deleted directory and its descendant with the one-word body “mariner”. The only other file was the hidden `/anchor.txt`. A rebuild had collected the descendant while live and published after its directory was deleted. A subsequent quiet refresh and rebuild kept the same mapping. The three observations below query “mariner” on the same mount. N is the document count exported in the search result. The term count is its document frequency, recorded as zero when absent.

| Named view | Live hits | Trash hits | N | Term count | Changed named fields since previous observation |
|---|---:|---:|---:|---:|---|
| Quiet rebuild | 0 | 1 | 1 | 1 | None |
| Hidden “shield” replaced by “shield second” | 0 | 1 | 1 | 1 | None |
| Rebuild again | 0 | 1 | 0 | 0 | Search `legs` and `lexical_stats` |

**EXECUTED** · The named caller's direct reads of the anchor returned zero rows with identical complete responses at all three points. The final rebuild replaced epoch 3 with epoch 4. The number of lexical mappings in published epochs for the deleted descendant fell from one to zero. Its chunk remained. The lexical leg stopped naming the term even in the successful trash search. All four valid search scopes exhibited the field change. No grep field changed. This tests consecutive states with a hidden edit and a maintenance decision, with all visible identities preserved.

**READ** · [The pending-work check](../../../src/vfs/storage/backends/database/indexing.py#L821) can skip a pass whose only unencoded file is deleted. The [visible lexicon](../../../src/vfs/storage/backends/database/lexical.py#L380) derives its statistics from the mappings and postings. [Search](../../../src/vfs/storage/backends/database/search.py#L315) obtains them before the candidate gates and overlay. [The trash scope](../../../src/vfs/storage/backends/database/scope.py#L117) selects a different side of the tombstone, with refusal for mixed scopes.

## Which guards held

**EXECUTED** · [The driver](membership.py) used real storage verbs, an ordinary private mount, one named principal and the system authority. Each of four hooks ran a competing operation after building and before publication using [the existing seams](../../../src/vfs/storage/backends/database/seams.py). SQL inspection was read-only. The target was `box/nested/leaf.txt` beneath `/public` or `/vault`. All topology operations addressed `box`. While the target existed, the same entry id, parent id, content hash, version and body version survived. The following counts and flag transitions agreed on both engines.

| Pass | Change before publication | Published state and answers |
|---|---|---|
| Refresh | Move the directory from readable `/public` to private `/vault` | The level changed from 2 to 0. The named caller lost access immediately. The system caller found only the new path. Publication marked the file encoded at epoch 2. |
| Rebuild | Open `/vault` and then delete the directory | Read access appeared immediately. Deletion moved the result from live to trash. The epoch stamp advanced from 2 to 3 while the liveness guard kept `encoded` false. |
| Refresh | Restore the directory after the hidden edit experiment, during another anchor refresh | The live body answered before and after publication. The old stamp stayed at 3, outside the published set 4 and 5. The next refresh covered it at 6. |
| Rebuild | Delete the directory again and immediately destroy its trash root | Both views lost the hit. The entry and chunk were gone. One stale mapping remained in epoch 7 through another quiet refresh and rebuild. An anchor rewrite and rebuild removed it at 8. |

**EXECUTED** · Two extra moves of the already covered directory changed the path and everyone level in both directions. Neither `chunked`, `encoded` nor the stamp changed. Closing and reopening the vault while the directory was deleted removed and restored the named trash hit. The system trash hit remained. All four publication boundaries retained every named response field compared with the immediately preceding query after the competing mutation.

**EXECUTED** · Catching up after restore changed the named live search's `rows`, `legs` and `lexical_stats`. The region content changed from null to “mariner”. Its highlighted preview and result score of 1 remained. After the purge publication the system search still reported two documents with one occurrence of the purged term. The final rebuild reported one document and no occurrence. The named search reported zero documents throughout the purge sequence.

**READ** · [Descendant moves](../../../src/vfs/storage/backends/database/topology.py#L832) update paths and labels without incrementing the stored version. [Relabel](../../../src/vfs/storage/backends/database/labels.py#L478), [descendant delete](../../../src/vfs/storage/backends/database/trash.py#L1102) and [restore](../../../src/vfs/storage/backends/database/trash.py#L1177) also leave it unchanged. [Publication](../../../src/vfs/storage/backends/database/indexing.py#L894) guards the encoding flag on liveness and version separately from the index stamp. [Region assembly](../../../src/vfs/storage/backends/database/search.py#L933) deliberately returns only a preview for a whole-body overlay.

**INFERRED** · Preserve the successful path and liveness checks. Guard a new cached membership independently of the body version. Retain a way to query authorized trash content even after its live mapping retires. Derive statistics and response fields from the requested view and its current content, including the overlay. These small interleavings test membership and exported fields. They do not establish performance, behavior during an uncommitted relabel, multi-result ordering or vector recall.

## Counts and replay

**EXECUTED** · [The records](membership.jsonl) contain 23 states per engine. Each state includes two authorities, two verbs and five scopes. Scopes are the default, `/public/**`, `/vault/**`, `/.vfs/trash/**` and the last two combined. Of 460 grep and search calls per engine, all 368 single-side calls succeeded and all 92 mixed calls returned `vfs.invalid`. Each verb returned 10 live and eight trash hits for the system authority, seven and seven for the named caller, counting default and trash requests only. Three additional point reads tested the hidden anchor. Every valid search carried the ordinary unavailable-vector record.

**EXECUTED** · Each field comparison used the complete result from the same caller, verb and scope at the preceding state. The records retain changed top-level field names and selected values. The live assertions also check previews, matched lines, scores and identity. Offline `check` verifies the expected path sets, level, flags, stamp, mapping and chunk counts, key field changes and refusal counts. Replay compares all retained observations except engine name across the two stores.

**READ** · Start at the checkout root with the locked environment and `READS_URL` pointing at an empty disposable PostgreSQL database with pgvector and schema creation rights. [The store helper](../reads/stores.py) creates a random schema and temporary SQLite file. No SQLite instrumentation is needed.

```bash
set -eu
d=agents/2026-12-12-reference-scale
export PYTHONPATH=.:"$d/reads"
timeout 180 uv run --no-sync python "$d/side/membership.py"
timeout 20 uv run --no-sync python "$d/side/membership.py" --check
```

**INFERRED** · A correct hit list can still expose a hidden change through the reported statistics.
