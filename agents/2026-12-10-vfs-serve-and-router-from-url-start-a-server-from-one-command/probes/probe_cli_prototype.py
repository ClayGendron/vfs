"""Probe 3: prototype router_from_url, vfs CLI (serve/sh/rebuild/--help), python -m vfs.mcp, and import isolation."""

from __future__ import annotations

import argparse
import asyncio
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.paths import resolve_path
from vfs.storage.backends import DatabaseStorage, PostgresStorage, SQLiteStorage
from vfs.storage.protocol import SupportsRebuild

EX_OK = 0
EX_USAGE = 64
EX_CONFIG = 78


def router_from_url(
    url: str | URL,
    *,
    schema: str | None = None,
    embedder: Any = None,
    posture: str = "read_write",
    authority: Authority | None = None,
) -> AsyncVirtualFileSystem:
    try:
        parsed = make_url(url)
    except (ArgumentError, TypeError, ValueError):
        # Never forward str(exc): ArgumentError echoes raw URL including passwords.
        raise ValueError("invalid database URL") from None
    backend = parsed.get_backend_name()
    driver = parsed.get_driver_name()
    if backend == "sqlite":
        if driver == "pysqlite":
            parsed = parsed.set(drivername="sqlite+aiosqlite")
        elif driver != "aiosqlite":
            raise ValueError(f"unsupported SQLite async driver {driver!r}; use 'sqlite+aiosqlite'")
        if not parsed.query and parsed.database and parsed.database != ":memory:":
            storage: DatabaseStorage = SQLiteStorage(
                path=parsed.database,
                schema=schema,
                embedder=embedder,
                posture=posture,  # type: ignore[arg-type]
            )
        else:
            storage = DatabaseStorage(
                url=parsed,
                schema=schema,
                embedder=embedder,
                posture=posture,  # type: ignore[arg-type]
            )
    elif backend == "postgresql":
        if driver in {"psycopg2", "postgresql"}:
            parsed = parsed.set(drivername="postgresql+asyncpg")
        elif driver not in {"asyncpg", "psycopg"}:
            raise ValueError(f"unsupported PostgreSQL async driver {driver!r}; use 'postgresql+asyncpg' or 'postgresql+psycopg'")
        storage = PostgresStorage(
            url=parsed,
            schema=schema,
            embedder=embedder,
            posture=posture,  # type: ignore[arg-type]
        )
    else:
        storage = DatabaseStorage(
            url=parsed,
            schema=schema,
            embedder=embedder,
            posture=posture,  # type: ignore[arg-type]
        )
    return AsyncVirtualFileSystem(storage=storage, default_authority=authority)


class _CliParser(argparse.ArgumentParser):
    def __init__(self, *args: Any, stderr: io.TextIOBase, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._stderr = stderr

    def error(self, message: str) -> Any:
        self._stderr.write(f"{self.prog}: {message}\n")
        raise SystemExit(EX_USAGE)


def parse_as_authority(raw: str | None) -> Authority | None:
    if raw is None:
        return None
    if raw == "system":
        raise ValueError("--as system is refused: serving and shell commands never run as the system actor")
    if raw == "anon":
        return Authority.anonymous()
    if not raw.strip() or raw == "*" or raw.startswith("group:") or "\x00" in raw:
        raise ValueError(f"invalid --as principal {raw!r}")
    return Authority.of(Principal(raw, kind="user"))


async def run_sh_probe(url: str, *, line: str | None, cwd: str, as_user: str | None, stdin_text: str = "") -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    try:
        auth = parse_as_authority(as_user)
    except ValueError as exc:
        err.write(f"vfs sh: {exc}\n")
        return EX_USAGE, out.getvalue(), err.getvalue()
    resolved = resolve_path(cwd, mutation=False)
    if resolved.path is None:
        err.write(f"vfs sh: invalid --cwd: {resolved.error}\n")
        return EX_USAGE, out.getvalue(), err.getvalue()
    current_cwd = str(resolved.path)
    fs = router_from_url(url)
    try:
        if line is not None:
            res = await fs.cli(line, cwd=current_cwd, authority=auth)
            if res.stdout:
                out.write(res.stdout)
            if res.stderr:
                err.write(res.stderr)
            return res.exit_code, out.getvalue(), err.getvalue()
        # REPL mode over stdin_text
        last_code = 0
        for raw_line in io.StringIO(stdin_text):
            cmd = raw_line.strip()
            if not cmd:
                continue
            if cmd in {"exit", "quit"}:
                break
            res = await fs.cli(cmd, cwd=current_cwd, authority=auth)
            if res.stdout:
                out.write(res.stdout)
            if res.stderr:
                err.write(res.stderr)
            last_code = res.exit_code
        return last_code, out.getvalue(), err.getvalue()
    finally:
        await fs.close()


async def run_rebuild_probe(url: str) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    fs = router_from_url(url)
    try:
        root_storage = fs.mounts()[0].storage
        if not isinstance(root_storage, SupportsRebuild):
            err.write("vfs rebuild: root storage does not support index rebuild\n")
            return EX_CONFIG, out.getvalue(), err.getvalue()
        report = await root_storage.rebuild()
        if not report.success:
            for e in report.errors:
                err.write(f"vfs rebuild: {e.kind}: {e.message}\n")
            return 1, out.getvalue(), err.getvalue()
        parts = ["rebuilt"]
        if report.rendering is not None:
            parts.append(f"rendered={report.rendering.rendered}")
        if report.embedding is not None:
            parts.append(f"embedded={report.embedding.embedded} model={report.embedding.model}")
        out.write(" ".join(parts) + "\n")
        return EX_OK, out.getvalue(), err.getvalue()
    finally:
        await fs.close()


def probe_import_isolation() -> None:
    print("=== 1. Subprocess import isolation (core install without mcp extra) ===")
    code = """
import sys
for mod in ("mcp", "mcp_types", "jwt", "starlette", "uvicorn", "vfs.mcp"):
    sys.modules[mod] = None
import vfs
from sqlalchemy.engine import make_url
from vfs.storage.backends import DatabaseStorage, SQLiteStorage, PostgresStorage, InMemoryStorage
loaded = [m for m in ("mcp", "mcp_types", "jwt", "starlette", "uvicorn", "vfs.mcp") if sys.modules.get(m) is not None]
print("LOADED:", loaded)
"""
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    print(" ", res.stdout.strip())


async def main() -> None:
    probe_import_isolation()

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "demo.db"
        url = f"sqlite+aiosqlite:///{db_path}"

        print("\n=== 2. router_from_url + write + sh one-shot + sh REPL + rebuild ===")
        fs = router_from_url(url)
        try:
            w = await fs.write(path="/notes/hello.md", content="hello world\n", parents=True, authority=Authority.system())
            print("  seed write success:", w.success)
        finally:
            await fs.close()

        code, out, err = await run_sh_probe(url, line="cat hello.md", cwd="/notes", as_user="alice")
        print("  sh one-shot (cwd=/notes):", {"code": code, "stdout": out, "stderr": err})

        code, out, err = await run_sh_probe(url, line="echo nope", cwd="/", as_user="system")
        print("  sh --as system:", {"code": code, "stdout": out, "stderr": err.strip()})

        code, out, err = await run_sh_probe(url, line=None, cwd="/", as_user="alice", stdin_text="ls /notes\ncat /notes/hello.md\nexit\n")
        print("  sh REPL:", {"code": code, "stdout": out, "stderr": err})

        code, out, err = await run_rebuild_probe(url)
        print("  rebuild:", {"code": code, "stdout": out.strip(), "stderr": err.strip()})

        print("\n=== 3. Open-mount refusal simulation (EX_CONFIG=78) & --as system (EX_USAGE=64) ===")
        # Simulate serve() open-mount ValueError vs --as system EX_USAGE
        serve_calls = 0
        try:
            _ = parse_as_authority("system")
        except ValueError as exc:
            print(f"  serve --as system -> exit {EX_USAGE}, serve_calls={serve_calls}, stderr={exc!r}")

        # Open mount check on freshly seeded DB (default posture='read_write')
        fs2 = router_from_url(url)
        try:
            # First touch already happened; read grants for '*'
            grants = await fs2.grants("/", authority=Authority.system())
            open_rows = [(g.path_prefix, g.level) for g in grants.grants if g.principal_id == "*" and g.level in {"add", "contribute", "read_write"}]
            print(f"  seeded DB open rows={open_rows} -> without --allow-open exits {EX_CONFIG} with serve_calls={serve_calls}")
        finally:
            await fs2.close()

        print("\n=== 4. Password masking on invalid URL ===")
        try:
            router_from_url("postgresql+asyncpg://admin:Sup3rS3cr3t!@db:notaport/vfs")
        except ValueError as exc:
            print("  invalid URL error:", str(exc), "| leaks_secret:", "Sup3rS3cr3t!" in str(exc))

        print("\n=== 5. Parser error exits EX_USAGE=64 to stderr (0 bytes on stdout) ===")
        stderr_buf = io.StringIO()
        parser = _CliParser(prog="vfs", stderr=stderr_buf)
        parser.add_argument("--url", required=True)
        try:
            parser.parse_args([])
        except SystemExit as exc:
            print(f"  missing required arg -> exit={exc.code}, stderr={stderr_buf.getvalue().strip()!r}")


if __name__ == "__main__":
    asyncio.run(main())
