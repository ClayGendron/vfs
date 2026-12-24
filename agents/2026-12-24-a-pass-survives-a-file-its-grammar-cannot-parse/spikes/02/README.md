# The probes behind the spec's follow-up figures

These scripts produced the figures [the spec](../../spec.md) marks **follow-up**. They stand on the study's scripts in `spikes/01/`. They hold no corpus and no output. Everything they build and write goes to a directory named on the command line, `WORK` below.

## Setting up

`./prepare.sh WORK` copies the published crate `tree-sitter` 0.26.13 out of cargo's registry cache, applies `core.patch`, and builds the three probes. The crate must have been downloaded once, by any build of vfs. `OFFLINE=1` keeps cargo off the network. It takes about two minutes.

`./prepare.sh WORK2 saves-only` builds a core that counts the bytes a scanner saves and not those it loads. `./prepare.sh WORK3 no-lexer-fix` builds one without item 5 of the patch.

The ordinary corpus is a list of `grammar<TAB>path` lines made by `spikes/01/corpus.py`, called `CORPUS` below. The 41,329 files are not copied here. A list made from other checkouts gives other counts.

## The parts

- `core.patch`: the five changes to the core, as a diff against the published crate.
- `probe/`: one parse of any grammar, through vfs's own `chunk.rs`. `aligned` ends each block on a character, `hard` makes the read limit exact, `recover=` limits recoveries.
- `links/`: the link extractor and the import reader as they are on `dev`, with counts and no limits. `links.rs` and `imports.rs` are copies of the crate's files, with the call to the parser changed.
- `bounded/`: a prototype of `bounded.rs` with the counting allocator and the meter. All its grammars have the read limit of `markdown`.
- `final.py`: the spec's table of limits, which the other scripts read.

## Which script gives which figure

| Figure in the spec | Command |
|---|---|
| 5 of 41,329 files stop, and the margins (decision 1) | `WORK/probe/target/release/grammar-probe many chunk=1024 aligned < CORPUS > A`, then `python3 margins.py A` |
| 56 of 1,225 YAML files cut differently, and none with aligned blocks (decision 3) | `grammar-probe many`, with nothing, `chunk=1024`, and `chunk=1024 aligned`, over the corpus's YAML lines, then `python3 ../01/compare.py` on two of the outputs |
| Rust's 35 seconds and 1.7, and its recoveries (decision 1) | `python3 single.py WORK rust-study rust-final` |
| XML's 8 seconds, counting saves alone, and 1 second (decision 1) | `python3 single.py WORK2 xml-study`, `python3 single.py WORK xml-final` |
| reStructuredText's 11 seconds and under 1 (decision 1) | `python3 single.py WORK rst-general rst-final` |
| 151,628 reads against 32,768 (decision 3) | `python3 single.py WORK svelte-reads-at-the-callback svelte-reads-exact` |
| The three scanner bodies end cleanly (decision 4) | `python3 single.py WORK yaml-scanner python-scanner ruby-scanner` |
| The segmentation fault without item 5 (decision 4) | `python3 bodies.py WORK ANY.py`, then `WORK3/bounded/target/release/boundprobe par < WORK/broken.tsv`; it exits with 139, and `WORK`'s own with 0 |
| What a source distribution carries and resolves (decision 5) | `./sdist.sh WORK`; it needs `uvx` and maturin 1.17.0 |
| 40 parallel parses equal to single ones (decision 6) | `WORK/bounded/target/release/boundprobe par < WORK/parallel.tsv`, after `bodies.py` |
| 391 MB in one step (decision 6) | `python3 single.py WORK swift-heap` |
| 17,297 parses in one document (decision 7) | `WORK/links/target/release/linkprobe` over the corpus's Markdown lines, then `python3 links_table.py` |
| No ordinary document stops, and its references are equal in number (decisions 7 and 11) | the same lines through `boundprobe links`; column 2 against column 10 of the line above |
| 1,486 sets of cells, none stopped (decision 7) | `python3 notebooks.py WORK ROOT..`, then `boundprobe cells < WORK/notebooks.tsv` |
| The cost of counting (Cost) | `boundprobe cost` over the first 900 of the corpus's lines of one grammar |
| 2,464 hostile parses (Cost, decision 2) | `python3 census.py WORK`; about seven minutes |
| A stored body that is not UTF-8 (Out) | `not_utf8.py`, with the Python of an environment that holds vfs |

`boundprobe links < WORK/links.tsv` also runs the link extractor over 36 hostile Markdown bodies. None aborts.

## What will differ

Counts repeat exactly on one machine. Times follow the load, and those in the spec were taken on a shared four-core machine. The microseconds of one recovery are a parse's time divided by its recoveries, taken by hand. Notebooks are whatever the roots hold.

A body in the census may take 4 GB and 40 seconds before it is ended. Each runs in a process of its own.
