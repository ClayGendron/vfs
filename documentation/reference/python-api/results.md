# Results

Every call returns an `Outcome` or a subclass of it. The `Outcome` is the envelope every answer shares: the `ops` that produced it and its `errors`, each a `ResultError`. What the verb found is on the subclass. A `Rows` holds rows. A `Graph` holds the nodes and the edges of a walk. A `Grants` holds grants and memberships. A `Run` holds what a program printed. [The Answer of Each Verb](#the-answer-of-each-verb) lists them all.

An answer has no truth of its own. `bool()` of one raises `TypeError`, so `if answer:` cannot be written by mistake: `answer.success` says whether the call failed, and `len(answer)` says what an answer of rows found.

```python
from vfs import Outcome, ResultError, Row, Rows
```

::: vfs.Outcome

## An Answer of Rows

A verb that finds or changes entries answers with `Rows`, named with the row it holds: `Rows[EntryRow]`. Its `rows` is a tuple, so `sorted`, a slice and a comprehension order, cut and choose among them, and `filter` keeps the rows a function accepts.

```python
found = fs.glob("/docs/**/*.md")
newest = sorted(found.rows, key=lambda row: row.path)[:3]
files = found.filter(lambda row: row.kind == "file")
```

A payload is read back by the verb's own type, since that type names the row. A payload of the shape before this one, which held its rows under `observations`, is refused by name.

::: vfs.Rows

::: vfs.ResultError

## The Answer of Each Verb

Each verb answers with one type, and the type says what the answer holds. The first five lines of the table are answers of rows. The others hold no rows and have no length.

| Verbs | Answer | What the answer holds |
|---|---|---|
| `read`, `stat`, `ls`, `tree`, `glob` | `Rows[EntryRow]` | one row for each entry: what is stored about it |
| `write`, `edit`, `chmod`, `mkdir`, `move`, `copy`, `delete`, `restore`, `destroy` | `Rows[Change]` | one row for each entry changed: an entry row and the `status` of the change |
| `mkedge`, `rmedge` | `Rows[EdgeChange]` | one row for each edge: the edge, and the `status` of the change |
| `grep` | `Rows[GrepHit]` | one row for each entry matched: an entry row and the lines the pattern matched, or their count |
| `search` | `Ranking`, an answer of `SearchHit` rows | one row for each entry ranked: an entry row, its score, the best of the regions that earned it, and how many were ranked |
| `traverse` | `Graph` | the nodes a walk reached and the edges among them |
| `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` | `Grants` | the grants or the memberships the call wrote, removed or listed |
| `cli`, `exec` | `Run` | what a program printed and how it exited |
| `rebuild`, `refresh` | `Maintenance` | what an index pass rendered, embedded, and reclaimed from expired trash |
| `rungs_at` | `Rungs` | each distinct path asked mapped to the highest rung the caller holds there |
| `install_extensions`, `holds` | `Outcome` | nothing more: the envelope says whether the call failed |

`rebuild`, `refresh`, `holds` and `rungs_at` are methods of a storage backend, and no verbs of the file system. `install_extensions` is a method of both.

## The Row of Each Verb

Each verb that answers with rows names the row its answer holds, and a row holds the facts of that verb and no other. Every row is a `Row`: it has a `path`.

```python
from vfs import Change, ChangeStatus, EdgeChange, EntryRow
from vfs import GrepHit, GrepLine
from vfs import Ranking, SearchHit, SearchRegion
```

```python
wrote = fs.write(path="/docs/a.md", content="alpha\n")
print([row.status for row in wrote.rows])
```

```text
['created']
```

A `grep` answers one `GrepHit` for each entry it matched. What a hit holds follows the `output_mode` of the call.

- In the mode `lines`, the default, `lines` holds one `GrepLine` for each matching line. A `GrepLine` has the `number` of the matching line and its `content`. With lines of context asked for, `start` and `end` bound the line and its context, and `content` is the text of them all.
- In the mode `count`, `count` holds how many lines matched.
- In the mode `files`, a hit holds neither. The row being there is the answer.

A hit of `grep` has no score.

```python
fs.write(
    path="/docs/b.md",
    content="Refund policy\nA refund is paid within 30 days.\n",
)
found = fs.grep("refund", paths=("/docs",))
for hit in found.rows:
    for line in hit.lines or ():
        print(f"{hit.path}:{line.number}:{line.content}")
counted = fs.grep("refund", output_mode="count")
print([(str(hit.path), hit.count) for hit in counted.rows])
```

```text
/docs/b.md:2:A refund is paid within 30 days.
[('/docs/b.md', 1)]
```

A `search` answers a `Ranking`. A `Ranking` is a `Rows` whose rows are `SearchHit` rows, best first.

A hit's `score` is how well the entry answers the query, and higher is better. Its `regions` are the parts of the entry that earned the score, best first. Each is a `SearchRegion`: the `start` and `end` lines of the part, its own `score`, and a `preview`, a few lines of it with the words of the query in bold.

A hit carries every region of its file that ranks among the best of the whole answer. One answer holds at most six regions for each row asked for, and any file may hold most of them. Every file keeps its best region. The hit's `region_count` says how many of the file's regions were ranked, so it is higher than the number of `regions` when some were left out. Printed as text, such a hit ends its first line with both numbers, as in `regions=5/12`.

A region's `score` is on the scale of its hit's score, and even the best region may show less than the hit. That is no error. An entry can earn its score by its words in one part and by its meaning in another, and no single region then has the whole of it. A mount's signals and a fusion by rank also raise the entry and not its regions.

The `Ranking` holds two fields of its own, and both describe the one search that made it.

- `legs` says what each leg did. A leg is one way a search finds entries: the lexical leg finds them by the words of the query, and the vector leg by its meaning. After a search over several mounts, `legs` holds what the merge did under `merge` and each mount's own legs under `mounts`.
- `lexical_stats` holds the counts a storage backend's lexical leg scored against: how many documents it holds, their average length, and how many of them hold each word of the query. A file system reads them to join the rankings of its mounts, and the answer it returns holds `None`.

```python
ranked = fs.search("refund policy")
best = ranked.rows[0]
print(best.path, best.score)
region = best.regions[0]
print(region.start, region.end, region.score)
print(region.preview)
print(ranked.legs["lexical"]["hits"])
```

```text
/docs/b.md 1.0
1 2 1.0
**Refund** **policy**
A **refund** is paid within 30 days.
1
```

Two answers of one row type join with `&` and `|`, by path: two rows of one path become one row that holds what either fetched. Between two row types `&` and `|` raise `TypeError`, since the joined row would be the row of neither verb. `-` reads the paths of its right side alone, so it takes an answer of any row type and keeps the left side's rows whole. A `Ranking` joined with `&`, `|` or `-` answers a plain `Rows[SearchHit]`: `legs` and `lexical_stats` describe one search, so a join carries neither.

```python
listed = fs.ls("/docs")
gone = fs.delete("/docs/a.md")
print((listed - gone).paths)
```

```text
('/docs/b.md',)
```

::: vfs.Row

::: vfs.EntryRow

::: vfs.Change

::: vfs.ChangeStatus

::: vfs.EdgeChange

::: vfs.GrepHit

::: vfs.GrepLine

::: vfs.SearchHit

::: vfs.SearchRegion

::: vfs.Ranking

::: vfs.VersionRow

::: vfs.Versions

## What a Walk Returns

`traverse` returns a `Graph`. A walk starts from one or more entries and follows the edges between entries. An edge is a typed link from one entry to another. A `Graph` holds what the walk reached, in two tuples.

- `nodes` holds one `Node` for each entry the walk reached, the starts among them. A `Node` is an entry row with a `depth`: how many edges the walk crossed to reach the entry from the nearest start. A start has the depth 0.
- `edges` holds one `EdgeRow` for each edge among those nodes. An `EdgeRow` names its edge by its `source`, its `type` and its `target`. Its `weight` and `distance` are the edge's own, and `None` on an edge made without them.

Nodes and edges are kept apart, so a node is never mistaken for an edge. Read `nodes` for the entries and `edges` for the links. `paths` is each node's path, once, in the order of the nodes. It is what the next call takes as `paths=`.

```python
from vfs import EdgeRow, Graph, Node
```

```python
fs.write(path="/docs/c.md", content="See the refund policy.\n")
fs.mkedge(
    source="/docs/c.md", target="/docs/b.md",
    edge_type="links",
)
walked = fs.traverse("inbound", path="/docs/b.md")
for node in walked.nodes:
    print(node.depth, node.path)
for edge in walked.edges:
    print(edge.source, edge.type, edge.target)
print(walked.paths)
```

```text
0 /docs/b.md
1 /docs/c.md
/docs/c.md links /docs/b.md
('/docs/b.md', '/docs/c.md')
```

A `Graph` is not an answer of rows. It has no `rows` and no length, and `&`, `|` and `-` are not defined on it. `Graph.merge` joins several walks into one. Two nodes of one path become one node, and an edge that two walks both crossed is kept once.

```python
again = fs.traverse("outbound", path="/docs/c.md")
both = Graph.merge([walked, again])
print(len(both.nodes), len(both.edges))
```

```text
2 1
```

An `EdgeChange`, the row of `mkedge` and `rmedge`, is an `EdgeRow` with the `status` of the change.

::: vfs.Graph

::: vfs.Node

::: vfs.EdgeRow

## What a Rights Verb Returns

The six rights verbs return a `Grants`: `grant`, `revoke`, `grants`, `set_posture`, `add_member` and `remove_member`. A grant gives one person or one group a level of access at a path and everything beneath it. A membership puts a person or a group in a group. [Access Levels](../access-levels.md) says how the two decide what a caller may do.

A `Grants` has three fields, and each verb fills the ones it is about.

- `grants` holds one `Grant` for each grant the call wrote, removed or listed. `grant`, `revoke`, `grants` and `set_posture` fill it. A `Grant` says who holds it in `principal_id`, where in `path_prefix`, and what in `level`. A posture is the level everyone holds, and it is a `Grant` whose `principal_id` is `*`.
- `members` holds one `Membership` for each member the call added or removed. `add_member` and `remove_member` fill it. A `Membership` names the member in `principal_id` and the group in `group_id`.
- `relabel` holds a `RelabelReport`. `set_posture` fills it. Each entry stores the level everyone holds at its path, and a posture change rewrites that level on the entries beneath the path. The rewrite is the relabel. The report counts the entries it changed in `rows`, the updates it ran in `statements` and the chunks it committed in `transactions`.

A field the verb does not fill is `None`, and never an empty tuple. An empty `grants` is a listing that found no grant. A `Grants` holds no rows and has no length, since a grant is not an entry.

```python
from vfs import Grant, Grants, Membership, RelabelReport
```

```python
from vfs import Authority

system = Authority.system()
given = fs.grant("/docs", "ada", "read", authority=system)
grant = given.grants[0]
print(grant.principal_id, grant.path_prefix, grant.level)
print(given.members)
joined = fs.add_member("group:eng", "ada", authority=system)
member = joined.members[0]
print(member.principal_id, member.group_id)
print(joined.grants)
```

```text
ada /docs read
None
ada group:eng
None
```

::: vfs.Grants

::: vfs.Grant

::: vfs.Membership

::: vfs.RelabelReport

## What an Index Pass Returns

`rebuild` and `refresh` are the two index passes of a storage backend, and each returns a `Maintenance`. Its `rendering` is a `RenderingReport`: how many files that are not text the pass rendered to text, counted by how each rendering ended. Its `embedding` is an `EmbeddingReport`: how many chunks the pass turned into vectors, and with which model. Its `retention` is a `RetentionReport`: how many expired deleted roots, orphaned entries, and expired trash-history file rows a completed `rebuild` removed, and when the pass ran (`None` on `refresh`). `rendering` is `None` when the pass found nothing to render. `embedding` is `None` when the storage has no embedder, or when the pass did not reach that step. A `Maintenance` holds no rows and has no length.

A pass that had trouble with a parse says so in one record among its `errors`, whose `data` holds `"leg": "grammar"`. The pass still succeeds, and every file is still found by `grep` and `search`. The record is one of two.

- **Some parses failed.** The kind is `budget_exhausted` and the severity `info`. `failed` counts them, and `by` counts them by language and cause, as in `{"yaml:died": 2, "links:reads": 1}`. The language is `links` for the references of a Markdown file and `notebook` for a notebook. A file whose parse failed is split as plain text, or gives no references, until its text changes.
- **The host could start no process to parse in.** The kind is `unavailable` and the severity `warning`. `unparsed` counts the files split as plain text without references, and `reason` says why no process started. The next `rebuild` on a host that can start one splits them again.

```python
from vfs import (
    EmbeddingReport,
    Maintenance,
    RenderingReport,
    RetentionReport,
)
```

::: vfs.Maintenance

::: vfs.RenderingReport

::: vfs.EmbeddingReport

::: vfs.RetentionReport

## What a Program Returns

`cli` and `exec` return a `Run`: what was printed and how it exited. Its `success` says whether the line or the thing was run as written, and `exit_code` says how it fared, so a program that ran and exited 1 is `success=True` with `exit_code=1`. A `Run` holds no rows and has no length. `statuses` and `fuel_used` are a line's, and `exec` leaves them empty and 0. [The Shell](../shell.md) says how a line runs.

```python
from vfs import Run, SavedBlock, SavedStream
```

::: vfs.Run

A `cli` or an `exec` made through a [session](../glossary.md#session) returns at most 32,768 characters of its two streams. A stream past its share keeps its first whole lines and one marker line, and the whole stream is saved as a file in the [session folder](../glossary.md#session-folder). `Run.saved` names each saved stream with a `SavedStream` and each binary block saved from a connected server's tool reply with a `SavedBlock`.

::: vfs.SavedStream

::: vfs.SavedBlock

## The Text of an Answer

`str(answer)` is the whole text of an answer. It holds the rows as the verb arranges them, then a note naming a projected field that no row filled, then the `more: after=` line of a listing page that goes on, then the errors. Nothing bounds it. One `read` of a large file, or one `grep` across a tree, can print more than a context window holds.

`answer.to_str(budget=N)` keeps the text within `N` characters. The text is cut at the end of a line, never inside one, and one line follows what was kept. That line is the marker. It says how many characters were left out, how many rows remain, and which arguments of the verb narrow the call. A row cut part way counts as a row that remains.

```python
from vfs import EntryRow, Path, Rows

paths = [Path(f"/docs/file-{i:02d}.md") for i in range(20)]
rows = [EntryRow(path=path, kind="file") for path in paths]
answer = Rows[EntryRow](ops=("ls",), rows=rows)
text = answer.to_str(budget=200)
assert len(text) <= 200
```

```text
/docs/file-00.md
/docs/file-01.md
/docs/file-02.md
/docs/file-03.md
/docs/file-04.md
/docs/file-05.md
[output truncated: 238 characters removed, 14 rows remaining; set limit, or list a subdirectory]
```

The budget cuts only the rows. The note, the `more:` line and the errors are never cut, because an error left out would make a partial failure read as a success. So the text is within the budget whenever the marker and those parts fit inside it, and it is never longer than the whole text. A text within the budget is returned whole, with no marker.

The errors grow with the distinct failures of the call, and no budget bounds them. `to_str(max_errors=M)` rolls them up as the wire rolls them when they number more than `M`. Each kind of failure then prints at most two lines: its first error, and one line that counts the rest. The answer's own errors are unchanged.

A listing page cut by the budget prints a `more: after=` key that skips no row the text left out. Passed on as `after`, the key resumes the listing. It may show again a row the text already showed, as a tree can, but it never loses one. When not even the first row fits, the page prints no `more:` line, and the marker's hint says how to narrow the call.

A `Run` is cut the same way, by the lines the program printed, and each of its two streams is cut by itself. A stream of at most half the budget is kept whole and the other takes the rest, so a short standard error is shown beside a long standard output. A stream past its share keeps the lines that fit and then its own marker, and every fact follows. Where `Run.saved` names the file that holds a stream, its marker ends with the path, as "stdout is saved whole in /tmp/ann/thread-7/output/k5v2p7m3q4x4c3d2n6b2r7t5wa.stdout.txt", and counts against that file. Where nothing was saved, the marker of a `cli` line ends with "nothing was saved: narrow the command or redirect it to a file", and the marker of an `exec` with "nothing was saved".

The declared budget is 32,768 characters. A caller opts in by passing `budget=32_768`.

## What an Error Says

A `ResultError` names what went wrong with an `ErrorKind`, how much to trust the rest of the result with a `Severity`, and whether trying again can help with a `RetryClass`.

```python
from vfs import ErrorKind, RetryClass, Severity
```

::: vfs.ErrorKind

::: vfs.Severity

::: vfs.RetryClass
