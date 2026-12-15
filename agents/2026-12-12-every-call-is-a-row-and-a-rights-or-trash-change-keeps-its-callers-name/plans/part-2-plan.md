# Implementation plan: part 2 — principal name admission

Implementation plan for [part 2](../part-2-a-principal-name-is-one-every-engine-stores-and-every-listing-prints-on-one-line.md) of [spec 2](../plan.md), written against `dev` at `e1a5c77f` on 2026-12-12 and revised after [its plan review](../plan-reviews/part-2-plan-review.md).

## Prior art studied

- The earlier principal-id printing spec (`agents/2026-12-04-a-principal-id-is-printed-as-signed-control-characters-included/spec.md`), which established option A (refusal at the gates) over printer escaping because six print sites already exist and raw rows remain in SQL.
- Decision 15 and choice 13 option B of the earlier rights-history spec (`agents/2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md`) and decision 13 of the earlier action-log spec (`agents/2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md`), which established refusing unstorable names where an authority is constructed so SQLite and Postgres return identical results.
- Part 2's probe output ([`probes/part_2_output.md`](../probes/part_2_output.md)), OpenID Connect Core 1.0's 255-character ceiling for `sub`, and Unicode 16's closed categories (`Cc`, `Cs`, `Zl`, `Zp`, non-space `Zs`) plus `Default_Ignorable_Code_Point` and `U+FFF9..U+FFFB`.
- Verification against Python's `unicodedata`: the 27 ranges of part 2 decision 2 cover 6,308 code points with zero overlaps, covering 100% of `Cc`, `Cs`, `Zl`, `Zp`, and every `Zs` except `U+0020`.
- Live-tree audit of `src/vfs/authority.py`, `src/vfs/storage/backends/database/rights.py`, `src/vfs/command_line.py`, `src/vfs/mcp/serve.py`, `src/vfs/base.py`, `src/vfs/shell/programs.py`, `src/vfs/models/rows.py`, `tests/test_authority.py`, `tests/test_command_line.py`, `tests/base/test_authority.py`, `tests/base/test_history.py`, `tests/support/grants_contract.py`, `tests/shell/test_programs.py`, and `documentation/reference/python-api/authority.md`.

## Files changed

- `src/vfs/authority.py`
- `src/vfs/storage/backends/database/rights.py`
- `src/vfs/base.py` (one docstring sentence on `write`, line 1268)
- `documentation/reference/python-api/authority.md`
- `tests/test_authority.py`
- `tests/test_command_line.py`
- `tests/support/grants_contract.py`
- `tests/shell/test_programs.py`
- `tests/base/test_history.py`

No module is added to `src/vfs/`, so `LAYERS` in `tests/lint/test_code_shape.py` is unchanged. No symbol is added to `src/vfs/__init__.py:__all__`.

## Code changes

### 1. `src/vfs/authority.py`

1. Add `_PRINCIPAL_KINDS: Final[tuple[str, ...]] = ("user", "service", "system", "anonymous")` beside `PrincipalKind`. Using a 4-tuple ensures `self.kind not in _PRINCIPAL_KINDS` never raises `TypeError` on unhashable non-`str` values (such as `[]`).
2. Remove `_UNSTORABLE` from `# Module constants`. Place `_REFUSED: Final = re.compile(...)` directly above `lawful_name` under `# Principal identifiers`, holding the exact 27 code-point ranges of part 2 decision 2:
   - Controls: `\x00-\x1f\x7f-\x9f`
   - Surrogates: `\ud800-\udfff`
   - Line and paragraph separators: `\u2028\u2029`
   - Non-ASCII spaces: `\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000`
   - Invisible / default-ignorable / interlinear annotation: `\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff`
3. Add `lawful_name(value: object) -> bool` directly under `_REFUSED` in `# Principal identifiers`:
   - If `not isinstance(value, str)`: return `False`.
   - Unwrap `text = str.__str__(value)` (O(1) zero-copy on plain `str`; prevents a `str` subclass overriding `__len__`/`__getitem__` from spoofing the check while preserving benign `str` subclasses).
   - Check `if not text or len(text) > MAX_PRINCIPAL_ID_LENGTH: return False` before any scan (constant-time refusal of empty or oversize strings such as a megabyte input).
   - Check `if text[0] == " " or text[-1] == " ": return False` before calling `_REFUSED.search`.
   - Return `_REFUSED.search(text) is None` via module-global `_REFUSED` lookup so tests can monkeypatch `authority_mod._REFUSED`.
4. Add one shared internal helper `_describe_name(value: object) -> str` under `# Internal helpers`:
   - If `not isinstance(value, str)`: return `f"a {type(value).__name__}"`.
   - Unwrap `text = str.__str__(value)`.
   - If `len(text) > MAX_PRINCIPAL_ID_LENGTH`: return `f"a {len(text)}-character string"`.
   - Otherwise return `repr(text)` (which escapes raw newlines, tabs, controls, invisibles, and surrogates).
5. Update `Principal.__post_init__`:
   - Check `if not lawful_name(self.sub):`:
     - If `isinstance(self.sub, str)`: unwrap `text = str.__str__(self.sub)`; if `not text or (len(text) <= MAX_PRINCIPAL_ID_LENGTH and not text.strip())`, raise `ValueError("a principal needs a non-empty sub")` (preserving existing error text for empty/blank strings without scanning oversize inputs).
     - Otherwise raise `ValueError(f"a principal sub {_describe_name(self.sub)} is not a lawful name")`.
   - Check `if not isinstance(self.kind, str) or self.kind not in _PRINCIPAL_KINDS:`:
     - Raise `ValueError(f"a principal kind must be one of {sorted(_PRINCIPAL_KINDS)}, got {self.kind!r}")`.
   - Keep the existing reserved-name checks (`*`, `group:`, `system`/`anonymous` pairing).
6. Update `Authority.__post_init__`:
   - Keep `if door is not _DOOR:` first (`test_the_door_is_checked_before_the_shape`). Do NOT mention the door-token identifier in any new comment or docstring, because `tests/base/test_authority.py:464` pins its exact occurrence count in `src/vfs/authority.py`.
   - Add `if self.source_identity is not None and not lawful_name(self.source_identity):` raising `ValueError(f"source_identity {_describe_name(self.source_identity)} is not a lawful name")`.
7. Update `principal_id(value: object) -> str | None`:
   - Replace the length/strip/`_UNSTORABLE` checks with `if not isinstance(value, str) or not lawful_name(value): return None`.
   - Keep the existing reserved-name check (`_RESERVED_NAMES`, `EVERYONE_NAME`, `GROUP_NAME_PREFIX`).
8. Update `owner_refusal(declared: str | None) -> str | None`:
   - Keep `if declared is None: return None`.
   - Check `if not lawful_name(declared):` returning `f"owner_id {_describe_name(declared)} is not a lawful name and can own no row"`.
   - Keep the existing reserved-name check (`*`, `group:`, `_RESERVED_NAMES`).
9. Update all affected docstrings in `src/vfs/authority.py` to match `documentation/maintainers/how-we-write-docstrings.md` and avoid contradicting `## Lawful Names`:
   - Module docstring (`:28`): update `"The six invariants below"` to `"The seven invariants below"` (reflecting the new `source_identity` check).
   - `Principal`: state the lawful-name rule and the four kinds in one concise sentence.
   - `principal_id`: state the lawful-name rule in one concise sentence.
   - `authority_from_token` (`:326-328`): replace the old `"no NUL and no unpaired surrogate"` rule with the lawful-name rule.
   - `authority_from_attestation` (`:372-375`): replace the old parenthetical with the lawful-name rule.
   - `owner_refusal` (`:469-470`): state that any name failing `lawful_name` is refused beside the reserved names.
   - `owner_key` (`:502-504`): remove the stale claim that a lone surrogate or surrogate pair can be a principal name, while keeping its `encode("utf-8", "surrogatepass")` implementation intact.

### 2. `src/vfs/storage/backends/database/rights.py`

1. Import `lawful_name` from `vfs.authority` (alongside `MAX_PRINCIPAL_ID_LENGTH` from `vfs.authority` for oversize message formatting; remove the `MAX_PRINCIPAL_ID_LENGTH` import from `vfs.models.rows`).
2. Update `_lawful_principal` to check `lawful_name` FIRST (O(1) oversize refusal and unhashable-safe):
   ```python
   def _lawful_principal(principal: object) -> bool:
       """Whether *principal* may be named on a row: a lawful name and not reserved."""
       return lawful_name(principal) and principal not in RESERVED_PRINCIPALS
   ```
3. Add a private helper `_shown_principal(principal: str) -> str` in `rights.py` returning `repr(principal)` when `len(principal) <= MAX_PRINCIPAL_ID_LENGTH` and `f"a {len(principal)}-character string"` otherwise, and use it in `grant_refusal` (`:980`) and `membership_refusal` (`:1501`) so oversize inputs never echo a megabyte while preserving exact short-string `repr` formatting (`tests/fixtures/judgements/answers.json:2093`).

### 3. `src/vfs/base.py`

1. Update line 1268 in `AsyncVirtualFileSystem.write`'s docstring so the refused `owner_id` description reflects unlawful names alongside reserved names.

### 4. `documentation/reference/python-api/authority.md`

Add a section `## Lawful Names` covering every requirement of part 2 "What the docs must say", decision 8, and part 9 scope:
1. One paragraph stating the rule (1 to 255 characters, no leading or trailing plain space, none of the five refused character classes) and stating that admitted names are stored and printed exactly as given with no normalization, trimming, or escaping.
2. The five-class table from part 2 decision 2 with exact code-point ranges and reasons.
3. One short paragraph explaining that pre-existing databases may hold names refused by this rule, that matching rows are removed with SQL, and that on Postgres the query reads tables in the mount's schema (set `search_path` or qualify each table).
4. Two `sql` fences — one starting with `-- SQLite` and one starting with `-- Postgres` — with every line ≤ 64 characters (`tests/scripts/test_docs_site.py:40`), using decimal integer code points (compatible with PostgreSQL 15 through 19 as well as SQLite) and scanning all ten name columns across all six mount tables (`src/vfs/models/rows.py:469`, `:567`, `:569`, `:597`, `:865`, `:868`, `:882-884`, `:906`):
   - `vfs_entries.owner_id`
   - `vfs_versions.actor`
   - `vfs_versions.source_identity`
   - `vfs_version_subjects.principal_id`
   - `vfs_grants.principal_id`
   - `vfs_grants.granted_by`
   - `vfs_memberships.principal_id`
   - `vfs_memberships.group_id`
   - `vfs_memberships.granted_by`
   - `vfs_principal_revisions.principal_id`
   - `-- SQLite`: checks `instr(CAST(val AS BLOB), X'00') > 0` (because SQLite `length()` and `substr()` truncate at embedded NUL bytes), `length(val) = 0`, `length(val) > 255`, `substr(val, 1, 1) = ' '`, `substr(val, length(val), 1) = ' '`, and a `WITH RECURSIVE` character walk checking `unicode(substr(val, pos, 1))` against all 27 decimal ranges of decision 2.
   - `-- Postgres`: checks `length(val) = 0`, `length(val) > 255`, `left(val, 1) = ' '`, `right(val, 1) = ' '`, and `EXISTS (SELECT 1 FROM generate_series(1, length(val)) AS pos WHERE ascii(substr(val, pos, 1)) ...)` against all 27 decimal ranges of decision 2.

## Impact on existing tests

Live-tree audit found three existing tests that construct or pass unlawful names and must be updated cleanly:
1. `tests/test_command_line.py:28`: asserts `parse_principal_authority(" alice ")` succeeds with `sub == " alice "`. Update line 28 to assert `parse_principal_authority(" alice ")` raises `ValueError` matching `"invalid --as principal"`, and assert an inner-space name (`"alice smith"`) is admitted unchanged. Leave lines 23–27 (`" anon "`, `"anon\n"`, `"\tanon"`, and their `"system"` counterparts) intact.
2. `tests/test_authority.py:361-372` (`test_the_owner_key_takes_any_name` and `test_a_surrogate_pair_is_not_the_character_it_encodes`): construct `Principal("ada\ud800")` and `Principal(chr(0xD83D) + chr(0xDE00))`, which part 2 explicitly refuses at `Principal.__post_init__`. Update `test_the_owner_key_takes_any_name` to test lawful non-ASCII, astral (`chr(0x1F600)`), spaced, and 255-character names; replace `test_a_surrogate_pair_is_not_the_character_it_encodes` with `test_the_owner_key_hashes_utf8_characters_unnormalized` pinning both distinct NFC vs NFD keys (`"caf\u00e9"` vs `"cafe\u0301"`) and an exact SHA-256 digest for `chr(0x1F600)` (`ensure_ascii=False` pin).
3. `tests/base/test_history.py:141-148`: constructs `Principal("bob\tline\n2")` to test TSV actor formatting in `versions`. Replace the write with a lawful name containing inner spaces (`"bob  line 2"`), which keeps 100% line coverage on `src/vfs/shell/programs.py:274` without changing any printer (decision 6).

## New tests (tests-first order)

Write all tests first and run them to observe red failures before modifying `src/`:

1. `tests/test_authority.py`:
   - `test_lawful_name_refuses_each_class_at_its_edges`: tests every one of the 27 ranges' first and last code points at start, middle, and end (all refused), and each adjacent code point `lo - 1` / `hi + 1` (within `0..0x10FFFF` and not inside a neighboring refused range) at start, middle, and end — with the explicit exception that `U+0020` (immediately after `U+0000..U+001F`) is admitted in the middle (`"a a"`) and refused at start and end.
   - `test_lawful_name_refuses_every_control_surrogate_and_separator`: every code point with `unicodedata.category(chr(cp)) in {"Cc", "Cs", "Zl", "Zp"}` is refused, and every `Zs` except `U+0020` is refused.
   - `test_lawful_name_bounds_length_and_edge_spaces`: empty, 1, 255, 256 chars; non-`str` inputs (`None`, `7`, `b"a"`, `["a"]`); `str` subclass overriding `__len__`/`__getitem__` refused when underlying text is unlawful and admitted when lawful; leading/trailing space refused; inner space admitted; 1 MB string refused with zero calls to `_REFUSED.search` (verified by monkeypatching `authority_mod._REFUSED` with a spy wrapper). Also verify `Principal`, `Authority.of(..., source_identity=...)`, and `owner_refusal` on non-`str` and >255-char inputs without echoing oversize payloads.
   - `test_every_gate_gives_one_verdict_on_a_name`: shared table of non-reserved lawful and unlawful strings checked across all five gates (`Principal`, `principal_id`, `owner_refusal`, `_lawful_principal`, and `Authority.of(ALICE, source_identity=...)`) asserting identical verdict; separately verifies `None` (absent for `owner_refusal` and `source_identity`) and the intentional reserved-name split (`"group:eng"` admitted by `_lawful_principal` and refused by `Principal`, `principal_id`, `owner_refusal`, while `"*"`, `"system"`, `"anon"` are refused by all name-taking gates; `"group:"` kept outside the shared non-reserved table per decision 4).
   - `test_a_principal_takes_only_the_four_kinds`: invalid kinds including `"robot"`, `""`, `None`, `"User"`, and unhashable `[]` raise `ValueError`.
   - `test_an_authority_refuses_an_unlawful_source_identity`: `Authority.of` and `Authority.on_behalf_of` raise `ValueError` for NUL, surrogate, newline, invisible char, edge space, empty, 256-char, and non-`str` (`123`, `True`, `[]`) `source_identity`; bare `Authority(..., source_identity="bad\x00")` without the door token still raises `TypeError` (door checked before shape); `None` and lawful names are admitted.
   - `test_invalid_principal_claims_return_one_classified_refusal` (extend existing `_BAD_IDS` and `test_authority_from_attestation_rejects_invalid_members`): add newline, tab, zero-width space (alone and inner), trailing space, leading space, non-breaking space, and right-to-left override in `sub`, `act.sub`, and `authority_from_attestation`.
2. `tests/support/grants_contract.py`:
   - `test_an_unlawful_name_is_not_grantable`: `grant`, `revoke`, `add_member` (both `group` and `member`), and `remove_member` (both `group` and `member`) answer `ErrorKind.invalid` for NUL, surrogate, newline, tab, zero-width space (alone and inner), leading/trailing space, RTL override, and 256-char strings; asserts `"\n" not in result.errors[0].message` for newline inputs; asserts `_table_snapshot` (`vfs_grants`, `vfs_memberships`, `vfs_principal_revisions`) is unchanged. Runs on SQLite and Postgres.
   - `test_the_widest_lawful_name_is_stored_and_read_back`: grants a 255-character four-byte name (`"\U0001f600" * 255`) on a 1,024-byte path (`"/" + "/".join(("a"*255, "b"*255, "c"*255, "d"*255))`), adds it to a 255-character group (`"group:" + "\U0001f600" * 249`), grants the group on a second path, and verifies both grant and membership read-back from storage (via `grants()` and an access check reading through the group as `Authority.of(Principal(wide_name))` plus a direct `vfs_memberships` query on database backends). Runs on SQLite and Postgres.
   - `test_the_authority_page_query_finds_stored_unlawful_names`: extracts the `-- SQLite` and `-- Postgres` `sql` fences directly from `documentation/reference/python-api/authority.md`, seeds lawful controls (`"*"`, `"alice smith"`, `"\U0001f600" * 255`), `NULL`s on nullable columns, and unlawful legacy rows across all six tables (newline, tab, zero-width space, leading/trailing space, NBSP, RTL override, astral `U+E0001`, empty string on both engines; additionally embedded NUL `'a\x00b'`, `'a\x00'`, `'\x00a'` and 256-char strings on SQLite), sets `SET LOCAL search_path` on Postgres, executes the page's engine-matching query, and asserts it returns the exact set of seeded unlawful `(table, column, value)` rows and zero lawful rows.
3. `tests/shell/test_programs.py`:
   - `test_grants_prints_one_line_for_each_grant`: grants to lawful names holding inner spaces, pipes, and non-Latin scripts (`"alice smith"`, `"a|b"`, `"山田太郎"`, `"مريم"`) produce one output line per grant.

## Verification gate for part 2

- Targeted pytest:
  `uv run --no-sync pytest tests/test_authority.py tests/test_command_line.py tests/base/test_authority.py tests/base/test_grant_routing.py tests/base/test_history.py tests/storage/database/test_rights.py tests/shell/test_programs.py tests/mcp/test_serve.py tests/mcp/test_command.py tests/scripts/test_docs_site.py tests/scripts/test_docs_export.py tests/lint/ -q`
- Targeted conformance on SQLite + Postgres 19 (`VFS_TEST_POSTGRES_URL`) + psycopg (`VFS_TEST_POSTGRES_PSYCOPG_URL`):
  `tests/storage/test_conformance.py -k "unlawful_name or widest_lawful_name or authority_page_query or reserved_principal"`
- 100% coverage check on `src/vfs/authority.py` and `src/vfs/storage/backends/database/rights.py`.
- `uv run --no-sync ruff check src/ tests/`, `uv run --no-sync ruff format --check src/ tests/`, `uv run --no-sync ty check src/ tests/`.
- `scripts/docs.sh check` (docs export, SvelteKit build, type check, and app tests).
