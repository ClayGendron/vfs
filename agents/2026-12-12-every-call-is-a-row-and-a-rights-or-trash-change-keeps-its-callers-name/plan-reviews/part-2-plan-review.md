# Plan review: part 2 — principal name admission

Review of [`plans/part-2-plan.md`](../plans/part-2-plan.md) against [part 2's specification](../part-2-a-principal-name-is-one-every-engine-stores-and-every-listing-prints-on-one-line.md), [the parent plan](../plan.md), [part 9's documentation rules](../part-9-three-pages-list-every-column-and-a-test-holds-each-page-to-its-tables-and-its-queries.md), and the live tree at `e1a5c77f` on 2026-12-12.

## Verdict

Not yet: three High findings block the build (one missed existing test that fails under the edge-space rule, a SQLite NUL-truncation defect in the planned `authority.md` audit query, and one omitted name-holding table in that query), and five Medium gaps need concrete specification before code is written.

## High

### H1. Existing test `tests/test_command_line.py:28` breaks under the leading/trailing-space rule and is absent from the plan

- **Evidence (READ):** `tests/test_command_line.py:28` asserts:
  ```python
  assert {subject.sub for subject in parse_principal_authority(" alice ").subjects} == {" alice "}
  ```
  `src/vfs/command_line.py:142` validates non-`system`/non-`anon` `--as` values through `principal_id(as_principal)`. Under part 2 decisions 1 and 3, `principal_id` calls `lawful_name`, which refuses leading and trailing `U+0020` spaces, so `parse_principal_authority(" alice ")` will raise `ValueError`. `plans/part-2-plan.md:13-22` ("Files changed"), `:73-78` ("Impact on existing tests"), and `:98-104` ("Verification gate for part 2") omit `tests/test_command_line.py` entirely, asserting that only two existing tests (`tests/test_authority.py:361-372` and `tests/base/test_history.py:141-148`) need updates. Because `tests/test_command_line.py` is also omitted from the targeted pytest run (`plans/part-2-plan.md:100`), this regression would escape local verification and fail CI.
- **Remediation:** Add `tests/test_command_line.py` to "Files changed", "Impact on existing tests", and the verification gate. Update `tests/test_command_line.py:28` to assert that `parse_principal_authority(" alice ")` raises `ValueError` (matching `"invalid --as principal"`) and that an inner-space name such as `"alice smith"` is admitted unchanged. Leave lines 23–27 (`" anon "`, `"anon\n"`, `"\tanon"`, and their `"system"` counterparts) intact, because those map to the lawful `Authority.anonymous()` or raise the system refusal.

### H2. The planned SQLite audit query in `authority.md` misses embedded NUL bytes (`a\x00b`)

- **Evidence (READ, EXECUTED):** `plans/part-2-plan.md:71` plans the `-- SQLite` query in `documentation/reference/python-api/authority.md` using `unicode(substr(...))`. Executed on SQLite 3.53.1 (Python 3.13.18):
  - `length('a\x00b')` returns `1` (SQLite truncates `length()` at the first NUL byte),
  - `substr('a\x00b', 1, 1)` returns `'a'` (`unicode = 97`),
  - `substr('a\x00b', 2, 1)` returns `''` (`unicode = NULL`),
  - `length('a\x00')` returns `1` and `substr('a\x00', -1, 1)` returns `'a'`,
  - `instr(CAST(val AS BLOB), X'00')` returns `2` for `'a\x00b'`, `1` for `'\x00a'`, `2` for `'a\x00'`, `1` for `'\x00'`, and `0` for every NUL-free UTF-8 string (including 4-byte astral characters).
  Part 2's spec (`part-2-...md:50`, `:129`, `:180`) explicitly identifies `'a\x00b'` stored on SQLite as a legacy unlawful row the query must find. A SQLite query that scans positions `1..length(val)` with `unicode(substr(val, n, 1))` without checking the raw UTF-8 bytes silently misses `'a\x00b'` and `'a\x00'`.
- **Remediation:** Require the `-- SQLite` fence in `documentation/reference/python-api/authority.md` to include `instr(CAST(val AS BLOB), X'00') > 0` alongside `length(val) = 0`, `length(val) > 255`, leading/trailing space checks, and the `WITH RECURSIVE` character scan using `unicode(substr(val, n, 1))`. Require `test_the_authority_page_query_finds_stored_unlawful_names` to seed `'a\x00b'`, `'a\x00'`, and `'\x00a'` on SQLite and assert every one is returned.

### H3. The planned `authority.md` audit query omits `vfs_principal_revisions.principal_id`

- **Evidence (READ):** `src/vfs/models/rows.py` declares `String(MAX_PRINCIPAL_ID_LENGTH)` on ten columns across six tables:
  1. `vfs_entries.owner_id` (`:469`, nullable),
  2. `vfs_versions.actor` (`:567`, nullable),
  3. `vfs_versions.source_identity` (`:569`, nullable),
  4. `vfs_version_subjects.principal_id` (`:597`),
  5. `vfs_grants.principal_id` (`:865`),
  6. `vfs_grants.granted_by` (`:868`),
  7. `vfs_memberships.principal_id` (`:882`),
  8. `vfs_memberships.group_id` (`:883`),
  9. `vfs_memberships.granted_by` (`:884`),
  10. `vfs_principal_revisions.principal_id` (`:906`).
  Every grant, revoke, and membership write inserts or updates `vfs_principal_revisions` (`src/vfs/storage/backends/database/rights.py:1075`, `:1120`, `:1234`, `:1264`), and part 2's spec (`:51`) explicitly cites `src/vfs/models/rows.py:906`. `plans/part-2-plan.md:71` lists only five tables (`vfs_grants`, `vfs_memberships`, `vfs_entries`, `vfs_versions`, `vfs_version_subjects`), omitting `vfs_principal_revisions`. (No table in `src/vfs/models/kernel_rows.py` holds a name yet; READ.)
- **Remediation:** Add `vfs_principal_revisions.principal_id` to both SQL queries in `documentation/reference/python-api/authority.md` (ten scanned columns across six tables), and seed an unlawful row in `vfs_principal_revisions` inside `test_the_authority_page_query_finds_stored_unlawful_names`.

## Medium

### M1. `_lawful_principal` checks `RESERVED_PRINCIPALS` before `lawful_name`, defeating O(1) oversize refusal and raising `TypeError` on unhashable inputs

- **Evidence (READ):** `plans/part-2-plan.md:62-63` specifies:
  ```python
  return principal not in RESERVED_PRINCIPALS and lawful_name(principal)
  ```
  `RESERVED_PRINCIPALS` is a `frozenset` (`src/vfs/storage/backends/database/rights.py:159`). Checking membership first hashes the full input string before `lawful_name` can read `len(principal)`, violating part 2 decision 1 (`part-2-...md:67`, constant-time refusal of a hostile megabyte with no scan). In addition, passing an unhashable non-`str` (such as `["alice"]`) directly to `_lawful_principal` raises `TypeError: unhashable type` rather than returning `False`.
- **Remediation:** Reverse the check and widen the parameter type:
  ```python
  def _lawful_principal(principal: object) -> bool:
      return lawful_name(principal) and principal not in RESERVED_PRINCIPALS
  ```

### M2. Non-`str`, unhashable, and `str`-subclass edge cases are unguarded across `authority.py`, and duplicated error formatting creates 100% coverage traps

- **Evidence (READ, EXECUTED):**
  1. `plans/part-2-plan.md:36-40`: `lawful_name` calls `len(value)`, `value[0]`, and `value[-1]` directly on `value` after `isinstance(value, str)`. A `str` subclass overriding `__len__` or `__getitem__` can pass those checks while `_REFUSED.search(value)` reads the underlying `PyUnicode` buffer, admitting leading/trailing spaces or >255 characters. Unwrapping `text = str.__str__(value)` is O(1) zero-copy on plain `str` (EXECUTED: `str.__str__(big) is big` is `True` for a 1 MB string), keeps benign `str` subclasses such as `Name("alice")` working (`tests/storage/database/test_replays.py:259`), and inspects the true characters (matching `plain()` in `src/vfs/storage/backends/database/failures.py:98-103`).
  2. `plans/part-2-plan.md:42`, `:48`, `:55`: error-message branches in `Principal.__post_init__`, `Authority.__post_init__`, and `owner_refusal` call `.strip()` or `len(...)` without first guarding `isinstance(..., str)`. Calling `Principal(7)`, `Principal(None)`, `Authority.of(ALICE, source_identity=7)`, or `owner_refusal(7)` would raise `AttributeError` or `TypeError` instead of `ValueError` or a refusal string; calling `Principal(b"x" * 1_000_000)` would echo a 1 MB `repr`.
  3. `plans/part-2-plan.md:43`: `if self.kind not in _PRINCIPAL_KINDS:` against a `frozenset` raises `TypeError: unhashable type` on `Principal("alice", kind=[])` instead of `ValueError` (decision 5).
  4. Repeating oversize-vs-normal formatting across three separate functions multiplies branches under `fail_under = 100` (`pyproject.toml:197`, `scripts/ci.sh:78`).
- **Remediation:**
  - In `lawful_name`, unwrap `text = str.__str__(value)` immediately after `if not isinstance(value, str): return False` and perform all length, edge-space, and `_REFUSED.search` checks on `text`.
  - Add one private helper `_describe_name(value: object) -> str` in `src/vfs/authority.py` that returns `f"a {type(value).__name__}"` for non-`str`, `f"a {len(text)}-character string"` for oversize `str`, and `repr(text)` otherwise (with `text = str.__str__(value)`). Use it in `Principal.__post_init__`, `Authority.__post_init__`, and `owner_refusal`, and guard `isinstance(self.sub, str)` (using `str.strip(str.__str__(self.sub))`) for the `"a principal needs a non-empty sub"` branch.
  - Check `Principal.kind` with `if not isinstance(self.kind, str) or self.kind not in _PRINCIPAL_KINDS:` (or store `_PRINCIPAL_KINDS` as a 4-tuple so membership never hashes).

### M3. Published docstrings in `src/vfs/authority.py` still state the old rule and contradict `## Lawful Names` on `authority.md`

- **Evidence (READ):** `documentation/reference/python-api/authority.md` renders `::: vfs.authority_from_token` (`:45`) and `::: vfs.authority_from_attestation` (`:70`) directly from `src/vfs/authority.py` via `scripts/docs_export.py`. Today:
  - `src/vfs/authority.py:326-328` (`authority_from_token`) states: `"A principal id is a nonblank string of at most :data:`MAX_PRINCIPAL_ID_LENGTH` characters with no NUL and no unpaired surrogate..."`
  - `src/vfs/authority.py:372-375` (`authority_from_attestation`) states: `"Each element must pass the lawful principal identifier rules (nonblank, at most :data:`MAX_PRINCIPAL_ID_LENGTH` characters, no NUL or unpaired surrogate, not reserved or ``group:``)"`
  - `src/vfs/authority.py:469-470` (`owner_refusal`) mentions only `"A blank name is refused for the same reason, because no :class:`Principal` carries one."`
  - `src/vfs/authority.py:28` (module docstring) says `"The six invariants below"` (now seven with `source_identity`).
  - `src/vfs/authority.py:502-504` (`owner_key`) states that a surrogate pair and a lone surrogate can be principal names; `plans/part-2-plan.md:57` leaves updating it as optional (`"if needed"`).
  `plans/part-2-plan.md:45`, `:52`, `:57` only commit to updating `Principal` and `principal_id`, leaving published docstrings on `authority.md` contradicting `## Lawful Names`.
- **Remediation:** Update the docstrings of `authority_from_token`, `authority_from_attestation`, `owner_refusal`, `owner_key`, and the module docstring of `src/vfs/authority.py` alongside `Principal` and `principal_id`, following `documentation/maintainers/how-we-write-docstrings.md` (one-line summary, imperative mood for functions, no dashes/semicolons/colons joining clauses, no spec or decision numbers). Also note in the plan that no new comment or docstring in `src/vfs/authority.py` may mention `_DOOR`, because `tests/base/test_authority.py:464` asserts an exact regex occurrence count (`len(re.findall(r"\b_DOOR\b", source)) == len(doors) + 2`).

### M4. Postgres 15–19 compatibility, schema `search_path`, and per-engine seeding rules for the `authority.md` SQL queries and test are underspecified

- **Evidence (READ, INFERRED):**
  1. `.github/workflows/test-dialects.yml:46-65` runs `GrantsContract` on **Postgres 15, 16, 17, 18, and 19** (`asyncpg` and `psycopg`), whereas `plans/part-2-plan.md:103` runs only Postgres 19 locally. Hex integer literals (`0x200B`) were added in PostgreSQL 16 and are a syntax error on PostgreSQL 15 (INFERRED from PostgreSQL release notes).
  2. PostgreSQL's `substr(val, -1, 1)` returns `''` rather than the last character (unlike SQLite); trailing-space detection on Postgres must use `right(val, 1) = ' '` or `substr(val, length(val), 1) = ' '` (INFERRED from PostgreSQL string functions).
  3. Postgres conformance legs run inside per-test schemas (`vfs_t_*`, `tests/storage/test_conformance.py:14-16`). Part 9 decision 6 (`part-9-...md:140`) fixes the cross-part convention: page SQL fences name tables without a schema, the page notes setting `search_path` (or qualifying the mount schema) on Postgres, and the test sets `search_path`. Neither `plans/part-2-plan.md:71` nor `:94` specifies `search_path`.
  4. Postgres rejects `INSERT` of NUL (`\x00`), surrogates (`\ud800`), and >255-character strings (`String(255)`). `test_the_authority_page_query_finds_stored_unlawful_names` must seed engine-storable unlawful rows on Postgres (newline, tab, zero-width space, leading/trailing space, NBSP, RTL override, astral default-ignorable `U+E0001`, empty string `""`) while additionally seeding embedded NUL (`'a\x00b'`, `'a\x00'`, `'\x00a'`) and 256-character strings on SQLite — plus `NULL`s on nullable columns and lawful controls (`"*"`, `"alice smith"`, `"\U0001f600" * 255`) on both engines.
  5. Every line in both SQL fences must be at most 64 characters (`tests/scripts/test_docs_site.py:40`, `:70`). (Verified by execution on a prototype SQLite query covering all 6 tables and all 27 ranges with 0 mismatches against `_REFUSED` across all 1,114,112 Unicode code points.)
- **Remediation:** State all five constraints explicitly in `plans/part-2-plan.md:71` and `:94`: decimal code-point integers in both fences, `WITH RECURSIVE` + `instr(CAST(val AS BLOB), X'00') > 0` + `unicode(substr(...))` in `-- SQLite`, `generate_series(1, length(val))` + `ascii(substr(...))` + `right(val, 1) = ' '` (or `substr(val, length(val), 1) = ' '`) in `-- Postgres`, unqualified table names with a `search_path` note on `authority.md`, `SET LOCAL search_path TO "<schema>"` in the Postgres branch of the test, and explicit per-engine seeded unlawful/lawful/`NULL` cases across all six tables.

### M5. Verification gate omits six affected test modules

- **Evidence (READ):** `plans/part-2-plan.md:100` runs targeted pytest only on `tests/test_authority.py`, `tests/storage/test_conformance.py`, `tests/storage/database/test_rights.py`, `tests/shell/test_programs.py`, `tests/base/test_history.py`, `tests/scripts/test_docs_site.py`, and `tests/lint/`. It omits:
  - `tests/test_command_line.py` (affected by H1),
  - `tests/base/test_authority.py` (tests `owner_refusal` through `fs.write` and asserts `_DOOR` count in `src/vfs/authority.py`),
  - `tests/base/test_grant_routing.py` (tests `Principal` reserved-name errors and grant routing),
  - `tests/mcp/test_serve.py` and `tests/mcp/test_command.py` (call `principal_id` and `parse_principal_authority`),
  - `tests/scripts/test_docs_export.py` (validates modified docstrings against Griffe and glossary export).
- **Remediation:** Add all six modules to the targeted pytest command in `plans/part-2-plan.md:100`.

## Low

### L1. Place `_REFUSED` directly beside `lawful_name` under `# Principal identifiers`

- **Evidence (READ):** Part 2 spec decision 2 (`part-2-...md:81`) specifies `"one compiled pattern, _REFUSED, beside the function"`, and `AGENTS.md:169` states `"Private types and constants stay next to what they support."` `plans/part-2-plan.md:30` proposes replacing `_UNSTORABLE` in place (`src/vfs/authority.py:100`, under `# Module constants`) while defining `lawful_name` under `# Principal identifiers` (`:520`).
- **Remediation:** Remove `_UNSTORABLE` at line 100 and place `_REFUSED` directly above `lawful_name` under `# Principal identifiers`. Keep `_REFUSED.search(...)` as a module-global attribute lookup inside `lawful_name` so tests can monkeypatch `authority_mod._REFUSED` (CPython `re.Pattern.search` is read-only).

### L2. Tighten six test specifications so edge cases are pinned on the first pass

- **Evidence (READ, EXECUTED):**
  1. `test_lawful_name_refuses_each_class_at_its_edges` (`plans/part-2-plan.md:84`): verified by execution over all 27 ranges that for `0x0000..0x001F`, `lo - 1` (`-1`) is out of range and `hi + 1` is `U+0020` (plain space), which is admitted only in the middle (`"a a"`) and refused at the start or end (`" a"`, `"a "`). Document that exception explicitly in the plan.
  2. `test_every_gate_gives_one_verdict_on_a_name` (`plans/part-2-plan.md:87`): also include the fifth gate (`Authority.of(ALICE, source_identity=name)`) on the shared non-reserved string table, keep `None` separate (since `owner_refusal(None)` and `source_identity=None` mean absent), and explicitly assert the reserved-name split (`"group:eng"` admitted by `_lawful_principal`, refused by `Principal`, `principal_id`, and `owner_refusal`). Note that bare `"group:"` is pre-existingly refused by `membership_refusal` on `group` (`rights.py:1498`) and by `Principal`/`principal_id`/`owner_refusal`, while admitted by `_lawful_principal` for `grant`/`revoke`/`member=`; keep `"group:"` outside the shared non-reserved table per decision 4.
  3. `test_an_authority_refuses_an_unlawful_source_identity` (`plans/part-2-plan.md:89`): also assert that bare `Authority(subjects=..., actor=..., provenance="edge", source_identity="bad\x00")` without `door=_DOOR` raises `TypeError` (door check before `source_identity`), and include non-`str` values (`123`, `True`, `[]`).
  4. `test_the_widest_lawful_name_is_stored_and_read_back` (`plans/part-2-plan.md:93`): prove membership read-back from storage rather than only inspecting `add_member`'s echoed return value (for example, grant `wide_group` on a path and verify `Authority.of(Principal(wide_name))` reads through it, or query `vfs_memberships`).
  5. `test_an_unlawful_name_is_not_grantable` (`plans/part-2-plan.md:92`): compare `_table_snapshot` (`tests/support/grants_contract.py:2216`, which checks `vfs_grants`, `vfs_memberships`, and `vfs_principal_revisions`) and assert `"\n" not in result.errors[0].message` for newline inputs.
  6. Replacement for `test_a_surrogate_pair_is_not_the_character_it_encodes` (`plans/part-2-plan.md:76`): also pin a non-ASCII UTF-8 `owner_key` digest (for example, `"\U0001f600"` against `hashlib.sha256('["vfs.owner.v1","😀",["😀"]]'.encode("utf-8")).hexdigest()`), because NFC vs NFD alone still passes if `ensure_ascii=False` is mutated to `ensure_ascii=True`.
- **Remediation:** Add these six details to `plans/part-2-plan.md` under "Impact on existing tests" and "New tests".

### L3. Settle oversize error-message formatting in `rights.py` upfront and note `src/vfs/base.py:1268`

- **Evidence (READ):** `plans/part-2-plan.md:64` defers oversize formatting in `grant_refusal` (`src/vfs/storage/backends/database/rights.py:980`) and `membership_refusal` (`:1501`) with `"check existing error-message expectations in tests/"`. A repo-wide search across `tests/` found only one exact message pin (`tests/fixtures/judgements/answers.json:2093`: `"Invalid: grant: '*' is not a grantable principal id"`), so bounding oversize strings (> 255 characters) in `rights.py` breaks no existing test while preventing a 1 MB string from being echoed in an error message. Separately, `src/vfs/base.py:1268` (`AsyncVirtualFileSystem.write` docstring, published on `vfs.md`) still lists only `"*, anon, system, a group: name or a blank"` for refused `owner_id` values; align it either in part 2 (if expanding scope to that one docstring line) or in a small follow-up.
- **Remediation:** State the concrete oversize formatting rule for `rights.py:980` and `:1501` in `plans/part-2-plan.md:64` (using a bounded description for strings longer than `MAX_PRINCIPAL_ID_LENGTH` and `repr` otherwise), and record whether `src/vfs/base.py:1268` is updated in part 2 or deferred.

## Checked and found clean

- **Decision 2 code-point ranges (EXECUTED):** All 27 ranges listed in `plans/part-2-plan.md:31-35` match part 2 spec decision 2 (`part-2-...md:73-79`) exactly, compile cleanly in Python `re.compile(r"[...]")`, have zero overlaps, match exactly 6,308 code points, and cover 100% of `Cc` (65), `Cs` (2,048), `Zl` (1), `Zp` (1), and every `Zs` (17) except `U+0020`.
- **Every test required by part 2's spec is named (READ):** All ten test node ids from `part-2-...md:156-164` plus the `authority.md` SQL query test required by `part-9-...md:245` are present in `plans/part-2-plan.md:83-96`.
- **`Principal.__post_init__` ordering against existing tests (READ):** Checking `lawful_name(self.sub)` first (preserving `"a principal needs a non-empty sub"` for empty/all-space strings within length), then `kind`, then reserved names preserves `tests/test_authority.py:63-78` and `tests/base/test_grant_routing.py:164-167`.
- **`Authority.__post_init__` door-check ordering (READ):** Keeping `if door is not _DOOR:` first preserves `tests/test_authority.py:207-211` (`test_the_door_is_checked_before_the_shape`) and all door tests (`:186-278`).
- **`repr()` newline safety (EXECUTED):** Python `repr()` escapes `\n`, `\r`, `\x00`, `\x1b`, `\u2028`, `\u2029`, `\u202e`, `\u200b`, and `\ud800`, so none of them leaves a raw line break in an error message.
- **Keyed grant/revoke calls with surrogates (READ):** `src/vfs/storage/backends/database/replays.py:516` (`_json`) uses `ensure_ascii=True`, so `grant`/`revoke` with `request_key` and a surrogate `principal` fingerprints cleanly without `UnicodeEncodeError` before `grant_refusal` returns `ErrorKind.invalid`, and failed answers are never stored.
- **Direct storage writes with unlawful `owner_id` (READ):** `src/vfs/storage/backends/database/writes.py:1359` routes through `owner_for` -> `owner_refusal`, so direct `DatabaseStorage.write(..., authority=Authority.system())` stamps `None` for any unlawful `owner_id`, while `AsyncVirtualFileSystem.write` (`src/vfs/base.py:3386`) refuses the whole batch with `ErrorKind.invalid`.
- **MCP and CLI callers of `principal_id` (READ):** `src/vfs/mcp/serve.py:640`, `:650` and `src/vfs/command_line.py:142`, `:148` route through `principal_id` and preserve their existing 400/500 and `EX_USAGE` refusals; no other caller in `src/` implements a separate principal-name gate (`src/vfs/mcp/auth.py:222` `_nonblank` gates `issuer`, `audience`, and `kid`, not principal names).
- **Wide-name path and index-key math (READ):** `"/" + "/".join(("a"*255, "b"*255, "c"*255, "d"*255))` is exactly 1,024 UTF-8 bytes with four 255-byte segments (`MAX_PATH_LENGTH = 1024`, `MAX_SEGMENT_LENGTH = 255`, `src/vfs/paths.py:41-42`). `"\U0001f600" * 255` (1,020 bytes) + 1,024-byte path = 2,044 bytes, and `"\U0001f600" * 255` + `"group:" + "\U0001f600" * 249` (1,002 bytes) = 2,022 bytes — both under Postgres's 2,704-byte and SQLite's 4,096-byte `key_byte_budget` (`src/vfs/storage/backends/database/dialects.py:469`, `:532`).
- **Layer ladder, public exports, and mutant ledger (READ):** Importing `lawful_name` from `vfs.authority` (rung 3) into `vfs.storage.backends.database.rights` (rung 11) points down `LAYERS` (`tests/lint/test_code_shape.py:64-101`). Removing `MAX_PRINCIPAL_ID_LENGTH` from `rights.py:84` leaves no unused import. Keeping `src/vfs/__init__.py:__all__` unchanged matches part 2's Scope (`part-2-...md:170`) and satisfies `scripts/docs_export.py`. Nothing in `context/standards/mutant-ledger.md` pins the two updated `owner_key` tests in `tests/test_authority.py:361-372`.
- **`tests/base/test_history.py:141-148` coverage impact (READ):** `src/vfs/shell/programs.py:274` is a single line executed by `"bob  line 2"`, so updating the test keeps 100% line coverage on `programs.py` without modifying any printer (decision 6).

## Disposition

- **H1:** fixed in `plans/part-2-plan.md` — added `tests/test_command_line.py` to Files changed, Impact on existing tests (updating line 28 to expect `ValueError` for `" alice "` and testing `"alice smith"`), and the verification gate.
- **H2:** fixed in `plans/part-2-plan.md` — added `instr(CAST(val AS BLOB), X'00') > 0` to the `-- SQLite` audit query and required seeding `'a\x00b'`, `'a\x00'`, and `'\x00a'` on SQLite in `test_the_authority_page_query_finds_stored_unlawful_names`.
- **H3:** fixed in `plans/part-2-plan.md` — added `vfs_principal_revisions.principal_id` to both SQL queries (ten columns across six tables) and required seeding an unlawful row in `vfs_principal_revisions`.
- **M1:** fixed in `plans/part-2-plan.md` — reversed `_lawful_principal` to `lawful_name(principal) and principal not in RESERVED_PRINCIPALS` with parameter type `object`.
- **M2:** fixed in `plans/part-2-plan.md` — unwrapped `text = str.__str__(value)` in `lawful_name`, introduced one shared `_describe_name(value: object) -> str` helper for `Principal.__post_init__`, `Authority.__post_init__`, and `owner_refusal`, and changed `_PRINCIPAL_KINDS` to a 4-tuple with an `isinstance(..., str)` guard.
- **M3:** fixed in `plans/part-2-plan.md` — added updates to `authority_from_token`, `authority_from_attestation`, `owner_refusal`, `owner_key`, and module docstrings in `src/vfs/authority.py`, and recorded the door-token occurrence-count constraint from `tests/base/test_authority.py:464`.
- **M4:** fixed in `plans/part-2-plan.md` — specified decimal code-point literals for Postgres 15–19 compatibility, `right(val, 1) = ' '` / `generate_series` on Postgres, unqualified table names with a `search_path` note and `SET LOCAL search_path` in the test, explicit per-engine seeding, and the 64-character fence-width cap.
- **M5:** fixed in `plans/part-2-plan.md` — added `tests/test_command_line.py`, `tests/base/test_authority.py`, `tests/base/test_grant_routing.py`, `tests/mcp/test_serve.py`, `tests/mcp/test_command.py`, and `tests/scripts/test_docs_export.py` to the verification gate.
- **L1:** fixed in `plans/part-2-plan.md` — placed `_REFUSED` directly above `lawful_name` under `# Principal identifiers` with module-global lookup.
- **L2:** fixed in `plans/part-2-plan.md` — incorporated all six test edge specifications (`U+0020` exception, fifth gate and reserved-name split, door-before-`source_identity` `TypeError`, storage read-back of wide membership, `_table_snapshot` + no-raw-newline check, and non-ASCII UTF-8 `owner_key` digest pin).
- **L3:** fixed in `plans/part-2-plan.md` — settled oversize formatting via `_shown_principal` in `rights.py` (`<= MAX_PRINCIPAL_ID_LENGTH` uses `repr`, else length summary) and included the one-sentence docstring update at `src/vfs/base.py:1268`.

