"""The complexity ledger, derived from a diff: constants added or changed, schema objects, loosened pins."""

from __future__ import annotations

from ..ledger import constants_in, loosened_in, schema_in

PYTHON_DIFF = """\
diff --git a/src/vfs/a.py b/src/vfs/a.py
--- a/src/vfs/a.py
+++ b/src/vfs/a.py
@@ -10,2 +10,4 @@ def f():
-RIGHTS_CACHE = 1_024
+RIGHTS_CACHE = 16_384
+_INLINE_OPEN_LIMIT = 8
+_COPY_TUPLES_PAGE: Final = 20_000
+    LOCAL_NAME = 3
+NAME = "text"
@@ -40,0 +43,2 @@
+grants = Table("vfs_grants", meta)
+Index("ix_grants", grants.c.path)
"""

RUST_DIFF = """\
diff --git a/crates/vfs-core/src/glob.rs b/crates/vfs-core/src/glob.rs
--- a/crates/vfs-core/src/glob.rs
+++ b/crates/vfs-core/src/glob.rs
@@ -1,0 +2,3 @@
+const PARALLEL_THRESHOLD: usize = 16;
+pub(crate) const MASK: u64 = 0x517c_c1b7;
+        const K: u64 = 3;
"""

TEST_DIFF = """\
diff --git a/tests/test_rights.py b/tests/test_rights.py
--- a/tests/test_rights.py
+++ b/tests/test_rights.py
@@ -2440,2 +2440,2 @@ def test_ls():
-    assert counter.statements == 3
+    assert counter.statements <= 3
-    assert len(rows) == 2
+    assert len(rows) == 2 or len(rows) == 3
"""


def test_module_level_numeric_constants_are_listed_with_their_line() -> None:
    found = [(c.path, c.line, c.name, c.change) for c in constants_in(PYTHON_DIFF + RUST_DIFF)]
    assert found == [
        ("src/vfs/a.py", 10, "RIGHTS_CACHE", "changed"),
        ("src/vfs/a.py", 11, "_INLINE_OPEN_LIMIT", "added"),
        ("src/vfs/a.py", 12, "_COPY_TUPLES_PAGE", "added"),
        ("crates/vfs-core/src/glob.rs", 2, "PARALLEL_THRESHOLD", "added"),
        ("crates/vfs-core/src/glob.rs", 3, "MASK", "added"),
    ]


def test_tables_and_indexes_are_counted_net() -> None:
    assert schema_in(PYTHON_DIFF) == {"tables": 1, "indexes": 1}


def test_an_equality_pin_turned_into_a_bound_is_listed() -> None:
    found = [(c.path, c.line) for c in loosened_in(TEST_DIFF)]
    assert found == [("tests/test_rights.py", 2440)]
