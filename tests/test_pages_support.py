"""Unit tests for the Markdown reference-page parser, schema comparator, formatter, and SQL runner."""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Float, Index, Integer, MetaData, String, Table
from sqlalchemy.ext.asyncio import create_async_engine
from ulid import ULID

from tests.support.pages import (
    BindValue,
    Fence,
    SqlResult,
    as_shown,
    disagreements,
    engine_tag,
    extract_bind_names,
    fences,
    run_page,
    run_python_fences,
    split_sql,
    tables_on,
    type_word,
    ulid_from_raw,
)
from vfs.models.rows import BytewiseString, ULIDKey


def _sample_tables() -> tuple[MetaData, Table, Table]:
    metadata = MetaData()
    calls = Table(
        "sample_calls",
        metadata,
        Column("call_id", ULIDKey(), primary_key=True),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("elapsed_ns", BigInteger, nullable=True),
        Column("verb", String(32), nullable=False),
        Column("actor", BytewiseString(255), nullable=False),
        Column("clipped", Boolean, nullable=False),
        Index("ix_sample_calls_actor", "actor", "started_at"),
    )
    subjects = Table(
        "sample_subjects",
        metadata,
        Column("call_id", ULIDKey(), primary_key=True),
        Column("principal_id", BytewiseString(255), primary_key=True),
        Column("seq", Integer, nullable=False),
    )
    return metadata, calls, subjects


_VALID_PAGE = """\
# Sample Record

## `sample_calls`

One row per call.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `call_id` | id, key | no | The call id. |
| `started_at` | time | no | When it started. |
| `elapsed_ns` | big integer | yes | Wall duration. |
| `verb` | text | no | The verb name. |
| `actor` | text | no | Who called. |
| `clipped` | boolean | no | Whether clipped. |

## `sample_subjects`

One row per subject.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `call_id` | id, key | no | The call id. |
| `principal_id` | text, key | no | Subject principal. |
| `seq` | integer | no | Ordinal number. |

## Indexes

| Index | Table | Columns |
|---|---|---|
| the key | `sample_calls` | `call_id` |
| `ix_sample_calls_actor` | `sample_calls` | `actor`, `started_at` |
| the key | `sample_subjects` | `call_id`, `principal_id` |
"""


def test_tables_and_headings_inside_fences_are_ignored() -> None:
    """Markdown tables and headings inside backtick or tilde fences are not parsed as page structure."""
    page = """\
# Title

## Real Heading

```markdown
## Fake Heading Inside Backticks

| Col | Type |
|---|---|
| `x` | text |
```

~~~text
### Fake Heading Inside Tildes
| A | B |
|---|---|
| 1 | 2 |
~~~

````markdown
```sql
SELECT 99;
```

## Fake Heading Inside Four Backticks

| Col | Type |
|---|---|
| `z` | text |
````

```sql
SELECT 1;
```

## Real Table

| Col | Val |
|---|---|
| `a` | one |
"""
    parsed_fences = fences(page)
    assert [(item.language, item.heading, item.skipped) for item in parsed_fences] == [
        ("markdown", "Real Heading", False),
        ("text", "Real Heading", False),
        ("markdown", "Real Heading", False),
        ("sql", "Real Heading", False),
    ]
    assert tables_on(page) == {"Real Table": [["`a`", "one"]]}


def test_skip_marker_applies_only_to_next_fence_and_resets_on_heading() -> None:
    """<!-- skip: next --> marks only the following fence under the same heading."""
    page = """\
# Page

## First

<!-- skip: next -->

```sql
SELECT 1;
```

```sql
SELECT 2;
```

## Orphaned Skip

<!-- skip: next -->

## Next Heading

```sql
SELECT 3;
```
"""
    parsed = fences(page)
    assert [(item.heading, item.skipped, item.body) for item in parsed] == [
        ("First", True, "SELECT 1;"),
        ("First", False, "SELECT 2;"),
        ("Next Heading", False, "SELECT 3;"),
    ]


def test_as_shown_formats_null_booleans_padding_and_empty_rows() -> None:
    """as_shown renders NULL, true, false, padded columns, stripped trailing spaces, and empty row sets."""
    rendered = as_shown(
        ("verb", "path", "ok", "clipped"),
        [
            ("read", "/a.md", True, False),
            ("write", None, False, True),
        ],
    )
    assert rendered == "\n".join(
        [
            "verb  | path  | ok    | clipped",
            "------+-------+-------+--------",
            "read  | /a.md | true  | false",
            "write | NULL  | false | true",
        ]
    )
    empty = as_shown(("a", "bb"), [])
    assert empty == "a | bb\n--+---"


def test_sql_scanner_handles_literals_comments_casts_and_multi_statements() -> None:
    """Single-pass scanning ignores semicolons and colons inside literals/comments and Postgres casts."""
    sql = """\
-- alice's query; ignores :fake_in_comment
SELECT id::uuid, 'value; with -- and :fake_in_str and ''quoted'''
  FROM items
 WHERE id = :real_id
   AND call_id = :CallId
   AND parent_id = :callId2
   AND label = 'group:eng';
DELETE FROM items WHERE id = :other_id;
-- trailing comment only
"""
    assert len(split_sql(sql)) == 2
    assert extract_bind_names(sql) == {"real_id", "CallId", "callId2", "other_id"}
    assert split_sql("-- comment only\n   \n") == []
    assert engine_tag(Fence("sql", "-- Postgres\nSELECT 1;", "H", False)) == "Postgres"
    assert engine_tag(Fence("sql", "\n-- SQLite\nSELECT 1;", "H", False)) == "SQLite"
    assert engine_tag(Fence("sql", "SELECT 1;", "H", False)) is None


def test_type_word_and_ulid_from_raw_edge_cases() -> None:
    """type_word refuses unsupported types and naive DateTime; ulid_from_raw handles UUID, bytes, and str."""
    naive_col = Column("ts", DateTime(timezone=False))
    float_col = Column("score", Float)
    assert "naive DateTime" in type_word(naive_col)
    assert "no word for" in type_word(float_col)

    sample = ULID()
    assert ulid_from_raw(str(sample)) == str(sample)
    assert ulid_from_raw(sample.bytes) == str(sample)
    assert ulid_from_raw(bytearray(sample.bytes)) == str(sample)
    assert ulid_from_raw(memoryview(sample.bytes)) == str(sample)
    assert ulid_from_raw(UUID(bytes=sample.bytes)) == str(sample)
    with pytest.raises(TypeError):
        ulid_from_raw(12345)


def test_disagreements_catches_every_schema_and_index_drift() -> None:
    """Every column, metadata, description, and index mutation produces a diagnostic."""
    _, calls, subjects = _sample_tables()
    live = (calls, subjects)
    assert disagreements(_VALID_PAGE, live) == []

    # Missing table and extra vfs_* table.
    missing_table = _VALID_PAGE.replace("## `sample_subjects`", "## `other_table`")
    assert any("has no table of its columns" in msg for msg in disagreements(missing_table, live))

    extra_vfs_table = (
        _VALID_PAGE + "\n## `vfs_phantom`\n\n"
        "| Column | Type | Null | What it holds |\n"
        "|---|---|---|---|\n"
        "| `id` | id | no | Ghost. |\n"
    )
    assert any("vfs_phantom" in msg for msg in disagreements(extra_vfs_table, live))

    # Missing column, extra column, duplicate column, short row, reordered columns.
    removed_col = _VALID_PAGE.replace("| `elapsed_ns` | big integer | yes | Wall duration. |\n", "")
    assert any("sample_calls.elapsed_ns" in msg for msg in disagreements(removed_col, live))

    renamed_col = _VALID_PAGE.replace("| `verb` | text | no |", "| `op` | text | no |")
    msgs = disagreements(renamed_col, live)
    assert any("sample_calls.verb" in msg for msg in msgs) and any("sample_calls.op" in msg for msg in msgs)

    dup_col = _VALID_PAGE.replace(
        "| `verb` | text | no | The verb name. |",
        "| `verb` | text | no | The verb name. |\n| `verb` | text | no | Duplicate. |",
    )
    assert any("more than once" in msg for msg in disagreements(dup_col, live))

    short_row = _VALID_PAGE.replace("| `verb` | text | no | The verb name. |", "| `verb` | text |")
    assert any("expected 4" in msg for msg in disagreements(short_row, live))

    reordered = _VALID_PAGE.replace(
        "| `verb` | text | no | The verb name. |\n| `actor` | text | no | Who called. |",
        "| `actor` | text | no | Who called. |\n| `verb` | text | no | The verb name. |",
    )
    assert any("another order" in msg for msg in disagreements(reordered, live))

    # Wrong type, wrong null rule, dropped key, empty description.
    wrong_type = _VALID_PAGE.replace("| `elapsed_ns` | big integer |", "| `elapsed_ns` | integer |")
    assert any("sample_calls.elapsed_ns" in msg for msg in disagreements(wrong_type, live))

    wrong_null = _VALID_PAGE.replace("| `elapsed_ns` | big integer | yes |", "| `elapsed_ns` | big integer | no |")
    assert any("null" in msg for msg in disagreements(wrong_null, live))

    dropped_key = _VALID_PAGE.replace("| `principal_id` | text, key |", "| `principal_id` | text |")
    assert any("sample_subjects.principal_id" in msg for msg in disagreements(dropped_key, live))

    empty_desc = _VALID_PAGE.replace(
        "| `clipped` | boolean | no | Whether clipped. |", "| `clipped` | boolean | no | |"
    )
    assert any("says nothing" in msg for msg in disagreements(empty_desc, live))

    # Index table missing, duplicate index, short index row, wrong columns, extra index.
    no_indexes = _VALID_PAGE.split("## Indexes")[0]
    assert any("has no index table" in msg for msg in disagreements(no_indexes, live))

    dup_idx = _VALID_PAGE + "| `ix_sample_calls_actor` | `sample_calls` | `actor`, `started_at` |\n"
    assert any("more than once" in msg for msg in disagreements(dup_idx, live))

    short_idx = _VALID_PAGE + "| `ix_short` | `sample_calls` |\n"
    assert any("expected 3" in msg for msg in disagreements(short_idx, live))

    wrong_idx = _VALID_PAGE.replace("`actor`, `started_at`", "`actor`")
    assert any("ix_sample_calls_actor" in msg for msg in disagreements(wrong_idx, live))

    extra_idx = _VALID_PAGE + "| `ix_ghost` | `sample_calls` | `verb` |\n"
    assert any("ix_ghost" in msg for msg in disagreements(extra_idx, live))


async def test_run_page_isolates_dml_savepoints_and_reports_every_failure_mode() -> None:
    """run_page rolls back DML savepoints and catches width, empty, duplicate, bind, shown, check, and skip errors."""
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.exec_driver_sql("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
            await conn.exec_driver_sql("INSERT INTO items (id, name) VALUES (1, 'alpha'), (2, 'beta')")

        good_page = """\
# Queries

### Remove one

```sql
DELETE FROM items WHERE id = :target;
```

### Still two rows

```sql
SELECT id, name FROM items ORDER BY id;
```

```text
id | name
---+------
1  | alpha
2  | beta
```
"""
        async with engine.connect() as conn:
            checks = {"Remove one": lambda outcome: outcome.rowcounts == (1,)}
            binds = {"target": BindValue(1)}
            assert await run_page(conn, good_page, binds, checks, {}) == []

            # Bad cases exercised on the same intact table.
            bad_page = f"""\
# Bad Queries

### Wide line

```sql
SELECT '{"x" * 70}' AS wide;
```

### Empty sql

```sql
-- nothing executable here
```

### Duplicate same engine

```sql
SELECT 1 AS n;
```

```sql
SELECT 2 AS n;
```

```text
n
-
1
```

### Missing bind

```sql
SELECT :missing_param AS v;
```

### Unnamed skip

<!-- skip: next -->

```sql
SELECT 1;
```

### Blank skip reason

<!-- skip: next -->

```sql
SELECT 1;
```

### Heading boundary

```sql
SELECT 1 AS a;
```

### Next heading with text

```text
a
-
1
```

### Heading boundary

```text
a
-
1
```

### Delete with shown result

```sql
DELETE FROM items WHERE id = :target;
```

```text
id
--
1
```

### Wrong shown

```sql
SELECT id, name FROM items ORDER BY id;
```

```text
id | name
---+------
1  | wrong
```

### Failing check

```sql
SELECT count(*) FROM items;
```
"""

            def _always_false(_outcome: SqlResult) -> bool:
                return False

            failures = await run_page(
                conn,
                bad_page,
                binds,
                {"Failing check": _always_false, "Unused check": lambda _: True},
                {"Blank skip reason": "   "},
            )
            joined = "\n".join(failures)
            assert "exceeds 64" in joined
            assert "no executable statement" in joined
            assert "more than one sql fence targets SQLite" in joined
            assert "missing_param" in joined
            assert "Unnamed skip: marked as not run, and no reason is given for it" in joined
            assert "Blank skip reason: marked as not run, and no reason is given for it" in joined
            assert "Heading boundary: shows no result and no check" in joined
            assert "Delete with shown result: shows a text result, but the statement returned no rows" in joined
            assert "Wrong shown: on SQLite the rows are not the rows the page shows" in joined
            assert "Failing check: on SQLite the rows are not what the check expects" in joined
            assert "Unused check: a check is named and no fence of that heading ran" in joined
    finally:
        await engine.dispose()


def test_run_python_fences_shares_namespace_and_reports_errors() -> None:
    """run_python_fences runs non-skipped python fences in order and reports raises and wide lines."""
    ok_page = """\
# Py

```python
x = 40
```

```python
assert x + 2 == 42
```
"""
    assert run_python_fences(ok_page) == []

    bad_page = f"""\
# Bad Py

## Raising

```python
_ = "{"a" * 70}"
raise ValueError("boom")
```
"""
    errors = run_python_fences(bad_page)
    assert any("exceeds 64" in msg for msg in errors)
    assert any("ValueError" in msg for msg in errors)
