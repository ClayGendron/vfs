# A shell line whose write is unavailable prints a word of its own

A draft, written on 2026-12-03 from the review of [the in-doubt commit spec](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md), whose decision 27 and choice 5 leave the shell's table of host errors as it is and name a row for the `unavailable` family as a spec of its own. The facts were read on `dev` at `bd9bc4d1`; what a line prints today was run on 2026-11-25 for that spec. It is not reviewed, and nothing is built. It serves no roadmap story, and no unit of [the unit map](../2026-11-25-the-backlog-converted/units.md) carries the row. It waits on nothing: the family's kinds exist on `dev`, and the in-doubt child joins them when that spec lands.

## The outcome wanted

A shell line whose write fails because a resource or the mount's backend is unavailable, or whose commit is in doubt, prints a word that says so, in bash's words, and not `Invalid argument`. The line's status and the fact it keeps on its result stay as they are. The same row serves a read or a listing refused by the family.

## Builds on

- [The in-doubt commit spec](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md), amended after its review and not built. Its decision 27 pins that a line whose write is in doubt keeps the fact, with `retryable=False` and class `refresh`, and prints `Invalid argument` with status 1 (its test 25). This spec changes the printed word and nothing that test counts but the text on standard error.
- Two units that add a row each to the same table, written and not built: [160-1](../2026-11-25-a-cross-mount-file-copy-is-a-read-on-one-mount-and-a-write-on-the-other/spec.md) adds `cross_mount` as `CrossDevice`, and [167-8](../2026-11-25-the-shell-resolves-trav-explains-unavailable-programs-and-reports-a-busy-mount/spec.md) adds `busy` as `Busy`, its decision 6. Each adds a variant to `HostError` and a name to both codecs, and a round-trip test over every variant. This spec takes the same path.
- Two specs that meet the same missing row and leave it here: [167-5](../2026-11-25-a-pipeline-runs-gated-verbs-through-cli-with-the-minimal-programs/spec.md), for an `ls` page refused by the family (its Out), and [the body-hash spec](../2026-11-25-a-read-refuses-a-body-that-fails-its-recorded-hash/spec.md), for a `cat` refused as `vfs.unavailable.integrity` (its Out).

## The problem

- **The table has no row for the family.** A refused verb is read through `_HOST_ERROR.get(fact.kind, "invalid")` (`src/vfs/shell/host.py:505`), and the table holds `not_found`, `exists`, `not_empty`, the three kinds read as `permission_denied`, and `unsupported` (`host.py:94-102`). Read.
- **So every kind of the family prints `Invalid argument`.** `HostError::Invalid` is the text `Invalid argument` (`crates/vfs-shell/src/machine/mod.rs:254`), which is `EINVAL`, a caller's mistake. With the write behind `echo x > /f.md` failed as `vfs.unavailable`, the line printed `bash: line 1: /f.md: Invalid argument` on standard error, and `$?` was 1; `echo x >> /f.md` answered the same (EXECUTED on 2026-11-25 for the in-doubt spec, by a probe whose script was not kept, in-memory root, a named caller). A read refused as `vfs.unavailable` or `vfs.unavailable.integrity` prints `cat: /f.md: Invalid argument` (the body-hash spec, its Out, EXECUTED on 2026-11-25).
- **The fact is kept, the word misleads.** The host keeps a refused verb's first error on the line's result as evidence (`host.py:496-501`), with its kind, `retryable` and retry class. A program reading the line's result can tell. A program or an agent reading the line's text is told it passed a bad argument, and is not told that the store or its backend failed, or that a write may have landed.
- **The kinds name their errno.** The comments of the family name `EIO / ECONNREFUSED / ENOSPC` for `vfs.unavailable`, `ENOTCONN / ESHUTDOWN` for `vfs.unavailable.backend` and `EIO` for `vfs.unavailable.schema` (`src/vfs/results/kinds.py:97-99`). bash prints `Input/output error` for `EIO` and `Transport endpoint is not connected` for `ENOTCONN` in the C locale. Read.
- **A word is a wire name on two codecs.** `HostError` has eight variants (`mod.rs:233-242`) and their texts (`:244-257`). The WebAssembly codec reads and writes the names (`crates/vfs-shell-wasm/src/wire.rs:159-166`, `:691-698`), and the native binding reads them (`crates/vfs-core/src/shell_binding.rs:616-623`). Read.
- **The table is read by exact kind.** A child of the family not in the table, `vfs.unavailable.integrity` or `vfs.unavailable.in_doubt`, falls to the default, whatever its parent's row is. `kind_family` resolves a child to its nearest known parent (`kinds.py:316-331`). Read.

## Decisions to make

1. **Which word each kind prints.** One word for the whole family, `Input/output error`, or a word per child: `Transport endpoint is not connected` for `backend`, `Input/output error` for the rest, `in_doubt` included.
2. **Whether the table is read by family.** Reading `_HOST_ERROR` through `kind_family` serves every child, named or not, by its parent's row. Reading by exact kind needs a row for each child as it lands.
3. **Whether the line says that a write may have landed.** bash has no errno for "in doubt". The word can be the family's, with the kept fact the only carrier of the doubt, or a line on standard error can name it in vfs's own words beside bash's.
4. **The status.** bash's status for a failed redirect or a failed program is 1 whatever the errno. Whether any kind of the family changes a status, or whether `set -e` of unit 167-8 treats it differently, is open.
5. **The variants and their wire names.** One variant, `Io`, or two, `Io` and `NotConnected`, added to `HostError` and to both codecs, as units 160-1 and 167-8 add theirs.

## Tests

Not decided. Each would count words and states, never time: for each kind of the family, staged by a replaced verb on the in-memory root as a named caller, the line `echo x > /f.md; echo $?` prints the chosen word on standard error and `1`, and `result.errors` holds one fact of that kind as a warning; `cat /f.md` and an `ls` page refused by the family print the same word; a child not in the table prints its parent's word if decision 2 reads by family; each new variant reads back as itself on both codecs.

## Scope

In: `_HOST_ERROR` and `_refusal` in `src/vfs/shell/host.py`, `HostError` in `crates/vfs-shell/src/machine/mod.rs`, and the two codecs, `crates/vfs-shell-wasm/src/wire.rs` and `crates/vfs-core/src/shell_binding.rs`. Out: the fact a line keeps, its kind, `retryable` and retry class, which do not change; the MCP adapter and the guest's errno, which are the units of specs 171 and 172.

## Not checked

- The texts of `EIO` and `ENOTCONN` are taken from the C library's C locale as known, not run through bash in this tree.
- What a line prints for a kind of the family other than `vfs.unavailable` and `vfs.unavailable.integrity` was not run; the default is read from `host.py:505`.
- How the three units that add variants, 160-1, 167-8 and this one, order their edits of the same enum and codecs was not read.

## One line

A shell line whose verb is refused by the `unavailable` family prints `Invalid argument`, a caller's mistake, and which bash word it should print, and whether the table is read by family, is not yet decided.
