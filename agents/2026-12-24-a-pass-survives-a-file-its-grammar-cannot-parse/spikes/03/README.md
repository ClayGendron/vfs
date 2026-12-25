# Recursion that ends the process: the core and the grammars' scanners

This directory holds what was established after the spec review about parses that overflow the thread's stack. The work stopped when grammar parsing was ruled into a worker process, so `core.patch` here is evidence and not a design to build. The in-process spec was not changed to match it.

Each claim is marked. READ means the source was read, EXECUTED means it was run for this directory, REVIEW means the spec review ran it and it was not run again here, and INFERRED means neither. The core is tree-sitter 0.26.13. Every hostile parse ran in a child with a deadline, 4 GB of address space and a 2 MiB stack, the size rayon gives a worker.

## What was found

There are two sources of stack overflow, not one. The first is in the core and the review found it. The second is in the external scanners of five grammars, and neither the study, the first draft nor the review had it.

A limit counted at the parser's callback cannot stop the second kind. The overflow happens inside one call of the scanner, and no callback runs during that call (READ). The OCaml scanner overflowed on 60,000 bytes, and at 20,000 bytes the same parse had made no callback and 21 reads (EXECUTED).

## Which functions recurse

`recursion.py` draws a rough call graph and names every function that can reach itself. It matches names in text, so it can miss a call through a pointer and can name a function falsely.

- `stack_node_release`, `src/stack.c`: recurses once for each node of the parse stack (READ). It is finding H1.
- `stack_node_add_link`, `src/stack.c`: recurses while two stack nodes that are being merged can themselves be merged (READ). No body was found that drives it deep; see below.
- `ts_subtree_release`, `src/subtree.c`: does not recurse; it keeps a list of its own in the pool (READ). The call graph names no function on the path that deletes or balances a tree (EXECUTED).
- `ts_node_child_with_descendant`, `ts_node_child_by_field_id` and `ts_subtree_has_trailing_empty_descendant`, `src/node.c`: recurse (READ). A search of `chunk.rs`, `links.rs` and `imports.rs` found no call to the node functions for a sibling, a parent, a descendant or a child by field; they walk with a cursor (EXECUTED).
- The query parser and the debug printers of the core recurse, and vfs calls neither (READ).
- `chunk.rs`, `links.rs` and `imports.rs`: the call graph names only `language` in `chunk.rs`, which is taken to be a match on the name of a grammar's own function (INFERRED).
- Scanners that recurse once for each level of nesting (READ): `scan_comment` in OCaml, `scan_block_comment` in F# and in Elm, `scan_nested_delimiters` in Perl, and `scan_javascript_balanced_brace` with `scan_javascript_template_string` in Svelte.
- `scan` in the Markdown block grammar calls itself once after a line break to look ahead, and no further: the inner call is told that no line ending is valid, which is the condition for the call (READ).

## The core's release of the parse stack

The body is `{a:` repeated, as JavaScript, TypeScript or TSX. At 65,700 bytes it ends the process on a 2 MiB stack, inside every limit the spec sets; at 64,800 bytes it parses (REVIEW). Go, Java and Zig bodies overflow from 120 KB when no limit applies (REVIEW). A release written as a loop removes all of them (REVIEW). `core.patch` holds that loop. The bodies were not run again on the core built here.

## The scanners

`scanner_recursion.py` ran each body on the review's core, which already has the loop, with no limit set (EXECUTED). Sizes tried were 20,000, 60,000, 120,000, 300,000 and 2,000,000 bytes, and a grammar was left at its first overflow.

| Grammar | Body | Largest size that did not overflow | Overflowed at |
|---|---|---|---|
| OCaml | `(*` repeated after one line | 20,000 | 60,000 |
| Perl | `$x = qq(` or `x = q`, then `(` repeated | 60,000 | 120,000 |
| Elm | `{-` repeated after one line | 120,000 | 300,000 |
| Svelte | `{#if ` then `` `${ `` repeated | 20,000 | 300,000 |
| F# | `(*` repeated after one line | 300,000 | 2,000,000 |

Svelte at 60,000 and 120,000 bytes passed the 20-second deadline instead. At 20,000 bytes it made 631,921 reads and took 4.1 seconds.

That the overflow is in the scanner's recursion is READ from the source and supported by the next result, not taken from a stack trace. That the bodies overflow the unpatched core too is INFERRED, since the core's changes do not touch a scanner. They were not run under the spec's limits; OCaml, F# and Elm made no callback and few reads at the sizes that parsed, so no limit is expected to stop them (INFERRED).

`core.patch` tries one answer. The core notes the address of a local when it calls a scanner, and once an advance finds more than 256 KB of stack used it tells the scanner that the text has ended and stops the parse. With it, none of the thirty cells ended the process, on the same sizes with no other limit (EXECUTED). It is a check at each advance and not a proof: a scanner that recursed without advancing would pass it (INFERRED). It was not reviewed, not run on Windows or macOS, and its cost was not measured.

## The merge of two stack nodes

`measure.patch` goes on top of `core.patch` and prints, at exit, the deepest recursion of `stack_node_add_link` and the most stack a scanner used.

Over 41,329 ordinary files the deepest merge was 80 calls, and the most stack a scanner used was 6,308 bytes (EXECUTED). Over the 1,848 hostile cells that finished, the deepest merge was 6 calls (EXECUTED). No body was written specially to drive the merge deep, and the bytes one of its calls takes were not measured. That no body reaches a dangerous depth is therefore not established.

## What was rerun with the changed limits

The limits in `final.py` are the ones the review's findings lead to: no limit on callbacks in error, a floor of 1 MB on scanner bytes, and reads checked at the callback. The core was `core.patch` with `measure.patch`.

The ordinary corpus, 41,329 files, was parsed with no limit set. No file was cut differently and no callback count changed against the earlier core (EXECUTED). Judged afterwards by `margins.py`, five files pass a limit, all by reads: four Julia and one F#. The smallest margins of the others are 1.9 for callbacks, 1.9 for heap, 2.1 for recoveries, 2.4 for reads and 2.6 for scanner bytes.

The hostile census finished at three of its four sizes, 2 KB, 32 KB and 256,000 bytes: 1,848 cells, of which 1,617 parsed, 231 stopped, none died and none passed the deadline (EXECUTED). The slowest took 3.1 seconds, three at once. The most reads at a stop was 275,527, by Gleam, against a limit of 257,024. The census holds no body that nests a scanner deep, so it says nothing about the overflows above.

## Not finished

- The census at 2 MiB was stopped before it wrote a result.
- The H1 bodies were not run on this directory's core, and no parse here ran in a rayon worker.
- No body was built to drive `stack_node_add_link` deep.
- A limit on depth was not settled. A count of the parse stack's depth would not see a scanner's recursion, because the stack does not grow during one scan (INFERRED).
- The scanner bodies were not run on the unpatched core, in vfs itself, or under the limits.
- The scan of scanners covers the C sources of the grammars in the local registry, and Ruby and SCSS from git. The YAML grammar and generated parsers were left out.
- The nested Markdown bodies of the test suite, the row-for-row check of links and the notebook case were not rerun.
- The spec has none of the review's findings written into it, and the review file has no dispositions.
- No upstream draft was written for H1 or for the five scanners.

## Files

- `core.patch`: against the registry's crate. It is `../02/core.patch` without the change for a missing chunk in `src/lexer.c`, with the loop in `stack_node_release` and the check of a scanner's stack.
- `measure.patch`: the two counters, applied after `core.patch`.
- `recursion.py`: `recursion.py FILE..` names the functions that can call themselves.
- `scanner_recursion.py`: `scanner_recursion.py PROBE [OPTION..]`, run from a directory that holds an empty `rc/`.
- `final.py`, `census.py`, `margins.py`: the limits, the hostile census and the margins. They read `hostile.py` from `../01/`.

The probe is `../02/probe`, unchanged, built beside a `core/` directory that holds the patched crate, with `VFS_CHUNK_RS` set as `../02/prepare.sh` sets it. `../02/prepare.sh` itself applies `../02/core.patch` and not this one.
