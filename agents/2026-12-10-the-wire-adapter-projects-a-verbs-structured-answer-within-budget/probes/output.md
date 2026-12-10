# Probe outputs at `dev` `4cfbc4a`

Recorded on 2026-12-10 using `uv run python` against `/home/antigravity/ClayGendron/vfs` on branch `specs/policy-part-1-and-mcp-serving` (`4cfbc4a`).

## 1. `probes/answers_inventory.py`

Command: `timeout 30 uv run python agents/2026-12-10-the-wire-adapter-projects-a-verbs-structured-answer-within-budget/probes/answers_inventory.py` (exit 0)

- **`vfs.results.ANSWERS` subclasses (7 classes across 31 entries)**:
  - `Rows[EntryRow]`: `read`, `stat`, `ls`, `tree`, `glob`
  - `Rows[GrepHit]`: `grep`
  - `Rows[Change]`: `write`, `edit`, `chmod`, `delete`, `restore`, `destroy`, `mkdir`, `move`, `copy`
  - `Rows[EdgeChange]`: `mkedge`, `rmedge`
  - `Ranking`: `search` (subclass of `Rows[SearchHit]`; adds `legs`, `lexical_stats`)
  - `Graph`: `traverse` (`nodes`, `edges`)
  - `Grants`: `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` (`grants`, `members`, `relabel`)
  - `Run`: `exec`, `cli` (`stdout`, `stderr`, `exit_code`, `statuses`, `fuel_used`)
  - `Maintenance`: `rebuild`, `refresh` (`rendering`, `embedding`)
  - `Outcome`: `install_extensions`, `holds` (`ops`, `errors`)
- **`EntryRow` `ser_json_bytes="base64"` check**:
  - For `b"\xfb\xff"`: standard base64 is `+/8=`, URL-safe base64 is `-_8=`.
  - `to_payload(include_bytes=False)`: omits `data` and removes `"data"` from `populated`.
  - `to_payload(include_bytes=True)`: emits `"data": "-_8="` (URL-safe base64).
- **Module line counts at `4cfbc4a`**:
  - `src/vfs/mcp/adapter.py`: 151 lines
  - `src/vfs/results/cut.py`: 145 lines
  - `src/vfs/results/envelope.py`: 939 lines
  - `src/vfs/results/execution.py`: 289 lines
  - `src/vfs/results/render.py`: 1,119 lines
  - `src/vfs/results/graph.py`: 188 lines
  - `src/vfs/results/grants.py`: 207 lines
  - `src/vfs/results/ranking.py`: 43 lines
  - `src/vfs/results/maintenance.py`: 113 lines
  - `src/vfs/results/paging.py`: 147 lines

## 2. `probes/bytes_walk.py`

Command: `timeout 30 uv run python agents/2026-12-10-the-wire-adapter-projects-a-verbs-structured-answer-within-budget/probes/bytes_walk.py` (exit 0)

- **Current `to_payload()` behavior at `4cfbc4a` (both `include_bytes=False` and `include_bytes=True`)**:
  - `error.data` with `b"abc"` → silently serialized as `"abc"`.
  - `error.data` with `b"\xff\xfe"` → raised `PydanticSerializationError: Error serializing to JSON: invalid utf-8 sequence of 1 bytes from index 0`.
  - `error.data` with nested `{"a": [{"b": (b"\xff\xfe", b"ok")}]}` → raised same `PydanticSerializationError`.
  - `error.data` with `bytearray(b"\xff\xfe")` → raised same `PydanticSerializationError`.
  - `error.data` with `memoryview(b"\xff\xfe")` → raised `PydanticSerializationError: Unable to serialize unknown type: <class 'memoryview'>`.
  - Extra field on `Outcome` or `Run` with `b"abc"` → silently serialized as `"abc"`; with `b"\xff\xfe"` or `bytearray(b"\x80\x81")` → raised `PydanticSerializationError`.
  - `Ranking.legs` with `b"\xff\xfe"` → raised `PydanticSerializationError`.
- **Prototype byte-safe walk**:
  - `include_bytes=False`: `{"utf8": "[bytes 3B]", "non_utf8": "[bytes 2B]", "empty": "[bytes 0B]", "ba": "[bytes 2B]", "mv": "[bytes 2B]", "nested": [{"t": ["[bytes 2B]", "keep", 42, null, true]}]}`
  - `include_bytes=True`: `{"utf8": "YWJj", "non_utf8": "__4=", "empty": "", "ba": "-_8=", "mv": "-_8=", "nested": [{"t": ["AAE=", "keep", 42, null, true]}]}`
- **Measured cost**:
  - Walk on 100 clean errors: `0.496 ms/call`.
  - `Rows._without_bytes()` on 10,000 clean rows: `8.646 ms`.

## 3. `probes/wire_fit_prototype.py`

Command: `timeout 30 uv run python agents/2026-12-10-the-wire-adapter-projects-a-verbs-structured-answer-within-budget/probes/wire_fit_prototype.py` (exit 0)

- **10,000-file `ls` lockstep**:
  - `pageable=False`: `text=32756 chars`, `kept=1555`, `elided=8445`, `first=/files/doc_01555.txt`, `next_after=None`, `compact_json=198,183B`. Text lines matched `payload["rows"]` paths 1:1.
  - `pageable=True`: `text=32748 chars`, `kept=1553`, `elided=8447`, `first=/files/doc_01553.txt`, `next_after=/files/doc_01552.txt`, `compact_json=197,963B`. Text lines matched `payload["rows"]` paths 1:1.
  - Both replies validated cleanly via `mcp_types.methods.serialize_server_result("tools/call", revision, dumped)` across all 5 revisions (`2024-11-05`, `2025-03-26`, `2025-06-18`, `2025-11-25`, `2026-07-28`), with `structuredContent` present iff `revision in STRUCTURED_REVISIONS`.
- **`tree` drawing order vs path order**:
  - Over `/t/a`, `/t/a-c.md`, `/t/a/b.md`, tree draws `t` → `a/` → `b.md` → `a-c.md` while path order is `/t/a < /t/a-c.md < /t/a/b.md`.
  - Keeping `/t/a` and `/t/a/b.md` while omitting `/t/a-c.md` produces `resume_key == '/t/a'`, never skipping `/t/a-c.md`.
- **4 MiB structured JSON ceiling**:
  - 4 `EntryRow`s with 1.5 MiB `content` each under `ls` path-only projection: `text=43 chars`, full compact JSON = `6,000,534B` (> `4,194,304B`). Incremental 4 MiB fit kept 2 of 4 rows in `3,000,292B` and omitted 2.
  - Escape-heavy JSON: 500,000 `\x01` characters expand 6× to `3,000,084B` in compact JSON.
- **All 7 answer subclasses across all 5 MCP revisions**:
  - `Rows[EntryRow]` (110B), `Rows[Change]` (141B), `Rows[GrepHit]` (155B), `Ranking` (157B), `Graph` (191B), `Grants` (199B), `Grants(members)` (97B), `Maintenance` (136B), `Outcome` (156B) all passed `serialize_server_result` on all 5 revisions.

## 4. `probes/error_ceiling_prototype.py`

Command: `timeout 30 uv run python agents/2026-12-10-the-wire-adapter-projects-a-verbs-structured-answer-within-budget/probes/error_ceiling_prototype.py` (exit 0)

- **Current unbounded error behavior at `4cfbc4a`**:
  - `150` distinct peer kinds: `to_str(budget=32768, max_errors=100)` = `6,539 chars` (150 lines), `to_payload(max_errors=100)` = `150 entries` (`18,433B`).
  - `500` distinct peer kinds: `22,057 chars` (500 lines), `500 entries` (`61,601B`).
  - `10,000` distinct peer kinds: `452,222 chars` (10,000 lines), `10,000 entries` (`1,242,266B`).
  - `10,000` same-kind warnings with 10,000 distinct `source` mounts: `2 entries`, `sources` list length = `9,999`, payload = `150,356B`.
- **Prototype wire error bound + hard text ceiling**:
  - `10,000` distinct peer kinds → `103` bounded entries (100 heads + 3 excess severity summaries), total count conserved = `10,000`, rendered = `5,023 chars` (103 lines); clipped at `1,000` chars = `998 chars` ending `[errors truncated: 79 errors, 1 warning, 1 info omitted]`.
  - `10,000` same-kind warnings with 10,000 distinct sources → `2` entries, compact JSON = `359B`.
  - `40,000`-character single fatal message → clipped at `32,768` chars, exact length `32,768`, retaining `ERROR: ` prefix and ending in `…`.
  - Tiny allowance (`20` chars) → `20` chars (`'[errors truncated: …'`).

## 5. `probes/arrangements_and_edges.py` and minimum envelope measurement

Command: `timeout 30 uv run python agents/2026-12-10-the-wire-adapter-projects-a-verbs-structured-answer-within-budget/probes/arrangements_and_edges.py` (exit 0)

- Single empty text file `read` → `to_str` is `''` (empty string) with 1 row in payload.
- Two-file `read` at `budget=150` → `to_str` keeps `/a.txt` whole plus 2 partial lines of `/b.txt` with `1 row remaining`; whole-block wire cut omits `/b.txt` from both text and structured `rows`.
- Duplicate paths in `ls` → renders two lines (`/x.txt\n/x.txt`), requiring index-based tracking (path sets collapse them).
- `grep` with `projection=('content',)` and a hit with `lines=()` → renders only `/a.txt` (`'hit'`); `/b.txt` produces no block and is unshown.
- `write` with 1 file + 1 directory → prints `write success: 1 file, 1 directory\n\n  created /dir/a.txt` (names the 1 file row, summarizes the directory row).
- `write` partial failure → prints `write errors:` before `write success:`.
- `ls` partial failure → prints body rows then `\n\nERROR ...` (errors after body).
- `Graph` with an edge whose source is not in `graph.nodes` → `_render_walk` omits that edge line while the closing summary still prints `edges: 2 among 1 node`; index tracking omits the unprinted edge from `structuredContent["edges"]`.
- `Graph` with two edges `a -> b` → child line finishes node `/b.txt` + tree edge `cites`; further edge line finishes `imports` edge (`↑ shown`).
- Failed `Grants` (`grants=()`) → `to_str` prints errors alone; payload carries `"grants": []`.
- **Worst-case minimum compact JSON envelope** (measured via `uv run python` with `MAX_PATH_LENGTH = 1024` from `src/vfs/paths.py:41`, two maximally JSON-escaped 1,020-byte paths for `next_after` and `vfs.elided.first`, 3 excess severity summaries, and the elision warning): **5,084 bytes**, fitting under `MIN_PAYLOAD_BYTE_BUDGET = 8_192` with 3,108 bytes of headroom.
