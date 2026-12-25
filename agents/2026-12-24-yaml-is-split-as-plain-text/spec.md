# YAML is split as plain text

A draft, written on 2026-12-24. It is not reviewed, and nothing is built. It serves no roadmap story. It records a choice left open by [a pass survives a file its grammar cannot parse](../2026-12-24-a-pass-survives-a-file-its-grammar-cannot-parse/spec.md), which keeps YAML's grammar.

## The outcome wanted

A chunk of a YAML file starts and ends where a reader would cut it, and a search for what the file says finds the right chunk.

## Builds on

- The splitters and the map of extensions to grammars, built on `dev`: `src/vfs/models/chunking.py`.
- The generation law, built on `dev`: a raise of `CHUNK_GENERATION` makes stored chunks stale, and the next rebuild splits every file again.
- The ranking harness and its baselines, built on `dev`: `tests/ranking/` and `tests/fixtures/ranking/`.
- It waits for nothing. While a grammar is parsed in the host process, a small YAML file can end that process, and the worker of the spec above is what removes that. This draft is about quality alone.

## Terms

- **Plain splitter**: `split_with_line_ranges` (`chunking.py:230`), which cuts on blank lines, lines and spaces and reads no grammar.
- **Cut**: the place where one chunk ends and the next begins.

## What the code does today

- `.yaml` and `.yml` map to the grammar `yaml` (`chunking.py:149`), served by `tree-sitter-yaml` 0.7.2.
- A file of at most 2,048 bytes is one chunk and is never parsed (`chunking.py:301`).
- `STRUCTURE_FALLBACK_GRAMMARS` (`chunking.py:172`) lists the mapped names that take the plain splitter because no crate serves them.

## The facts

- EXECUTED, over 1,225 real YAML files, in [study 01](../2026-12-24-a-pass-survives-a-file-its-grammar-cannot-parse/studies/01-what-bounds-a-parse-and-what-contains-an-abort.md), section 7:

| | The grammar | The plain splitter |
|---|---|---|
| Cuts inside a line | 13.3% | 0.3% |
| Chunks that begin at a top-level key | 6.0% | 7.0% |

- So by both measures taken, the grammar gives no better cuts, and it breaks more lines.
- EXECUTED, `places.py` of [the grammar work's second spike](../2026-12-24-a-pass-survives-a-file-its-grammar-cannot-parse/spikes/05/README.md): in 2 of the 1,225 files the grammar ends its tree early, and the rest of the text is in no chunk today, 96% of one file. Both hold lines that are not YAML, a template's in one and HTML in the other. The worker's spec widens the last chunk over what is left, so the loss ends with it, and the cuts of such a file are then the plain splitter's.
- EXECUTED: a template line is enough. A 3,034-byte file whose first line is `{{- if .x }}`, as chart templates have, gives one span of 2 bytes. The worker's spec raises `CHUNK_GENERATION` to 3 for this, so every stored file is split again and the loss is mended there. It is no longer a reason for this change.
- Neither measure is a measure of search. No ranking was run on YAML under either splitter.
- READ: the scanner's fault, which ends the process at 254 levels of nesting, is reported upstream and not fixed in a release.

## The problem

A chunk that begins in the middle of a line shows a reader half a value, and its words are split from their key. It may also rank worse. That second part is a guess.

The cost of the change is known. It raises `CHUNK_GENERATION` once more, from the 3 the worker's spec sets, and the next rebuild splits every file of the corpus again, 10,000,000 at the reference deployment and about 4 hours on four lanes. Only YAML's chunks get new text, so only those are embedded again.

## Choices this leaves

- **Whether to change at all.** The evidence is of cuts and not of retrieval. A golden set of questions over YAML files, ranked under both splitters, would decide it.
- **Plain text, or a splitter that knows YAML's top level.** A cut at each line that starts in the first column with a key, and the plain splitter inside a section that is too long, needs no grammar. It was not built or measured.
- **Whether the grammar leaves the wheel.** If YAML takes the plain splitter, `tree-sitter-yaml` can leave `Cargo.toml` and `chunk.rs`, and `yaml` joins `STRUCTURE_FALLBACK_GRAMMARS`.
- **When.** A raise of the generation splits every file again whatever it is for. The worker's work raises it to 3 for a reason of its own. A choice made before that lands shares its one split; a choice made after it pays for another.

## Tests

- `tests/ranking/`: a YAML corpus with its questions, and nDCG@10 under both splitters, recorded as the other baselines are. This comes first, since it decides the rest.
- `tests/models/test_chunking.py`: a `.yaml` and a `.yml` file over one chunk give the chosen splitter's chunks, and no cut falls inside a line that is shorter than a chunk.
- The stamp test reads the new generation, and `tests/models/fixtures/chunking/expected.json` is regenerated and changes where YAML's cuts do.

## Not checked

- Retrieval, under any splitter.
- How many templated YAML files an enterprise holds. Each may be a file whose tree ends early.
- Whether the 1,225 files are like the YAML of an enterprise's share. They came from the checkouts of open-source projects.
- The other data grammars, `json` and `toml`, by the same two measures.

## One line

The YAML grammar cuts lines in half more often than the plain splitter does and begins fewer chunks at a key, and whether a search is worse for it is not yet known.
