# Each verb answers with a type of its own on one envelope, and the one result type is retired

A draft, written on 2026-12-06. It is not reviewed, and nothing is built. Checked against `dev` at `e975f5cf`. It serves no roadmap story by number; it states the shape of what a verb returns, which was decided on 2026-12-06. It replaces `Result`, `Observation`, `Match` and `LineResult`, all built on `dev`, and `ExecResult`, built on the branch of pull request 111.

## The outcome wanted

A caller reads from the type what a verb found, and no field means two things:

```python
hits = await fs.search("refund policy", paths=("/docs",))      # Rows[SearchHit]
hits[0].score, hits[0].regions[0].preview

lines = await fs.grep("30 days", paths=hits.paths)             # Rows[GrepHit]
lines[0].lines[0].number, lines[0].lines[0].content

graph = await fs.traverse("inbound", paths=hits.paths[:5])     # Graph
graph.nodes[1].depth, graph.edges[0].source, graph.edges[0].target

ran = await fs.cli("grep -rn refund /docs | head -3")          # Run
ran.stdout, ran.exit_code

if not lines.success: ...        # the call failed
if not len(lines): ...           # the call found nothing
```

One step hands the next its paths, with `paths=`. A step's answer is never changed by an earlier step's answer. `bool()` of an answer raises, so a test of an answer says which of the two questions it asks.

## Builds on

- **The result envelope, built on `dev`.** `Result` holds `ops`, `observations`, `errors` and `next_after`, derives `success` from its errors, rebases across a mount, merges branches, and crosses a wire as a payload (`src/vfs/results/envelope.py:127`).
- **The verbs' roots, built on `dev`.** `glob`, `grep` and `search` take `paths`, and a root that is a file is that file (`src/vfs/base.py:1443`, `:1565`).
- **Waits for the open pull requests that touch the same files.** Pull request 111 adds `ExecResult` and renames `run` to `exec`. Pull requests 114 and 118 store a keyed call's answer as a payload and read it back. Pull requests 112, 115 and 117 change `base.py` and the shell. This work is built on `dev` after they land.
- **Beside [the list of paths](../2026-12-06-a-finding-program-reads-a-list-of-paths-when-told-to/spec.md), in either order.** That spec is the same hand-off in the shell: paths cross between steps, and rows do not.

## Terms

- **Answer**: the value a verb returns.
- **Envelope**: what every answer holds whatever the verb: the verbs that made it, its errors, and the verdict derived from them.
- **Row**: one entry of the file system as an answer names it, with the stored facts that were fetched.
- **Hit**: a row with what a search found in it.
- **Hand-off**: one step's paths given to the next step as its `paths=`.

## What the code does today

Each of these was run on 2026-12-06 against the branch of pull request 111, which holds `dev`'s results unchanged, unless it says READ. The store held `/d/a.md`, `/d/b.md` and one edge between them.

- **One row type has 27 optional fields, and every verb fills the same twelve and a few of its own.** `Observation` (`src/vfs/models/entry.py:421`, fields at `:461` to `:493`). A row of `glob`, `stat`, `ls` and `read` carried `path`, `kind`, `content_hash`, `mime_type`, `size_bytes`, `source`, `render_status`, `version`, `vid`, `created_at`, `updated_at` and `deleted_at`; `read` added `content`; `grep` added `matches`; `search` added `matches` and `score`; a node of `traverse` added `depth`; a row of `write` added `status`.
- **`matches` means two things.** For `grep` a match is a line and its text. For `search` it is a ranked region with a preview and no text (`Match`, `src/vfs/models/entry.py:372`). `search(...) & grep(...)` over one file returned the search's region alone: the line `grep` found was gone, with no error.
- **`score` means two things.** `grep(..., output_mode="count")` returned each file's count of matching lines as `score=1.0`, and `matches=None` (`src/vfs/pattern_matching/grep.py:93`).
- **`traverse` returns nodes and edges in one list.** Three rows came back: `/d/a.md` at depth 0, `/d/b.md` at depth 1, and an edge row whose `path` is `/d/a.md` again with `edge_type` and `edge_target`. `result.paths` was `('/d/a.md', '/d/b.md', '/d/a.md')`. The renderer tells them apart by whether `edge_target` is set (`src/vfs/results/render.py:666`).
- **An answer that is not rows is carried three ways.** `cli` returns `LineResult`, a subclass with `stdout`, `stderr` and `exit_code` (`src/vfs/shell/host.py:156`); its `len` was 0 with two lines on `stdout`. `exec` returns `ExecResult`, a second subclass with the same three fields. `grants` returned a plain `Result` of length 0 with the rows in an untyped extra field, `grants`; `add_member` uses `members`, and `set_posture` adds `relabel` (`src/vfs/storage/backends/database/rights.py:1110`, `:1190`; `backend.py:1386`). READ for the last two.
- **Truth is success, and length is rows.** An empty `glob` was true with length 0. A `read` of a missing path was false with length 0. A `cli` line whose `grep` found nothing was true with exit status 1 (`__bool__`, `src/vfs/results/envelope.py:263`).
- **Rows are also an input.** `read`, `stat`, `ls`, `edit`, `delete`, `restore`, `glob`, `grep`, `search` and `traverse` take `observations=` (`src/vfs/base.py:834` to `:1747`). For `glob` and `grep` the rows are filtered in hand with no index (`src/vfs/chain.py:1`), and each row is served as held: `grep("30 days", observations=search_rows)` returned the row with the search's `score` beside `grep`'s lines.
- **The sizes.** `Result(` is written 207 times under `src/` and 392 under `tests/`; `.observations` 93 and 1,113; 49 source files and 108 test files of 222 name `Result`. Rows are built in about fifteen functions (`observe`, `src/vfs/storage/backends/database/reads.py:283`, and its kin in `grep.py`, `search.py`, `traverse.py`, `edges.py`, `trash.py`, `serialized.py`, `listing.py`). `to_payload` and `from_payload` are called by no module under `src/` on `dev`. READ.

## The problem

The one type was shaped so that rows could flow from any verb into any other and accumulate. They do not flow that way: in the shell a step hands on text, and it was decided on 2026-12-06 that the text is paths. What the shape costs is what the list above shows. A caller cannot read from the type what a verb found. Two fields carry two meanings each, and the algebra that joins two answers drops one of them without a word. A graph's nodes and edges share a list and a `path`. A program's output has a length of 0. Three answers that are not rows are carried three ways, two of them untyped. And `if result:` reads as "found something" and means "did not fail", which a walrus check in `write` already got wrong once.

Each of these is a wrong answer that looks right, and the reader is most often a model that sees only the value.

## Decisions

1. **The one type is split.** Decided 2026-12-06. Every answer is an `Outcome` or a subclass of it, and each verb names its own. `Result`, `Observation`, `Match`, `LineResult` and `ExecResult` are removed, not kept as aliases. Precedent: `subprocess.CompletedProcess` is its own type and no sequence; a graph library keeps nodes and edges apart; a search engine's hit carries its own highlight type.
2. **`Outcome` is the envelope.** It holds `ops: tuple[str, ...]` and `errors: list[ResultError]`, and derives `success`, `op`, `failures`, `warnings` and `error_message` as `Result` does. It keeps `with_mount`, `without_mount`, `merge`, `merge_branches`, `to_payload`, `from_payload`, `to_json` and `to_str`, each defined for the answer's own fields. It lives in `src/vfs/results/envelope.py`. It stays open (`extra="allow"`) so a hop passes on a field it predates, and no verb of vfs carries its answer in an extra.
3. **`Rows[R]` is an answer of rows.** `Rows[R](Outcome)` holds `rows: tuple[R, ...]` and `next_after: Path | None`. It has `paths`, `first()`, `one()`, `len`, iteration, indexing and `in` by path. `R` is bound to `Row`, a protocol of `path`, `with_mount` and `without_mount`.
4. **`EntryRow` is an entry and the stored facts that were fetched.** It holds `path`, `kind`, `content`, `data`, `source`, `render_status`, `content_hash`, `mime_type`, `size_bytes`, `version`, `vid`, `created_at`, `updated_at`, `deleted_at`, `range_start`, `range_length` and the `populated` mask, each as `Observation` holds it. `read`, `stat`, `ls`, `tree` and `glob` return `Rows[EntryRow]`. It lives in `src/vfs/models/entry.py`. Reason: the twelve facts every verb fills today are one thing, and `columns=` already chooses among them for all five verbs.
5. **A hit is an entry row with what was found.** `GrepHit(EntryRow)` adds `lines: tuple[GrepLine, ...] | None` and `count: int | None`: `lines` in the mode `lines`, `count` in the mode `count`, neither in the mode `files`. `GrepLine` holds `number`, the matching line; `start` and `end`, the bounds of the line with its context; and `content`, the text of those lines. `SearchHit(EntryRow)` adds `score: float` and `regions: tuple[SearchRegion, ...]`. `SearchRegion` holds `start`, `end`, `score`, `preview`, `preview_start` and `preview_end`. `grep` returns `Rows[GrepHit]` and `search` returns `Rows[SearchHit]`. The matcher's own `GrepHit` (`src/vfs/pattern_matching/grep.py:93`) is renamed `FileMatch`.
6. **A change is an entry row with what was done.** `Change(EntryRow)` adds `status`, one of `created`, `updated`, `unchanged`, `deleted` and `destroyed`. `write`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `move` and `copy` return `Rows[Change]`. `mkedge` and `rmedge` return `Rows[EdgeChange]`; `EdgeChange` holds `source`, `type`, `target` and `status`, and its `path` is its `source`.
7. **`Graph` is nodes and edges, apart.** `Graph(Outcome)` holds `nodes: tuple[Node, ...]` and `edges: tuple[EdgeRow, ...]`. `Node(EntryRow)` adds `depth`, `in_degree` and `out_degree`. `EdgeRow` holds `source`, `type`, `target`, `weight` and `distance`. `Graph.paths` is the nodes' paths, each once. `traverse` returns `Graph`. A merge joins nodes by path and edges by their three names.
8. **`Run` is what a program returned.** `Run(Outcome)` holds `stdout: str`, `stderr: str` and `exit_code: int`, 0 to 255. `cli` and `exec` return it. It has no rows and no length. It lives in `src/vfs/results/execution.py`.
9. **`Grants` is the rows of the rights verbs.** `Grants(Outcome)` holds `grants: tuple[Grant, ...]`, `members: tuple[Membership, ...]` and `relabel`, each typed with the fields the dictionaries hold today. `grant`, `revoke`, `grants`, `set_posture`, `add_member` and `remove_member` return it.
10. **`bool()` of an answer raises.** Decided 2026-12-06. `Outcome.__bool__` raises `TypeError`: `the truth of an answer is ambiguous: use .success for whether the call failed, or len() for whether it found anything`. Precedent: a pandas frame and a numpy array raise for the same reason. Every `if result:` under `src/` and `tests/` becomes `.success` or `is not None`.
11. **A step hands the next its paths.** Decided 2026-12-06. `observations=` is removed from every verb. `read`, `stat`, `ls`, `edit`, `delete` and `restore` take `paths=` for more than one entry, beside `path`. `glob`, `grep` and `search` already take `paths`. `traverse` takes `paths=` for more than one start, beside `path`. The chained filters of `src/vfs/chain.py`, which answer `glob` and `grep` over rows in hand, are removed; `judge_in_hand` stays for the router's root probe. Reason: a row handed back made the next answer depend on what an earlier step fetched, which is how one `matches` overwrote another; a path carries nothing but the name.
12. **The algebra and the enrichment methods are removed.** `&`, `|`, `-`, `sort`, `top`, `filter` and `kinds` leave the public type. `merge` and `merge_branches` stay, for the router, and join answers of one type only. Reason: `rows` is a tuple and `paths` is a tuple, so Python's own comprehensions and sets say "both", "either" and "not" with nothing hidden; the mask merge that `&` runs is what dropped a line.
13. **One table names each verb's answer.** `ANSWERS: dict[Op, type[Outcome]]` in `src/vfs/results/__init__.py`. A refusal is built by `refused(op, *errors)`, which returns an empty answer of the verb's type; the 207 sites that write `Result(ops=(op,), errors=[...])` call it. `from_payload` of a stored or wired answer is `ANSWERS[op].from_payload`. A router helper that serves several verbs takes the answer's type as an argument and returns it, so every public verb's signature states its type and `ty` checks it.
14. **The storage protocol states the same types.** Each method of `src/vfs/storage/protocol.py` returns its verb's answer. The functions that build rows build the row of their verb. Nothing converts one answer into another at a boundary. Reason: a view at the public edge would leave two vocabularies, the old inside and the new outside, and a storage author would meet the old.
15. **Each answer renders itself.** `to_str` is defined on each answer type and calls the arrangement `render_result` picks by `op` today (`src/vfs/results/render.py:60`). `projection=` stays on `Rows`.
16. **The wire keeps one rule.** A payload is the answer's fields as JSON with the derived `success`, as today. `Outcome.from_payload` stays lenient and never raises: a malformed row is quarantined as a warning, a malformed error as an error. A payload written before the split, with `observations`, is read as a hopeless payload and says so; no reader for the old shape is kept, since nothing is released.

## How it lands

Five pull requests, each green at its end, in this order. Each is reviewed on its own.

1. **`Outcome`, `Run` and truth.** `Outcome` is drawn out of `Result`; `Result` stays as its subclass for the rows. `Run` replaces `LineResult` and `ExecResult`. `bool()` raises. Decisions 2, 8 and 10.
2. **`Graph` and `Grants`.** Decisions 7 and 9. The traverse renderer and the shell's `traverse` and `grants` programs read the new fields.
3. **`Rows` by name.** `Result` becomes `Rows`, `observations` becomes `rows`, a tuple, with `Observation` still the row. `ANSWERS` and `refused` arrive. Decisions 3 and 13. This is the wide and mechanical one.
4. **Paths in, rows out.** `observations=` is replaced by `paths=`, the chained filters and the algebra go. Decisions 11 and 12.
5. **The typed rows.** `EntryRow`, `GrepHit`, `SearchHit`, `Change`, `EdgeChange`; `Observation` and `Match` are removed; the storage protocol states its types. Decisions 4, 5, 6, 14, 15 and 16.

## Cost

- **Per verb call.** No statement is added or removed. A row is validated once, as today. A typed row holds fewer fields than `Observation` does, so no answer grows.
- **A hand-off by paths asks the storage again.** A chained `grep` over rows in hand read no index; `grep` with `paths=` naming files is one call. Measured for [the list of paths](../2026-12-06-a-finding-program-reads-a-list-of-paths-when-told-to/spec.md): 15, 15, 15 and 16 statements for 1, 10, 100 and 400 file roots. A caller that held 400 bodies and filtered them in memory now pays one indexed call, and no call per row.
- **`search` over more than 5,000 handed paths** is scored the wide way; [its own short spec](../2026-12-06-a-list-of-paths-handed-to-search-is-scored-exactly-at-any-length/spec.md) states that.
- **No lock.** Nothing here changes a statement.
- **The change itself.** About 600 constructions and 1,200 reads of the old fields, most under `tests/`. The third landing carries most of them and changes no behaviour.

## Left as it is

- **`ResultError`, the error kinds and the retry classes.**
- **`ops`.** A front such as `cli` still names the call it made beside the verb.
- **The verbs' other arguments,** and every statement a storage issues.
- **What the shell's programs print.** They read the new fields and print the same lines.
- **`Entry`, `Edge` and the batch inputs of the writes** (`entries=`, `edits=`, `moves=`, `copies=`, `edges=`).

## Tests

Each is written first and seen failing. Names are by landing.

- `tests/results/test_outcome.py::test_bool_of_an_answer_raises_and_names_success_and_len`, over one answer of every type.
- `tests/results/test_outcome.py::test_run_has_no_length_and_no_rows`; `tests/shell/test_host.py::test_cli_and_exec_answer_with_one_type`.
- `tests/results/test_graph.py::test_nodes_and_edges_are_apart_and_paths_names_each_node_once`; `::test_a_merge_joins_nodes_by_path_and_edges_by_their_names`; `::test_a_graph_rebases_nodes_and_both_ends_of_an_edge`.
- `tests/results/test_grants.py::test_the_rights_verbs_answer_typed_rows_and_no_extra`, a table over the six verbs.
- `tests/results/test_answers.py::test_every_verb_has_one_answer_type`: `ANSWERS` covers `ALL_OPS` and the fronts; `::test_a_refusal_of_a_verb_is_an_empty_answer_of_its_type`, over every verb, through the router with a bad argument.
- `tests/results/test_answers.py::test_each_public_verb_declares_its_answer`: the return annotation of each method of the file system and of the storage protocol is `ANSWERS[op]`.
- `tests/results/test_rows.py::test_grep_lines_and_search_regions_are_different_fields`; `::test_a_count_is_a_count_and_never_a_score`.
- `tests/results/test_rows.py::test_a_payload_round_trips_for_every_answer_type`; `::test_a_payload_of_the_old_shape_is_refused_loudly`.
- `tests/routing/test_paths_in.py::test_no_verb_takes_rows`: no parameter named `observations` on any verb; `::test_a_batch_read_by_paths_is_what_the_batch_by_rows_was`, for `read`, `stat`, `ls`, `edit`, `delete` and `restore`, on every storage of the conformance suite.
- `tests/routing/test_paths_in.py::test_a_hand_off_is_one_call_and_changes_no_row`: `grep(paths=search.paths)` returns `GrepHit` rows with no score, in one storage call.
- The conformance suite, the render tests and the shell corpus pass unchanged in what they assert, with the new field names.
- `tests/lint/`: no `Result(`, `Observation(` or `.observations` under `src/` after the last landing.

## Scope

In: `src/vfs/results/`, `src/vfs/models/entry.py`, `src/vfs/base.py`, `src/vfs/params.py`, `src/vfs/chain.py`, `src/vfs/storage/`, `src/vfs/shell/`, `src/vfs/sync.py`, `src/vfs/session.py`, `src/vfs/__init__.py`, every test that names the old types, and the pages below.

Out:

- **A shell option that prints a row's fields** (`--score`, `--depth`, `--json`). It follows the last landing and has no spec.
- **Rank fusion of two queries.**
- **Any change to what a verb finds.**

## What the docs must say

- `documentation/reference/python-api/results.md`: the envelope, each answer type and each row type, with the table of which verb returns which; that `bool()` raises and what to write instead.
- `documentation/reference/python-api/operations.md` and `entry.md`: each verb's return type; `paths=` in place of `observations=`.
- `documentation/reference/glossary.md` and `glossary.json`: answer, envelope, row, hit; `observation` removed.
- `README.md` and `documentation/get-started.md`: the first examples read `.rows`.
- A new how-to page, `documentation/how-to/hand-one-search-to-the-next.md`: the Python twin of the shell's steps.
- The docstrings of every public verb, which are the pages' content.

## Earlier decisions this reverses

- **Rows are the standard input when operations chain** (the docstring of `src/vfs/results/envelope.py`, and [search applies its file filters to rows in hand](../2026-11-17-search-applies-its-file-filters-to-rows-in-hand/spec.md)). Paths are. A directory handed as a row was that directory alone; handed as a path it is a root, and everything beneath it is looked at.
- **Truth is success** (`src/vfs/results/envelope.py:263`). Truth raises.
- **The set algebra with its mask merge is public.** It is the router's alone.
- **`ExecResult` of pull request 111** becomes `Run`.

## Not checked

- The fields of a grant, a membership and `relabel` were read at three sites and not listed in full.
- Whether any caller under `src/` relies on a row handed in carrying more than its path: a version, a vid or a body. `edit`, `delete` and `restore` over rows were not read.
- Whether pydantic's generic models give `Rows[GrepHit]` validation and a `ty`-clean signature without a named subclass for each; if not, each gets a named subclass and the names of decision 3 hold.
- The stored answers of pull request 118 were not read against decision 16.
- The counts under "The sizes" are of text matches, and count some lines twice.
- The docs app's export of the public API was not run against generic types.

## Choices to confirm

- **Typed through the storage protocol, not a view at the public edge.** Side taken: typed through. The other side keeps `Observation` inside and converts in `base.py`; it is about a third of the change and leaves two vocabularies. Converting later means the whole of the fifth landing.
- **The algebra and `sort`, `top`, `filter`, `kinds` are removed.** Side taken: remove. The other side keeps `&` and `-` as filters by path that never merge rows. They can be added back as that.
- **`read` and `stat` share `EntryRow` with `ls` and `glob`.** Side taken: one row, since `columns=` already chooses the facts. The other side gives `read` a row of its own with `content` required.
- **`mkedge` and `rmedge` answer `Rows[EdgeChange]`.** Side taken: rows whose `path` is the source. The other side answers a `Graph` of edges.
- **`ops` stays a tuple.** Side taken: unchanged. With the algebra gone only a front adds a second name, and a single `op` would be enough.
- **An old payload is refused, with no reader.** Side taken: none kept.
- **The names** `Outcome`, `Rows`, `EntryRow`, `GrepHit`, `GrepLine`, `SearchHit`, `SearchRegion`, `Change`, `EdgeChange`, `Graph`, `Node`, `EdgeRow`, `Run`, `Grants`, `ANSWERS`, `refused`, and the field `rows`.
- **Five landings.** Side taken: five. The other side is one pull request, which no review can read.

## One line

Every verb returns an `Outcome` of its own type, rows for the finding and changing verbs, a graph for `traverse`, a run for `cli` and `exec`, with each fact in a field of one meaning; a step hands the next its paths, and the truth of an answer raises.
