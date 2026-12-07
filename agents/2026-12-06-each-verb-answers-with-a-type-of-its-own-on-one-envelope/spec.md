# Each verb answers with a type of its own on one envelope, and the one result type is retired

A draft, written on 2026-12-06 and amended the same day after [its review](reviews/2026-12-06-spec-review.md). The first three landings of "How it lands" are built, as three commits of one pull request; what the build found and changed is under "Found at the build". Checked against `dev` at `e975f5cf`. It serves no roadmap story by number; it states the shape of what a verb returns, which was decided on 2026-12-06. It replaces `Result`, `Observation`, `Match` and `LineResult`, all built on `dev`, and `ExecResult`, built on the branch of pull request 111.

## The outcome wanted

A caller reads from the type what a verb found, and no field means two things:

```python
hits = await fs.search("refund policy", paths=("/docs",))      # Ranking, a Rows[SearchHit]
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

One step hands the next its paths, with `paths=`. A step's answer is never changed by an earlier step's answer. `bool()` of an answer raises, so a test of an answer says which of the two questions it asks. A pattern the index cannot serve is handed on as any `grep` asks for it: `grep(r"\w+Error", paths=hits.paths, allow_scan=True)`.

## Builds on

- **The result envelope, built on `dev`.** `Result` holds `ops`, `observations`, `errors` and `next_after`, derives `success` from its errors, rebases across a mount, merges branches, and crosses a wire as a payload (`src/vfs/results/envelope.py:127`).
- **The verbs' roots, built on `dev`.** `glob`, `grep` and `search` take `paths`, and a root that is a file is that file (`src/vfs/base.py:1443`, `:1565`).
- **Waits for the open pull requests that touch the same files.** Pull request 111 adds `ExecResult` and renames `run` to `exec`. Pull requests 114 and 118 store a keyed call's answer in a codec of their own and read it back (decision 16). Pull requests 112, 115 and 117 change `base.py` and the shell. This work is built on `dev` after they land.
- **Beside [the list of paths](../2026-12-06-a-finding-program-reads-a-list-of-paths-when-told-to/spec.md), in either order.** That spec is the same hand-off in the shell: paths cross between steps, and rows do not. It is specified and reviewed fit to build on the branch `a-finding-program-reads-a-list-of-paths`, and not built; this spec's links to it resolve once that branch lands.

## Terms

- **Answer**: the value a verb returns.
- **Envelope**: what every answer holds whatever the verb: the verbs that made it, its errors, and the verdict derived from them.
- **Row**: one entry of the file system as an answer names it, with the stored facts that were fetched.
- **Hit**: a row with what a search found in it.
- **Hand-off**: one step's paths given to the next step as its `paths=`.

## What the code does today

Each of these was run on 2026-12-06 against the branch of pull request 111, which holds `dev`'s results unchanged, unless it says READ. The store held `/d/a.md`, `/d/b.md` and one edge between them.

- **One row type has 27 optional fields, and every verb fills the same twelve and a few of its own.** `Observation` (`src/vfs/models/entry.py:421`, fields at `:461` to `:493`). A row of `glob`, `stat`, `ls` and `read` carried `path`, `kind`, `content_hash`, `mime_type`, `size_bytes`, `source`, `render_status`, `version`, `vid`, `created_at`, `updated_at` and `deleted_at`; `read` added `content`; `grep` added `matches`; `search` added `matches` and `score`; a node of `traverse` added `depth`; a row of `write` added `status`. Nothing under `src/` fills `in_degree` or `out_degree`.
- **`matches` means two things.** For `grep` a match is a line and its text. For `search` it is a ranked region with a preview and no text (`Match`, `src/vfs/models/entry.py:372`). `search(...) & grep(...)` over one file returned the search's region alone: the line `grep` found was gone, with no error.
- **`score` means two things.** `grep(..., output_mode="count")` returned each file's count of matching lines as `score=1.0`, and `matches=None` (`src/vfs/pattern_matching/grep.py:93`).
- **`traverse` returns nodes and edges in one list.** Three rows came back: `/d/a.md` at depth 0, `/d/b.md` at depth 1, and an edge row whose `path` is `/d/a.md` again with `edge_type` and `edge_target`. `result.paths` was `('/d/a.md', '/d/b.md', '/d/a.md')`. The renderer tells them apart by whether `edge_target` is set (`src/vfs/results/render.py:666`).
- **An answer that is not rows is carried as a subclass or as an untyped extra, in seven places.** `cli` returns `LineResult`, a subclass with `stdout`, `stderr`, `exit_code`, `statuses` and `fuel_used` (`src/vfs/shell/host.py:156`, `:178`, `:183`); its `len` was 0 with two lines on `stdout`. `exec` returns `ExecResult`, a second subclass with the first three fields. `grants` returned a plain `Result` of length 0 with the rows in an extra, `grants`; `add_member` uses `members`, and `set_posture` adds `relabel` (`src/vfs/storage/backends/database/rights.py:1110`, `:1190`; `backend.py:1386`). `search` carries `legs`, how its ranking was made, and `lexical_stats`, as extras that the merge of several mounts reads back through `model_extra` (`src/vfs/storage/backends/database/search.py:510`, `src/vfs/rerank.py:249`, `:300`, `src/vfs/base.py:3157`). `refresh` carries `rendering` and `rebuild` carries `embedding` (`src/vfs/storage/backends/database/maintenance.py:408`, `:605`, `:846`). READ for all but the first three.
- **Four methods return `Result` and are no routed verb.** `rebuild`, `refresh`, `install_extensions` and `holds` (`src/vfs/storage/protocol.py:562`, `:682`, `:711`). READ.
- **Truth is success, and length is rows.** An empty `glob` was true with length 0. A `read` of a missing path was false with length 0. A `cli` line whose `grep` found nothing was true with exit status 1 (`__bool__`, `src/vfs/results/envelope.py:263`). A spy over 6,230 tests found no truth test of a result under `src/` and seven under `tests/`.
- **Rows are also an input.** `read`, `stat`, `ls`, `edit`, `delete`, `restore`, `glob`, `grep`, `search` and `traverse` take `observations=` (`src/vfs/base.py:834` to `:1747`), and so do the storage protocol's methods (`src/vfs/storage/protocol.py:220`). All but two use the row's path alone. For `glob` and `grep` the rows are filtered in hand with no index (`src/vfs/chain.py:1`), reading a row's `kind` and `content`, and each row is served as held: `grep("30 days", observations=search_rows)` returned the row with the search's `score` beside `grep`'s lines.
- **A hand-off by paths asks for `allow_scan` where rows in hand did not.** `grep(pattern, paths=(two files))` refused `.`, `^.$`, `\w` and `a|c` as an unindexable pattern; `grep(pattern, observations=the same rows)` answered, since rows in hand use no index (`src/vfs/base.py:1572`).
- **No caller under `src/` uses the algebra or the enrichment methods** (`&`, `|`, `-`, `sort`, `top`, `filter`, `kinds`) outside the router's merges.
- **A generic row bound to a protocol cannot be built.** pydantic raised `PydanticSchemaGenerationError` for `Rows(Outcome, Generic[R])` with `R` bound to a `Protocol`. With `R` bound to a frozen base model holding `path`, `Rows[GrepHit]` validated, round-tripped, and was clean under `ty` as a return annotation; `ty` holds `Rows[GrepHit]` to be no `Rows[EntryRow]`.
- **The sizes.** `Result(` is written 207 times under `src/` and 392 under `tests/`; `.observations` 93 and 1,113; 49 source files and 108 test files of 222 name `Result`. Rows are built in about fifteen functions (`observe`, `src/vfs/storage/backends/database/reads.py:283`, and its kin in `grep.py`, `search.py`, `traverse.py`, `edges.py`, `trash.py`, `serialized.py`, `listing.py`). `to_payload` and `from_payload` are called by no module under `src/` on `dev`. READ.

## The problem

The one type was shaped so that rows could flow from any verb into any other and accumulate. They do not flow that way: in the shell a step hands on text, and it was decided on 2026-12-06 that the text is paths. What the shape costs is what the list above shows. A caller cannot read from the type what a verb found. Two fields carry two meanings each, and the algebra that joins two answers of different verbs drops one of them without a word. A graph's nodes and edges share a list and a `path`. A program's output has a length of 0. Seven answers that are not rows are carried as subclasses and untyped extras. And `if result:` reads as "found something" and means "did not fail", which a walrus check in `write` already got wrong once.

Each of these is a wrong answer that looks right, and the reader is most often a model that sees only the value.

## Decisions

1. **The one type is split.** Decided 2026-12-06. Every answer is an `Outcome` or a subclass of it, and each verb names its own. `Result`, `Observation`, `Match`, `LineResult` and `ExecResult` are removed, not kept as aliases. Precedent: `subprocess.CompletedProcess` is its own type and no sequence; a graph library keeps nodes and edges apart; a search engine's hit carries its own highlight type. This amends the constitution's Article 2.1, "one envelope" (`context/standards/constitution.md:85`), which says success, failure and data share one shape: success and failure still share one envelope, and the data is the verb's own type. The article's text is amended in the first landing.
2. **`Outcome` is the envelope.** It holds `ops: tuple[str, ...]` and `errors: list[ResultError]`, and derives `success`, `op`, `failures`, `warnings` and `error_message` as `Result` does. It keeps `with_mount`, `without_mount`, `merge`, `merge_branches`, `to_payload`, `from_payload`, `to_json` and `to_str`, each defined for the answer's own fields. It lives in `src/vfs/results/envelope.py`. It stays open (`extra="allow"`) so a hop passes on a field it predates, and no answer of vfs is carried in an extra: decisions 5, 9 and 10 give each of today's seven a field.
3. **`Rows[R]` is an answer of rows.** `Rows[R](Outcome)` holds `rows: tuple[R, ...]` and `next_after: Path | None`. It has `paths`, `first()`, `one()`, `len`, iteration, indexing and `in` by path. `R` is bound to `Row`, a frozen pydantic base model that holds `path` and has `with_mount` and `without_mount`; a protocol cannot be the bound. `EntryRow`, `EdgeChange` and `EdgeRow` subclass `Row`.
4. **`EntryRow` is an entry and the stored facts that were fetched.** It holds `path`, `kind`, `content`, `data`, `source`, `render_status`, `content_hash`, `mime_type`, `size_bytes`, `version`, `vid`, `created_at`, `updated_at`, `deleted_at`, `range_start`, `range_length` and the `populated` mask, each as `Observation` holds it. `read`, `stat`, `ls`, `tree` and `glob` return `Rows[EntryRow]`. It lives in `src/vfs/models/entry.py`. A trash row, a mount point's row and a bare directory row are entry rows. Reason: the twelve facts every verb fills today are one thing, and `columns=` already chooses among them for all five verbs.
5. **A hit is an entry row with what was found.** `GrepHit(EntryRow)` adds `lines: tuple[GrepLine, ...] | None` and `count: int | None`: `lines` in the mode `lines`, `count` in the mode `count`, neither in the mode `files`. `GrepLine` holds `number`, the matching line; `start` and `end`, the bounds of the line with its context; and `content`, the text of those lines. `SearchHit(EntryRow)` adds `score: float` and `regions: tuple[SearchRegion, ...]`. `SearchRegion` holds `start`, `end`, `score`, `preview`, `preview_start` and `preview_end`. `grep` returns `Rows[GrepHit]`. `search` returns `Ranking(Rows[SearchHit])`, which adds `legs: dict[str, Any] | None`, how the ranking was made, and `lexical_stats: dict[str, Any] | None`, with the keys each holds today; the merge of several mounts reads the two fields, and no `model_extra`. The matcher's own `GrepHit` (`src/vfs/pattern_matching/grep.py:93`) is renamed `FileMatch`.
6. **A change is an entry row with what was done.** `Change(EntryRow)` adds `status`, one of `created`, `updated`, `unchanged`, `deleted` and `destroyed`. `write`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `move` and `copy` return `Rows[Change]`. `mkedge` and `rmedge` return `Rows[EdgeChange]`; `EdgeChange(Row)` holds `source`, `type`, `target`, `weight`, `distance` and `status`, and its `path` is its `source`.
7. **`Graph` is nodes and edges, apart.** `Graph(Outcome)` holds `nodes: tuple[Node, ...]` and `edges: tuple[EdgeRow, ...]`. `Node(EntryRow)` adds `depth`. `in_degree` and `out_degree` are not carried, since no storage computes them; a spec that computes them adds them. `EdgeRow(Row)` holds `source`, `type`, `target`, `weight` and `distance`, and its `path` is its `source`. `Graph.paths` is the nodes' paths, each once. `traverse` returns `Graph`. A merge joins nodes by path and edges by their three names.
8. **`Run` is what a program returned.** `Run(Outcome)` holds `stdout: str`, `stderr: str`, `exit_code: int`, 0 to 255, `statuses: tuple[tuple[int, ...], ...]` and `fuel_used: int`. `cli` and `exec` return it; `exec` leaves `statuses` empty and `fuel_used` 0. It has no rows and no length. It lives in `src/vfs/results/execution.py`.
9. **`Grants` is the rows of the rights verbs.** `Grants(Outcome)` holds `grants: tuple[Grant, ...]`, `members: tuple[Membership, ...]` and `relabel`, each typed with the fields the dictionaries hold today. `grant`, `revoke`, `grants`, `set_posture`, `add_member` and `remove_member` return it.
10. **The methods that are no routed verb answer too.** `rebuild` and `refresh` return `Maintenance(Outcome)`, which holds `rendering` and `embedding` as typed fields with the keys `as_extra` writes today (`src/vfs/storage/backends/database/render.py:136`, `embed.py:123`). `install_extensions` and `holds` return a bare `Outcome`.
11. **`bool()` of an answer raises.** Decided 2026-12-06. `Outcome.__bool__` raises `TypeError`: `the truth of an answer is ambiguous: use .success for whether the call failed, or len() for whether it found anything`. Precedent: a pandas frame and a numpy array raise for the same reason. Every truth test of an answer under `src/` and `tests/` becomes `.success` or `is not None`.
12. **A step hands the next its paths.** Decided 2026-12-06. `observations=` is removed from every verb. `read`, `stat`, `ls`, `edit`, `delete` and `restore` take `paths=` for more than one entry, beside `path`. `glob`, `grep` and `search` already take `paths`. `traverse` takes `paths=` for more than one start, beside `path`. The storage protocol's methods take `paths: Sequence[Path] | None` in place of `observations`, `targets_of` reads them (`src/vfs/storage/protocol.py:766`), and the router's root probe calls `stat(paths=...)` (`src/vfs/listing.py:271`). The chained filters of `src/vfs/chain.py`, which answer `glob` and `grep` over rows in hand, are removed with their `RowSource`; `judge_in_hand` stays for the root probe. A hand-off is an ordinary call: a pattern the index cannot serve needs `allow_scan=True`, as the refusal says. Reason: a row handed back made the next answer depend on what an earlier step fetched, which is how one `matches` overwrote another; a path carries nothing but the name.
13. **The algebra stays on answers of rows: `&` and `|` join one row type and raise between two, and `-` takes any rows.** `&` and `|` are defined on `Rows[R]` for a right side of the same row type, and fuse two rows of one path as decision 15 says. Between two row types they raise `TypeError`. `-` takes a right side of any `Rows`, reads its paths alone and keeps the left side's rows whole, so `ls - delete` and `glob - grep` answer: it never fuses, so it never loses a field. Each of the three returns a plain `Rows[R]` of the left side's row type; a `Ranking`'s `legs` and `lexical_stats` describe one search and are not carried into a combination. The row type of a side is the one its class is parametrized with, not its class, so a `Ranking` joins a `Rows[SearchHit]`. `__and__` and `__or__` annotate their right side `Rows[R]`, under which `ty` refuses the cross-type expression; annotated `Self` it passes it. `__sub__` annotates `Rows[Any]`. `Graph`, `Run`, `Grants` and `Maintenance` have no algebra; two traversals are joined by `Graph.merge`. `filter` stays. `sort`, `top` and `kinds` are removed: `rows` is a tuple, and `sorted`, a slice and a comprehension say the same. This amends the constitution's Article 2.4 twice (`context/standards/constitution.md:91`): its last sentence, since a combination across classes raised nothing and dropped a field, which becomes: across two row types, `&` and `|` raise `TypeError`, and `-` answers with the left side's rows, reading the right side's paths alone; and its reach, since it holds for answers of rows and a graph has none. Reason: across two verbs the mask merge is what dropped a line, and inside one verb it is lawful.
14. **One table names every answer.** `ANSWERS: dict[str, type[Outcome]]` in `src/vfs/results/__init__.py`, over `ALL_OPS`, the fronts, and `rebuild`, `refresh`, `install_extensions` and `holds`. A refusal is built by `refused(op, *errors)`, which returns an empty answer of the verb's type; the 207 sites that write `Result(ops=(op,), errors=[...])` call it. A router helper that serves several verbs is generic in its answer type (`A = TypeVar("A", bound=Outcome)`), takes the type as an argument and returns it, so every public verb's signature states its type and `ty` checks it.
15. **The router's merges are defined for each answer.** `Rows.merge` fuses two rows of one path by the `populated` mask, as today; a hit's `lines`, `regions`, `count` and `score`, and a change's `status`, are taken whole from the first row that carries them. `Graph.merge` is decision 7's. `merge_branches` counts an answer as having produced something when it has a row, a node or an edge. A merge joins answers of one type only.
16. **The storage protocol states the same types.** Each method of `src/vfs/storage/protocol.py` returns its verb's answer. The functions that build rows build the row of their verb. Nothing converts one answer into another at a boundary. Reason: a view at the public edge would leave two vocabularies, the old inside and the new outside, and a storage author would meet the old.
17. **Each answer renders itself.** `to_str` is defined on each answer type and calls the arrangement `render_result` picks by `op` today (`src/vfs/results/render.py:60`). `projection=` stays on `Rows`.
18. **A stored or wired answer is read by its verb's type, and one of the old shape is refused by name.** A payload is the answer's fields as JSON with the derived `success`, as today, and `ANSWERS[op].from_payload` reads it. Because `Outcome` is open, a payload that holds the key `observations` would validate as an empty success; `from_payload` refuses that key as a payload of the old shape. The codec that pull request 118 adds for a keyed call's stored answer (`encode_answer`, `_decoded`, `_FORMAT`, `_PLANS` in its `replays.py`) builds its plan over every type in `ANSWERS` and validates with `ANSWERS[op]`: validated with an unparametrized `Rows`, a stored `Rows[Change]` reads back as rows holding `path` alone. The codec's format moves in every landing that changes the stored shape of a keyed verb's answer: to 2 in the second landing, where `observations` becomes `rows`; to 3 in the fourth, where the changing verbs' rows become `Change` and `EdgeChange`; to 4 in the sixth, where the rights verbs answer `Grants`. A record of an earlier format is refused by the codec's own `damaged` refusal, whose detail says that the first send committed and that the key must not be replaced by a new one. No reader for an old shape is kept, since nothing is released. Should pull request 118 land after one of these landings, it lands with its codec at that landing's format and plan.

## How it lands

Six pull requests, each green at its end, in this order. Each is reviewed on its own.

1. **`Outcome`, `Run` and truth.** `Outcome` is drawn out of `Result`; `Result` stays as its subclass for the rows. `Run` replaces `LineResult` and `ExecResult`. `bool()` raises. Article 2.1 is amended. Decisions 1, 2, 8 and 11.
2. **`Rows` by name.** `Result` becomes `Rows`, `observations` becomes `rows`, a tuple, with `Observation` still the row and `Row` its base. `ANSWERS`, `refused` and the generic helpers arrive. `sort`, `top` and `kinds` go. The codec builds its plan over `ANSWERS`, validates with `ANSWERS[op]`, carries the refusal's detail and moves to format 2. Decisions 3, 13, 14 and 18. This is the wide and mechanical one.
3. **Paths in.** `observations=` is replaced by `paths=` on the verbs and the storage protocol; the chained filters go. Decision 12.
4. **Entry rows and changes.** `EntryRow`, `Change` and `EdgeChange` are the rows of `read`, `stat`, `ls`, `tree`, `glob` and the changing verbs, on the router and every storage. `Observation` stays for `grep`, `search` and `traverse`, as a subclass of `EntryRow`. Two row types first meet here, so the refusal of `&` and `|` between two is first live here: Article 2.4's last sentence is amended in this landing, and the algebra's test is written in it. The codec moves to format 3. Decisions 4, 6, 13, 15 and 16 for those verbs.
5. **Hits.** `GrepHit`, `GrepLine`, `SearchHit`, `SearchRegion`, `Ranking` and `FileMatch`; a count leaves `score`. Decisions 5 and 17 for those verbs.
6. **`Graph`, `Grants` and `Maintenance`.** Decisions 7, 9 and 10; `Observation` and `Match` are removed; the codec moves to format 4; and Article 2.4 is amended to hold for answers of rows, since a traversal now answers a `Graph`, which has no algebra. Decisions 13 and 18.

## Cost

- **Per verb call.** No statement is added or removed. A row is validated once, as today. A typed row holds fewer fields than `Observation` does, so no answer grows.
- **A hand-off by paths asks the storage again.** A chained `grep` over rows in hand read no index; `grep` with `paths=` naming files is one call. Measured for [the list of paths](../2026-12-06-a-finding-program-reads-a-list-of-paths-when-told-to/spec.md): 15, 15, 15 and 16 statements for 1, 10, 100 and 400 file roots. A caller that held 400 bodies and filtered them in memory now pays one indexed call, and no call per row.
- **`search` over more than 5,000 handed paths** is scored the wide way; [its own short spec](../2026-12-06-a-list-of-paths-handed-to-search-is-scored-exactly-at-any-length/spec.md) states that.
- **No lock.** Nothing here changes a statement.
- **The change itself.** About 600 constructions and 1,200 reads of the old fields, most under `tests/`. The second landing carries most of them and changes no behaviour.

## Left as it is

- **`ResultError`, the error kinds and the retry classes.**
- **`ops`.** A front such as `cli` still names the call it made beside the verb.
- **The verbs' other arguments,** `allow_scan` among them, and every statement a storage issues.
- **What the shell's programs print.** They read the new fields and print the same lines.
- **`Entry`, `Edge` and the batch inputs of the writes** (`entries=`, `edits=`, `moves=`, `copies=`, `edges=`).

## Tests

Each is written first and seen failing. Names are by landing.

- `tests/results/test_outcome.py::test_bool_of_an_answer_raises_and_names_success_and_len`, over one answer of every type.
- `tests/results/test_outcome.py::test_run_has_no_length_and_no_rows`; `tests/shell/test_host.py::test_cli_and_exec_answer_with_one_type`, which holds `statuses` and `fuel_used` for `cli` and their empty values for `exec`.
- `tests/results/test_answers.py::test_every_verb_has_one_answer_type`: `ANSWERS` covers `ALL_OPS`, the fronts and the four methods of decision 10; `::test_a_refusal_of_a_verb_is_an_empty_answer_of_its_type`, over every verb, through the router with a bad argument.
- `tests/results/test_answers.py::test_each_public_verb_declares_its_answer`: the return annotation of each method of the file system, the session, their synchronous twins and the storage protocol, resolved with `typing.get_type_hints`, is `ANSWERS[op]`. Every answer type is imported at the top of `base.py`, `session.py`, `sync.py`, `sync_session.py` and `storage/protocol.py`, outside `TYPE_CHECKING`.
- `tests/results/test_rows.py::test_the_algebra_joins_one_row_type_and_raises_between_two`, written in the fourth landing: `&`, `|` and `-` over two `Rows[EntryRow]` answer; `&` and `|` raise `TypeError` over a `Rows[EntryRow]` and a `Rows[Change]`, and over a `Rows[EntryRow]` and a `Rows[Observation]`; `-` answers for `ls - delete`, a `Rows[EntryRow]` less a `Rows[Change]`, with the left side's rows whole. The fifth landing adds a `TypeError` for `&` over a `Rows[SearchHit]` and a `Rows[GrepHit]`, `glob - grep` as an answer, and a `Ranking` joined with a `Rows[SearchHit]` as a `Rows[SearchHit]`. `::test_an_answer_that_is_not_rows_has_no_algebra`, in the sixth: two `Graph`s raise for `&`, and `Graph.merge` joins them.
- `tests/base/test_paths_in.py::test_no_verb_takes_rows`: no parameter named `observations` on any verb or any method of the storage protocol; `::test_a_batch_by_paths_is_what_the_batch_by_rows_was`, for `read`, `stat`, `ls`, `edit`, `delete`, `restore` and `traverse`, on every storage of the conformance suite.
- `tests/base/test_paths_in.py::test_a_hand_off_is_one_call_and_changes_no_row`: `grep(paths=search.paths)` returns `GrepHit` rows with no score, in one storage call; with the pattern `\w+` it is refused as unindexable, and with `allow_scan=True` it answers.
- `tests/results/test_rows.py::test_grep_lines_and_search_regions_are_different_fields`; `::test_a_count_is_a_count_and_never_a_score`; `::test_a_grep_in_the_mode_files_fills_neither_lines_nor_count`; `::test_an_edge_change_is_addressed_by_its_source` and carries its weight and distance.
- `tests/results/test_rows.py::test_two_rows_of_one_path_merge_by_the_mask_and_keep_the_first_hit`.
- `tests/results/test_ranking.py::test_a_merge_of_two_mounts_reads_legs_and_statistics_from_fields`: no answer under `src/` holds a `model_extra` after a search over two mounts.
- `tests/results/test_graph.py::test_nodes_and_edges_are_apart_and_paths_names_each_node_once`; `::test_a_merge_joins_nodes_by_path_and_edges_by_their_names`; `::test_a_graph_rebases_nodes_and_both_ends_of_an_edge`; `::test_a_branch_with_an_edge_alone_has_produced_something`.
- `tests/results/test_grants.py::test_the_rights_verbs_answer_typed_rows_and_no_extra`, a table over the six verbs; `tests/results/test_maintenance.py::test_rebuild_and_refresh_answer_typed_reports_and_no_extra`.
- `tests/results/test_rows.py::test_a_payload_round_trips_for_every_answer_type`; `::test_a_payload_of_the_old_shape_is_refused_by_name`.
- `tests/storage/database/test_replays.py::test_a_record_of_the_old_format_is_refused_and_changes_nothing`: a record of the format before the landing's own is stored, the resend counts one `damaged` refusal whose detail says the first send committed, and no second change. It is written in the second landing over format 1, and gains format 2 in the fourth and format 3 in the sixth. `::test_a_stored_answer_reads_back_as_its_verbs_type`, from the second landing: a stored answer of each keyed verb reads back equal to the answer first returned, its rows of the verb's row type.
- The conformance suite, the render tests and the shell corpus pass unchanged in what they assert, with the new field names.
- `tests/lint/`: no `Result(`, `Observation(` or `.observations` under `src/` after the last landing.

## Scope

In: `src/vfs/results/`, `src/vfs/models/entry.py`, `src/vfs/base.py`, `src/vfs/params.py`, `src/vfs/ops.py`, `src/vfs/chain.py`, `src/vfs/rerank.py`, `src/vfs/listing.py`, `src/vfs/cursor.py`, `src/vfs/mounts.py`, `src/vfs/exceptions.py`, `src/vfs/permissions.py`, `src/vfs/pattern_matching/`, `src/vfs/kernel_store/store.py`, `src/vfs/storage/`, `src/vfs/shell/`, `src/vfs/sync.py`, `src/vfs/session.py`, `src/vfs/sync_session.py`, `src/vfs/__init__.py`, `context/standards/constitution.md` for the two articles, every test that names the old types, and the pages below.

Out:

- **A shell option that prints a row's fields** (`--score`, `--depth`, `--json`). It follows the last landing and has no spec.
- **Rank fusion of two queries.**
- **Any change to what a verb finds,** the refusal of an unindexable pattern included.
- **`in_degree` and `out_degree`.**

## What the docs must say

- `documentation/reference/python-api/results.md`: the envelope, each answer type and each row type, with the table of which verb returns which; that `bool()` raises and what to write instead; the algebra within one row type.
- `documentation/reference/python-api/operations.md`, `entry.md` and `index.md`: each verb's return type; `paths=` in place of `observations=`.
- `documentation/reference/glossary.md` and `glossary.json`: answer, envelope, row, hit; `observation` removed.
- `README.md`, `documentation/get-started.md`, `documentation/maintainers/mounts.md` and `documentation/how-to/rewind-a-conversation-and-put-its-files-back.md`: the examples read `.rows`.
- A new how-to page, `documentation/how-to/hand-one-search-to-the-next.md`: the Python twin of the shell's steps, with `allow_scan=True` for a pattern the index cannot serve.
- The docstrings of every public verb, which are the pages' content.

## Earlier decisions this reverses

- **The constitution's Article 2.1, one shape** (`context/standards/constitution.md:85`). One envelope, `Outcome`, with one type of answer for each verb. Amended in the first landing.
- **The constitution's Article 2.4, its sentence on combinations across classes** (`context/standards/constitution.md:91`). `&` and `|` between two row types raise; amended in the fourth landing, where two row types first meet. `-` stands between any two answers of rows. The article is amended again in the last landing to hold for answers of rows: `Graph`, `Run`, `Grants` and `Maintenance` carry no algebra, and two traversals are joined by `Graph.merge`.
- **Rows are the standard input when operations chain** (the docstring of `src/vfs/results/envelope.py`, and [search applies its file filters to rows in hand](../2026-11-17-search-applies-its-file-filters-to-rows-in-hand/spec.md)). Paths are. A directory handed as a row was that directory alone; handed as a path it is a root, and everything beneath it is looked at. A `grep` over text a caller built or kept and never stored is no longer a verb's work; and a pattern the index cannot serve, which rows in hand answered, needs `allow_scan=True`.
- **Truth is success** (`src/vfs/results/envelope.py:263`). Truth raises.
- **`sort`, `top` and `kinds` are public.** They are removed.
- **`ExecResult` of pull request 111** becomes `Run`.

## Found at the build

The first three landings are built, as three commits of one pull request. What the build found, and what it did where this spec was silent or could not be followed:

- **Truth and iteration, first landing.** `iter()` of a `Run` does not raise, since a pydantic model iterates its fields; the test pins that `run[0]` raises. `Outcome.op` is the sole op, or `None` when there are several. Seven truth tests of an answer under `tests/` became `.success`.
- **An unparametrized `Rows` reads a row as its path alone.** `Rows` with no row type validates each row as the base `Row`, so a payload and a stored answer are read by `ANSWERS[op]`, and a test pins both halves. No verb answers with an unparametrized `Rows`, and the codec refuses to store one.
- **The old shape is refused at the constructor too.** `Rows(observations=...)` raises with the same words `from_payload` refuses with, since the open model would keep the rows as an extra and answer empty.
- **A row joins and sheds its bytes itself.** The mask merge and the dropping of `data` moved from the answer to the row, as `Row.fused_with` and `Row.without_bytes`, so `Rows[R]` asks its row and names no field of one.
- **The generic helpers wait for the fourth landing.** Decision 14's `A`, `ANSWERS` and `refused` are built, and `refused` takes the type a helper was handed. Every verb but `cli` and `exec` answers `Rows[Observation]` until the fourth landing, so the router's helpers are still typed with that one type, and one `cast` remains where `exec` passes through a helper that serves the other verbs. The helpers become generic where two row types first meet.
- **A return annotation is checked by name, not by `typing.get_type_hints`.** The lint keeps an import used only in annotations under `TYPE_CHECKING`, so the twins and the storage protocol do not import the answer types at run time, and `get_type_hints` fails on their other names in any case. `test_each_public_verb_declares_its_answer` resolves each return annotation against the answer types and compares it with `ANSWERS[op]`.
- **The codec gives a list of text or integers a rule.** `Run.statuses` is a tuple of tuples of integers; the plan names it `integer list list`. Floats and datetimes in a list stay without a rule and are refused as before.
- **`chmod` takes `paths` too.** The verb landed after this spec was written. It is a batch verb beside `read`, `stat`, `ls`, `edit`, `delete`, `restore` and `traverse`, and answers with the changing verbs.
- **An empty batch is supplied, not missing.** A list of text counted as absent when empty, which would refuse `delete(paths=found.paths)` after a step that found nothing as "exactly one of path or paths". The batch form has a parameter kind of its own, `path_seq`, under which an empty list is a batch of nothing, answered with no row and no error, as a batch of no rows was.
- **A batch is a list or a tuple.** `paths` is checked as every other list of text is: a generator, a set or one string is refused with `invalid` before any storage is called, where a generator of rows was walked. An answer's `paths` is a tuple.
- **A finding verb handed no paths reaches every mount.** `glob`, `grep` and `search` read an empty `paths` as every entry, as they did before, so a hand-off of an answer that found nothing widens the step. The landing leaves it and says so in the three docstrings; [a hand-off of no paths finds nothing](../2026-12-06-a-hand-off-of-no-paths-finds-nothing/spec.md) holds the facts and the choices.
- **A hand-off is one probe and one call, not one call.** `grep(paths=hits.paths)` makes one `stat` of all the roots and one `grep`, however many paths are handed on. The test pins both and that no call is made per path.
- **`search` checks its globs at the router, as `grep` does.** The chained branch of `search` expanded and checked `globs` and `globs_not`; its `paths=` branch passed them on raw. With the chained branch gone, a brace pattern over file roots found nothing, a pattern that cannot be parsed was refused once by each mount, and on a closed file system it answered `backend_unavailable` where `grep` answers `invalid`. `search` now expands both channels before it routes, with the two lines `grep` has. This changes `search(paths=..., globs=...)` for a brace pattern and for a bad one, both toward what `grep` does.
- **An exclusion drops a file that is itself a root, in `grep` and `search`.** A file root was judged against `globs` alone, and `globs_not` reached only what lies beneath a root, so `grep(paths=("/a.md",), globs_not=("*.md",))` returned `/a.md`. A chained call filtered such a row in hand; a hand-off goes through the roots. The roots are now judged against the exclusions too, in the same one hop. `glob` already dropped its own root on an exclusion.
- **What a filter no longer does to a handed path.** A chained call filtered its rows before anything else, so a filter could drop a row in a mount that cannot search, a row on the other side of the trash view, a directory, or a path that is gone, and the call was served. A handed path is a root: a root in a mount that cannot search refuses the call, live and trash roots together are refused, a directory is searched beneath, and a root that is gone is `not_found` beside the rows, whatever the filters. Each is what `paths=` already did.
- **Tests removed with the chained filters.** Sixty-four tests whose only subject was filtering rows in hand, or a rule about rows that is gone, are removed: 6 from `tests/test_chain.py`, 15 from `tests/base/test_glob_namespace.py`, 22 from `tests/base/test_grep_namespace.py`, 17 from `tests/base/test_search_merge.py` and 4 from `tests/base/test_dispatch.py`, with one case of `tests/base/test_listing_cursor.py` and one leg of `tests/test_offload.py`. Three pins went with them, and [the code review](reviews/2026-12-07-code-review-landings-1-to-3.md) had them restored through the route that remains: the root probe's judging runs on the process pool, pinned by a `glob` whose `paths` names a file root; `close()` does not wait on a running pool job and a queued job still finishes, pinned through the same probe; and `search` over 10,000 handed paths makes one `stat` and one `search`.
- **Found by the code review, and left for the landing that puts a `Run` on a wire.** `Run.from_payload` of a payload with one field of the wrong type answers `success=True` with `exit_code=0`, dropping a valid `exit_code`. Nothing under `src/` reads such a payload today. A `Run` whose own fields do not validate should become the fatal answer that says the payload could not be parsed.
- **A `Run` has no merge.** `Run.merge` raises `TypeError`, since the envelope's merge would answer a run with empty streams; `Outcome.merge` still joins the envelopes of runs.
- **What went with the chained filters.** `glob_rows_in_hand`, `grep_rows_in_hand`, `admit_rows_in_hand` and `RowSource` are removed, and `src/vfs/chain.py` holds `judge_in_hand` alone. The storage `search` no longer takes rows, so the `piped` paths of the scoped gate and the `HEAD_ROWS` set that left the root's row out of them are removed with it. `glob` loses the rule that a page takes no rows, since it has no batch form.

## Not checked

- The fields of a grant, a membership and `relabel`, and the keys of `legs` and `lexical_stats`, were read at their sites and not listed in full.
- The codec of pull request 118 was read in the pull request's diff by the review, and not run.
- The counts under "The sizes" are of text matches, and count some lines twice.
- The docs app's export of the public API was not run against generic types.

## Choices to confirm

- **The two articles of the constitution are amended.** Side taken: amend 2.1 to one envelope with a type for each verb, which the split of 2026-12-06 entails, and amend the last sentence of 2.4 so that, across two row types, `&` and `|` raise `TypeError` and `-` answers with the left side's rows. The other side for 2.4 keeps the sentence and has the operator return an answer refused with `invalid`.
- **The algebra stays on answers of rows.** Side taken: keep `&` and `|` within one row type, `-` between any two, and `filter`, as Article 2.4 requires, and remove `sort`, `top` and `kinds`; a `Graph` has no algebra, and the article is amended to say so. The other side removes the algebra too and amends the whole of Article 2.4.
- **Typed through the storage protocol, not a view at the public edge.** Side taken: typed through. The other side keeps `Observation` inside and converts in `base.py`; it is about a third of the change and leaves two vocabularies.
- **A hand-off asks for `allow_scan` like any `grep`.** Side taken: no change to the verb. The other side has a `grep` whose roots are all files serve any pattern, since what it reads is bounded by the files named; relaxing the refusal later breaks nothing.
- **`read` and `stat` share `EntryRow` with `ls` and `glob`.** Side taken: one row, since `columns=` already chooses the facts. The other side gives `read` a row of its own with `content` required.
- **`mkedge` and `rmedge` answer `Rows[EdgeChange]`.** Side taken: rows whose `path` is the source. The other side answers a `Graph` of edges.
- **`ops` stays a tuple.** Side taken: unchanged.
- **An old payload and an old stored answer are refused, with no reader.** Side taken: none kept.
- **The names** `Outcome`, `Rows`, `Row`, `EntryRow`, `GrepHit`, `GrepLine`, `SearchHit`, `SearchRegion`, `Ranking`, `Change`, `EdgeChange`, `Graph`, `Node`, `EdgeRow`, `Run`, `Grants`, `Maintenance`, `ANSWERS`, `refused`, `FileMatch`, and the field `rows`.
- **Six landings.** Side taken: six. The other side is one pull request, which no review can read.

## One line

Every verb returns an `Outcome` of its own type, rows for the finding and changing verbs, a graph for `traverse`, a run for `cli` and `exec`, with each fact in a field of one meaning; a step hands the next its paths, `&` and `|` join one row type only while `-` takes any rows, and the truth of an answer raises.
