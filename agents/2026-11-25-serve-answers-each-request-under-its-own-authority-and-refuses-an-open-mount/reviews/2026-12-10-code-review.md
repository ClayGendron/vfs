# Code review of commit `8628ca9` (MCP `cli` Landing 1 and `serve()`)

Independent adversarial review of commit `8628ca9332c5c5f77548af9bc947b91493e55821` against:

1. [The `cli` tool runs one shell line per call at the wire](../../2026-11-25-the-cli-tool-runs-one-shell-line-per-call-at-the-wire/spec.md) (Landing 1 only; Landing 2 Rust/Wasm terminal image capture is out of scope).
2. [`serve` answers each request under its own authority, separates `cli` from verbs, and refuses an open mount](../spec.md).

Method: full diff and modified-file reading across all 26 touched files; five adversarial Python probe suites run via `uv run python` against live ASGI/HTTP transports, SQLite `DatabaseStorage`/`InMemoryStorage`, and PostgreSQL SQLAlchemy compilation; static gates (`ruff check`, `ruff format --check`, `ty check`, `tests/lint/`); and line-coverage measurement across every new and modified `src/vfs` module. No files in `src/` or `tests/` were modified, and all `/tmp` probes were removed. EXECUTED means run directly; READ means inspected in source.

## Verdict

**Changes requested** — two High findings (H1 breaks the 100% line-coverage CI gate on 7 uncovered new lines; H2 crashes `call_cli` over live HTTP into JSON-RPC `-32603` on unknown surrogate keys) and three Medium findings (M1 validates `client_id` and invokes `actor_for_client` for direct `kind="service"` tokens; M2 asserts on wall-clock time and flaked live under load; M3 omits `documentation/how-to/expose-over-mcp.md` and the `authority.md` prose update) should be resolved before landing.

## Scope reviewed

- `src/vfs/authority.py` (`authority_from_token(..., default_actor=...)`)
- `src/vfs/base.py` (`_shell_deadline_ms`, `_configured_default_authority`, `_read_bounded`)
- `src/vfs/mcp/__init__.py`, `src/vfs/mcp/cli.py`, `src/vfs/mcp/resources.py`, `src/vfs/mcp/serve.py`
- `src/vfs/shell/budgets.py`, `src/vfs/shell/host.py`
- `src/vfs/storage/__init__.py`, `src/vfs/storage/protocol.py`
- `src/vfs/storage/backends/database/backend.py`, `point_reads.py`, `rights_reads.py`
- `pyproject.toml`, `uv.lock`, `documentation/reference/shell.md`, and the 10 new/updated test files

## Findings

### Critical

None.

### High

- **H1 — Seven newly added `src/vfs` lines have zero test coverage, breaking the 100% coverage CI gate (`src/vfs/base.py:2129,2133,2153`, `src/vfs/storage/backends/database/backend.py:1403`, `src/vfs/storage/backends/database/point_reads.py:166,186,195`).**
  - **Evidence (EXECUTED):** Running `uv run pytest --cov=... --cov-report=term-missing` across the commit's test files confirms 100% coverage on `src/vfs/mcp/__init__.py` (3/3), `src/vfs/mcp/cli.py` (72/72), `src/vfs/mcp/resources.py` (85/85), `src/vfs/mcp/serve.py` (452/452), and all new lines in `authority.py`, `budgets.py`, `host.py`, and `rights_reads.py`, but leaves 7 newly added statements uncovered:
    - `src/vfs/base.py:2129`: `_read_bounded` closed-router refusal (`if not self._mounts`).
    - `src/vfs/base.py:2133`: `_read_bounded` read-less mount refusal (`if "read" not in mount.caps`), shadowed by `resources.py:101` in existing tests.
    - `src/vfs/base.py:2153`: `_read_bounded` post-storage-error close race (`if not checked.success and not self._mounts`).
    - `src/vfs/storage/backends/database/backend.py:1403`: `DatabaseStorage.open_postures()` `raise RuntimeError(refusal.message)` when `self._host.ensure_ready()` returns a refusal.
    - `src/vfs/storage/backends/database/point_reads.py:166`: `read_bounded_row` `if profile.body_slice is None:` — unreachable through `DatabaseStorage.read_bounded` because `backend.py:459` already performs the identical check before calling `read_bounded_row`.
    - `src/vfs/storage/backends/database/point_reads.py:186`: `read_bounded_row` `if key in road or target == TRASH_ROOT:` returning `wrong_kind("directory", target)`.
    - `src/vfs/storage/backends/database/point_reads.py:195`: `read_bounded_row` incomplete metadata branch (`source not in ("text", "bytes") or size_bytes is None or size_bytes < 0`).
  - **Fix:** Remove the duplicate `profile.body_slice is None` guard in `point_reads.py:165-169` (or test `read_bounded_row` directly), and add targeted tests exercising `_read_bounded` (closed, read-less mount, closed-after-failure), `open_postures` provisioning failure, `read_bounded` on a road directory / `TRASH_ROOT`, and `read_bounded` with corrupt `source` / `size_bytes < 0`.

- **H2 — Unknown `cli` argument key containing a lone Unicode surrogate crashes `call_cli` into JSON-RPC `-32603 Internal server error` (`src/vfs/mcp/cli.py:97-100`).**
  - **Contract:** Spec 1 (Decision 1) requires `validate_cli_arguments` to reject any unknown key and any lone Unicode surrogate and return `refused_line(classified(ErrorKind.invalid, ...))` projected through `to_call_tool_result` as an MCP tool error (`isError: true`, SEP-1303).
  - **Evidence (EXECUTED):** `cli.py:97-100` builds `extra = sorted(str(key) for key in args ...)` and interpolates `shown = ", ".join(extra[:5])` verbatim into `detail`. Calling `call_cli(fs, {"line": "echo hi", "\ud800": "x"}, ...)` raises unhandled `pydantic_core.PydanticSerializationError: Error serializing to JSON: UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 34: surrogates not allowed` inside `adapter.py:972`. Over live HTTP `POST /mcp` with RFC 8259 JSON `{"line":"echo hi","\uD800":"x"}`, the server returns `{"jsonrpc":"2.0","id":1,"error":{"code":-32603,"message":"Internal server error"}}` instead of a bounded `CallToolResult(isError=True, vfs.invalid)`. Additionally, a 10,000-character unknown key echoes all 10,000 characters into `detail` (`len(text) == 10113`).
  - **Fix:** Sanitize and bound unknown key names before embedding them in `detail` (for example, `str(key).encode("utf-8", "replace").decode("utf-8")[:64]` or ASCII-safe escaping with a bounded total length).

### Medium

- **M1 — Direct `kind="service"` HTTP bearer tokens needlessly validate `client_id` and invoke `actor_for_client` (`src/vfs/mcp/serve.py:408-427`).**
  - **Contract:** Spec 2 (Decision 5) states: "`Mapping` claims -> derive the `service` fallback actor when `"act"` is absent and the subject is a `user` (ruling 71): if `"client_id" in claims and claims["client_id"] is not None`, validate `raw_cid` via `_principal_id` ..., apply `actor_for_client(raw_cid)` when configured ...".
  - **Evidence (EXECUTED):** `serve.py:409` checks `if "act" not in verified and "client_id" in verified and verified["client_id"] is not None:` without verifying that the subject is a `"user"`. In live HTTP probes:
    - Token `{"sub": "svc:worker", "kind": "service", "client_id": "oauth-client-1"}` called `actor_for_client("oauth-client-1")` (returning HTTP `500` `vfs.internal` when the mapper only expects user OAuth clients), even though `authority_from_token` ignores `default_actor` for `kind == "service"` subjects.
    - Token `{"sub": "svc:worker", "kind": "service", "client_id": "system"}` returned HTTP `400` `vfs.invalid` even though `client_id` is unused for `service` subjects.
  - **Fix:** Restrict the `client_id` / `actor_for_client` branch to user subjects (`if "act" not in verified and verified.get("kind", "user") == "user" and "client_id" in verified and verified["client_id"] is not None:`).

- **M2 — `test_deadline_ms_host_budget_and_lowering` asserts on wall-clock timing and flaked live under load (`tests/shell/test_budgets.py:438-443`).**
  - **Contract:** `AGENTS.md` ("Never assert on elapsed time") and Spec 1 (`Tests`: "never assert on elapsed wall-clock time").
  - **Evidence (EXECUTED):** `tests/shell/test_budgets.py:438-443` runs a real Wasm shell line with `limits={"deadline_ms": 4_000}` and asserts `ok.success` and `0 < captured_deadlines[0].remaining() <= 4.0`. Under parallel pytest load (`task-141`), cold Wasm startup exceeded 4 seconds and the test failed with `AssertionError` (`exit_code=124`, `vfs.timeout`).
  - **Fix:** Patch `Deadline.after` (or inject a deterministic clock / stub `run_line`) to assert the exact `4.0` second argument forwarded by `run_cli` without racing real wall-clock Wasm startup.

- **M3 — Missing documentation deliverables specified by Spec 1 and Spec 2 (`documentation/how-to/expose-over-mcp.md`, `documentation/reference/python-api/authority.md`).**
  - **Contract:** Spec 2 (`What the docs must say`) requires adding `documentation/how-to/expose-over-mcp.md` (also referenced by Spec 1) and updating `documentation/reference/python-api/authority.md` to document `default_actor` on `authority_from_token`.
  - **Evidence (READ / EXECUTED):** `documentation/how-to/expose-over-mcp.md` does not exist (`ls` returns `No such file or directory`). `documentation/reference/python-api/authority.md:15` was not updated to describe `default_actor` in prose (only `src/vfs/authority.py`'s docstring was updated).
  - **Fix:** Add `documentation/how-to/expose-over-mcp.md` covering all items listed in Spec 1 and Spec 2, mention `default_actor` in `documentation/reference/python-api/authority.md`, and verify with `scripts/docs.sh check`.

### Low

- **L1 — Starlette default `redirect_slashes=True` returns HTTP `307` on `/mcp/` and `/mcp/verbs/` (`src/vfs/mcp/serve.py:713-719`).**
  - **Contract:** Spec 2 (Decision 6): `Route /mcp (exact path, no 307 trailing-slash redirect)` and `Route /mcp/verbs (exact path)`.
  - **Evidence (EXECUTED):** `POST /mcp` and `POST /mcp/verbs` answer `200` directly, but `POST /mcp/` and `POST /mcp/verbs/` return HTTP `307` with `Location: http://127.0.0.1:8000/mcp` and `/mcp/verbs`.
  - **Fix:** Pass `redirect_slashes=False` to `Starlette(routes=[...], lifespan=lifespan, redirect_slashes=False)`.

- **L2 — Loopback DNS-rebinding `allowed_hosts`/`allowed_origins` rejects portless loopback `Host` headers and uppercase `"LOCALHOST"` (`src/vfs/mcp/serve.py:672-679`).**
  - **Evidence (EXECUTED):** `mcp.server.transport_security.TransportSecurityMiddleware._validate_host` requires a literal `:` when matching `:*` patterns, so `Host: 127.0.0.1` and `Host: localhost` (port 80) return HTTP `421 Invalid Host header`. Also `host in _LOOPBACK_HOSTS` is case-sensitive, so `host="LOCALHOST"` skips DNS-rebinding protection.
  - **Fix:** Check `host.lower() in _LOOPBACK_HOSTS` and include portless entries (`"127.0.0.1"`, `"localhost"`, `"[::1]"`, and matching `http://` origins) alongside the `:*` entries.

- **L3 — `_parse_bearer` admits ASCII control characters into `token_verifier` (`src/vfs/mcp/serve.py:332-343`).**
  - **Evidence (EXECUTED):** `_parse_bearer(b"Bearer \x00tok")` returns `"\x00tok"` and `_parse_bearer(b"Bearer tok\x7f")` returns `"tok\x7f"`, forwarding control characters to `token_verifier.verify_token` instead of rejecting as malformed HTTP `401` before verification.
  - **Fix:** Require visible ASCII tokens (`all(0x21 <= ord(ch) <= 0x7E for ch in token)`).

- **L4 — Narrow close race and negative-budget validation in `read_resource` (`src/vfs/mcp/resources.py:81-119`).**
  - **Evidence (READ / EXECUTED):** If `fs.close()` runs between `fs.mounts()` (`:94`) and `await fs.locate(str(path))` (`:97`), `fs.locate` raises an uncaught `ValueError` instead of `_unavailable()`. Additionally, calling `read_resource(..., byte_budget=-1)` directly hits `:118` (`0 > -1`) and raises `"resource exceeds byte budget"` with `data={"size_bytes": 0, "budget": -1}` rather than refusing an invalid budget.
  - **Fix:** Guard `await fs.locate(str(path))` with `except ValueError: raise _unavailable()` and reject `bool`/non-`int`/`< 0` `byte_budget` up front.

### Notes

- **Per-request HTTP authority isolation (EXECUTED):** Interleaving concurrent `alice` and `bob` requests on the same legacy `2025-11-25` session (including immediate disconnect races after `initialize` and `POST`) and across modern `2026-07-28` requests showed zero cross-request leakage or `ContextVar` staleness; `mcp==2.3.0`'s `JSONRPCDispatcher` snapshots per-message `contextvars.Context` and `_HTTPAuthMiddleware` binds and cleans up `scope[_SCOPE_AUTH_KEY]` per request.
- **Authorization header & anonymous gate (EXECUTED):** Missing, duplicate, malformed (`Basic`, leading/trailing/double spaces, tab, non-ASCII), and rejected headers all return HTTP `401` with `WWW-Authenticate: Bearer` and `vfs.unauthenticated`; `allow_anonymous=True` admits only an absent header and still rejects malformed/duplicate/failed headers with `401` and exact `verify_token` call counts (0 for absent/malformed/duplicate, 1 for bearer).
- **Startup validation & open-posture inventory (EXECUTED):** System `default_authority` on `fs` is refused on both transports even with `allow_open=True`; `open_postures()` on SQLite executes 1 `SELECT` after provisioning (`WHERE principal_id = ? AND level IN (?, ?, ?) ORDER BY path_prefix`); open child mounts with `deny_ops=("write",)` are still refused; failed inspectors and mid-inspection topology mutations raise `RuntimeError` even with `allow_open=True`; `allow_open=True` emits one `WARNING` per open binding propagating to logger `vfs.mcp`.
- **`resources/read` and `read_bounded` (EXECUTED):** Leak parity (`-32602 "resource not found"`, `data={"uri": uri}`) holds identically across missing, hidden, denied, bare-listed (`list`-only), read-less mount, and road directories; `/.vfs/trash/...` enforces normal grants; exact UTF-8 and binary `B-1`/`B`/`B+1` and `budget=0` boundaries pass; TOCTOU oversize, revoke, file-to-directory, corrupt `size_bytes`, `BodyCheck` integrity mismatch, and the `GENERIC` dialect floor behave per spec; PostgreSQL SQL compiles to `octet_length(vfs_blobs.data) <= ...` and `octet_length(vfs_content.content) <= ...`.
- **Tool surfaces, `cli` deadline tightening, D57, shielding (EXECUTED):** `/mcp` exposes `cli` alone (exact Landing 1 `CLI_DESCRIPTION`, closed schema, zero directory probes on `cwd`, unbounded-int `timeout_ms` clipping against host and 10,000 ms wire ceilings); `/mcp/verbs` exposes 21 tools on `InMemoryStorage` with `limit.maximum == 32768` on `ls`/`tree`/`glob` while leaving `ls(paths=...)` and `glob(max_count=...)` uninjected; `mkedge` sets `"agent"` for service actors and `"user"` otherwise; all `DEVELOPER_OPS` return `-32602` on both endpoints and `destroy` never calls `fs.destroy`; live HTTP disconnect shields admitted mutations (`write`) while cancelling slow reads (`read`), and server cancellation leaves `fs` open.
- **Static gates (EXECUTED):** `ruff check src/ tests/`, `ruff format --check src/ tests/`, `ty check src/ tests/`, and `tests/lint/` (55 passed) are all clean.

## Disposition

All findings from this review were fixed and verified before continuing to Phase B4:

- **H1 (Fixed):** Removed the duplicate unreachable `profile.body_slice is None` check in `src/vfs/storage/backends/database/point_reads.py` (already enforced by `DatabaseStorage.read_bounded`), and added targeted tests covering `src/vfs/base.py:_read_bounded` (closed router, read-less mount, close-after-failure), `DatabaseStorage.open_postures` provisioning failure (`src/vfs/storage/backends/database/backend.py`), and `read_bounded_row` `TRASH_ROOT` (`wrong_kind`) and negative `size_bytes` (`unavailable`) branches.
- **H2 (Fixed):** Added `_safe_key` in `src/vfs/mcp/cli.py` to replace lone Unicode surrogates and bound unknown key names to 64 characters before embedding them in `detail`, with regression tests in `tests/mcp/test_cli.py`.
- **M1 (Fixed):** Restricted the `client_id` / `actor_for_client` fallback branch in `src/vfs/mcp/serve.py` to user subjects (`verified.get("kind", "user") == "user"`), with a regression test in `tests/mcp/test_serve.py`.
- **M2 (Fixed):** Rewrote `tests/shell/test_budgets.py::test_deadline_ms_host_budget_and_lowering` to spy `Deadline.after` and stub `run_line`, asserting exact `4.0` second forwarding without wall-clock assertions or Wasm timing races.
- **M3 (Fixed):** Added `documentation/how-to/expose-over-mcp.md` (registered in `documentation/navigation.json`) and updated `documentation/reference/python-api/authority.md` to document `default_actor` on `authority_from_token`.
- **L1 (Fixed):** Passed `redirect_slashes=False` to `Starlette` in `src/vfs/mcp/serve.py` and verified `404` on `/mcp/` and `/mcp/verbs/`.
- **L2 (Fixed):** Normalized `host.lower() in _LOOPBACK_HOSTS` and included portless loopback hosts and origins alongside `:*` entries in `_security_settings_for`, with a unit test in `tests/mcp/test_serve.py`.
- **L3 (Fixed):** Restricted `_parse_bearer` in `src/vfs/mcp/serve.py` to visible ASCII characters (`0x21..0x7E`), rejecting ASCII control characters before verification, with unit tests in `tests/mcp/test_serve.py`.
- **L4 (Fixed):** Validated non-negative non-bool integer `byte_budget` up front and guarded `await fs.locate(str(path))` with `except ValueError: raise _unavailable()` in `src/vfs/mcp/resources.py`, with unit tests in `tests/mcp/test_resources.py`.

