# Hand One Search to the Next

This guide shows how to chain `glob`, `grep`, `search`, `traverse` and `read` in Python, so that each call looks only at what the call before it found. Use it when no single verb answers the question, such as "which of the files with a security note are about token expiry". It is the Python twin of [Find Things in Steps](find-things-in-steps.md), which does the same in one line of the shell.

**Every answer that finds entries has `paths`, and the next call takes `paths=`.** That is the whole of it. `answer.paths` is a tuple of the paths of the answer's rows, in the answer's order. For a `traverse` it is the paths of the entries the walk reached. Pass it to the next verb as `paths=`.

**A call takes paths, never rows.** The second call reads what it needs from the store itself, under the caller's rights. Nothing of the first answer rides along: not its scores, not its matched lines.

## Before You Begin

You need Python 3.11 or later with `vfs-py` installed.

The examples use seven small files, three links between them, and an agent named Scout. Create them once.

```python
from vfs import Authority, Principal, VirtualFileSystem

fs = VirtualFileSystem()
system = Authority.system()
files = {
    "/docs/refunds.md": (
        "Refund policy\nA refund is paid within 30 days.\n"
    ),
    "/docs/billing.md": "Billing\nSee the refund policy.\n",
    "/docs/sessions.md": (
        "Session design\nA token expiry of one hour.\n"
    ),
    "/docs/outage.md": (
        "Outage postmortem\n"
        "TODO(security): rotate the token.\n"
    ),
    "/docs/faq.md": "VAT: yes\n",
    "/repo/auth.py": (
        "# TODO(security): check the token expiry\n"
    ),
    "/repo/pay.py": "# refund helper\n",
}
for path, content in files.items():
    fs.write(
        path=path, content=content, parents=True,
        authority=system,
    )
links = [
    ("/docs/billing.md", "/docs/refunds.md"),
    ("/docs/outage.md", "/docs/billing.md"),
    ("/repo/pay.py", "/docs/refunds.md"),
]
for source, target in links:
    fs.mkedge(
        source=source, target=target, edge_type="links",
        authority=system,
    )
fs.grant("/", "scout", "read_write", authority=system)
scout = Authority.of(Principal("scout", kind="service"))
```

Each `python` block below runs after this one. The `text` block after it shows what it prints.

## Five Uses

### 1. Rank the Files That Hold a Marker

`grep` finds the files that hold an exact text. `search` then ranks those files, and only those, by what they are about.

```python
marked = fs.grep(
    "TODO(security)", fixed_strings=True,
    output_mode="files", authority=scout,
)
ranked = fs.search(
    "token expiry", paths=marked.paths, authority=scout,
)
print(*ranked.paths, sep="\n")
```

```text
/repo/auth.py
/docs/outage.md
```

The first call hands on the two files that hold the marker. `/docs/sessions.md` is about token expiry too, and it is left out, because it was not handed on.

### 2. Find the Matching Lines of Ranked Files

`search` finds the best files. `grep` then reads those files alone.

```python
hits = fs.search(
    "refund policy", paths=("/docs",), limit=3,
    authority=scout,
)
lines = fs.grep("30 days", paths=hits.paths, authority=scout)
for row in lines.rows:
    for line in row.lines or ():
        print(f"{row.path}:{line.number}:{line.content}")
```

```text
/docs/refunds.md:2:A refund is paid within 30 days.
```

The rows of `lines` are the rows of a `grep`. They hold the matched lines and no score. To keep a score beside a line, keep `hits` and look the path up in it.

### 3. Read What Was Found

`read` takes many paths in one call. So do `stat`, `ls`, `edit`, `delete`, `restore` and `chmod`.

```python
bodies = fs.read(paths=lines.paths, authority=scout)
for row in bodies.rows:
    print(row.path, len(row.content or ""))
```

```text
/docs/refunds.md 47
```

A verb that takes `paths=` takes `path=` for one entry, and exactly one of the two.

### 4. See What Links to the Best Matches

`traverse` starts a walk from each path it is handed.

```python
best = fs.search(
    "refund policy", paths=("/docs",), limit=2,
    authority=scout,
)
walked = fs.traverse(
    "inbound", paths=best.paths, authority=scout,
)
for node in walked.nodes:
    print(node.depth, node.path)
for edge in walked.edges:
    print(edge.source, "->", edge.target)
```

```text
0 /docs/billing.md
0 /docs/refunds.md
1 /docs/outage.md
1 /repo/pay.py
/docs/billing.md -> /docs/refunds.md
/docs/outage.md -> /docs/billing.md
/repo/pay.py -> /docs/refunds.md
```

A walk answers with a `Graph`, which holds nodes and edges and no rows. Its `nodes` are the files the walk reached. Each has a `depth`, the number of links between it and the nearest start, so the two starts are at 0 and the two files that link to them are at 1. Its `edges` are the links among those files.

A `Graph` has `paths` as every finding answer does: the path of each node, once. Hand `walked.paths` to the next call. A `Graph` has no length, so ask `walked.nodes` whether the walk reached anything.

### 5. Use a Pattern the Index Cannot Serve

`grep` answers from an index of the text. A pattern with no fixed text in it, such as `\w+`, gives the index nothing to look up, and `grep` refuses it. This holds for a call that is handed paths as for any other.

```python
refused = fs.grep(r"\w+", paths=hits.paths, authority=scout)
print(refused.success, refused.errors[0].kind.value)
scanned = fs.grep(
    r"\w+", paths=hits.paths, allow_scan=True,
    authority=scout,
)
print(scanned.success, len(scanned))
```

```text
False vfs.invalid.unindexable_pattern
True 2
```

`allow_scan=True` tells `grep` to read every file it was handed. That is a sound thing to ask when the files are the few a step before found. It is a costly thing to ask over a whole store.

## When the Step Before Found Nothing

**A step that is handed no paths finds nothing.** A step that found nothing hands on an empty `paths`. The next step then looks nowhere: it answers no row and no error, and it asks no storage.

```python
found = fs.glob("*.nothing", authority=scout)
narrow = fs.grep("refund", paths=found.paths, authority=scout)
print(len(found), len(narrow), narrow.success)
```

```text
0 0 True
```

This holds for every verb that takes `paths`. `glob`, `grep` and `search` take them as the places to look beneath. `read`, `stat`, `ls`, `edit`, `delete`, `restore`, `chmod` and `traverse` take them as the entries to act on. In both cases no paths is nothing to do, so a chain of steps never widens because one of them came back empty.

To look everywhere, leave `paths` out, or pass `None`.

```python
wide = fs.grep("refund", authority=scout)
print(len(wide))
```

```text
3
```

Do not write `if found:`. The truth of an answer raises `TypeError`, because an answer with no rows and an answer that failed are different things. Write `found.success` to ask whether the call worked and `len(found)` to ask whether it found anything.

## When a Path Is Gone

A path that was there for the first call may be gone by the second. The second call reports it and still answers for the rest: its `errors` hold one `not_found` for each missing path, and `success` is false. The rows of the paths that are there are in the answer as usual.

## Where to Go Next

[Results](../reference/python-api/results.md) describes an answer, its `paths` and its rows. [Find Things in Steps](find-things-in-steps.md) is the same chaining in one line of the shell.
