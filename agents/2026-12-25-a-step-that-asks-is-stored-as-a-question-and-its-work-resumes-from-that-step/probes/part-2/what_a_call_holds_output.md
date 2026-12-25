# The output of `what_a_call_holds.py`

Run on 2026-12-25 at `0b0dbfda` with `timeout 200 uv run python what_a_call_holds.py`, on SQLite in memory.

```text
read: ok, ok; no row for []; rows not held []
    path (path): str; columns (str_set): frozenset[str]; range (range): tuple[int]; verify (bool): bool; paths (path_seq): list[str]
write: ok, ok; no row for []; rows not held []
    entries (entries): list[Entry]; if_absent (bool): bool; append (bool): bool; parents (bool): bool; path (path): str; content (str): str; if_vid (vid): str; data (bytes): bytes
edit: ok, ok; no row for []; rows not held []
    path (path): str; old (str): str; new (str): str; replace_all (bool): bool; edits (edits): list[EditOperation]
delete: ok; no row for []; rows not held []
    path (path): str; cascade (bool): bool
restore: ok; no row for []; rows not held []
    path (path): str; parents (bool): bool
destroy: Not found; no row for []; rows not held []
    path (path): str
accept_body: ok; no row for []; rows not held []
    path (path): str
stat: ok; no row for []; rows not held []
    path (path): str
versions: ok; no row for []; rows not held []
    path (path): str
mkdir: ok; no row for []; rows not held []
    path (path): str; parents (bool): bool; exist_ok (bool): bool
mkedge: ok; no row for []; rows not held []
    edges (edges): list[Edge]; provenance (str): str
rmedge: ok; no row for []; rows not held []
    source (path): str; target (path): str; edge_type (str): str
move: ok; no row for []; rows not held []
    src (path): str; dest (path): str; replace (bool): bool
copy: ok, ok; no row for []; rows not held []
    src (path): str; dest (path): str; replace (bool): bool; copies (pairs): list[TwoPathOperation]
chmod: ok; no row for []; rows not held []
    path (path): str; executable (bool): bool
ls: ok; no row for []; rows not held []
    path (path): str
tree: ok; no row for []; rows not held []
    path (path): str
glob: ok; no row for []; rows not held []
    pattern (str): str; ext (str_seq): tuple[]; ext_not (str_seq): tuple[]; globs_not (str_seq): tuple[]; case_mode (str): str
grep: ok; no row for []; rows not held []
    pattern (str): str; ext (str_seq): tuple[]; ext_not (str_seq): tuple[]; globs (str_seq): tuple[]; globs_not (str_seq): tuple[]; case_mode (str): str; fixed_strings (bool): bool; word_regexp (bool): bool; invert_match (bool): bool; before_context (int): int; after_context (int): int; output_mode (str): str; allow_scan (bool): bool
search: ok; no row for []; rows not held []
    query (str): str; limit (int): int; ext (str_seq): tuple[]; ext_not (str_seq): tuple[]; globs (str_seq): tuple[]; globs_not (str_seq): tuple[]
traverse: ok; no row for []; rows not held []
    path (path): str; method (str): str; depth (int): int; edge_types (str_seq): tuple[]; edge_types_not (str_seq): tuple[]; minimal (bool): bool; limit (int): int
exec: Timed out: the line's deadline passed; no row for []; rows not held []
    path (path): str; args (str_seq): tuple[str]; cwd (path): Path; env (str_map): dict[str:str]
grant: ok; no row for []; rows not held []
    path (path): str; principal (str): str; level (str): str
revoke: ok; no row for []; rows not held []
    path (path): str; principal (str): str
grants: ok; no row for []; rows not held []
    path (path): str
set_posture: ok; no row for []; rows not held []
    path (path): str; posture (str): str
add_member: ok; no row for []; rows not held []
    group (str): str; member (str): str; path (path): str
remove_member: ok; no row for []; rows not held []
    group (str): str; member (str): str; path (path): str
== an exec whose arguments hold a tuple
['Invalid: count: words: value_type'] | reached _admit: False
== paths that hold a character that hides text
'/a\nb' Path contains control character: U+000A
'/a\x1bb' Path contains control character: U+001B
'/a\u202eb' Path contains disallowed format/bidi character: U+202E
'/a\u2028b' Path contains disallowed format/bidi character: U+2028
```
