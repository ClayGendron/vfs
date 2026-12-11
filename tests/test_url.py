"""Tests for ``router_from_url`` signature, dispatch, driver rules, and credential masking."""

from __future__ import annotations

import inspect
import logging
import warnings
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path as FsPath

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.exc import NoSuchModuleError
from sqlalchemy.pool import StaticPool

import vfs.mcp
import vfs.url
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends import DatabaseStorage, PostgresStorage, SQLiteStorage
from vfs.url import router_from_url


async def test_router_from_url_signature_and_dispatch(
    tmp_path: FsPath,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Signature, re-export identity, engine dispatch, error handling, and credential redaction."""
    assert vfs.mcp.router_from_url is vfs.url.router_from_url
    sig = inspect.signature(router_from_url)
    assert list(sig.parameters) == ["url", "schema", "embedder", "posture", "authority", "engine_arguments"]
    assert sig.parameters["url"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    for name in ("schema", "embedder", "posture", "authority", "engine_arguments"):
        assert sig.parameters[name].kind is inspect.Parameter.KEYWORD_ONLY

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)

        # 1. Plain SQLite file path -> SQLiteStorage
        db_file = tmp_path / "app.db"
        auth = Authority.of(Principal("alice", kind="user"))
        fs_file = router_from_url(
            f"sqlite+aiosqlite:///{db_file}",
            embedder="hash:32",
            posture="read",
            authority=auth,
        )
        assert isinstance(fs_file, AsyncVirtualFileSystem)
        root = fs_file.mounts()[0].storage
        assert isinstance(root, SQLiteStorage)
        assert fs_file._default_authority == auth
        await fs_file.close()

        # 2. In-memory SQLite and query-bearing SQLite -> DatabaseStorage with StaticPool, embedder=None preserved
        fs_mem = router_from_url("sqlite+aiosqlite:///:memory:", embedder=None, posture="none")
        mem_storage = fs_mem.mounts()[0].storage
        assert type(mem_storage) is DatabaseStorage
        assert isinstance(mem_storage.engine.pool, StaticPool)
        assert mem_storage.embedder is None
        await fs_mem.close()

        fs_query = router_from_url(
            make_url(f"sqlite+aiosqlite:///{tmp_path / 'q.db'}?cache=shared"),
            embedder=HashEmbeddingProvider(dimension=16),
        )
        assert type(fs_query.mounts()[0].storage) is DatabaseStorage
        await fs_query.close()

        # 3. PostgreSQL asyncpg and psycopg -> PostgresStorage with schema (no live DB contact on init)
        fs_pg = router_from_url(
            "postgresql+asyncpg://user:pass@127.0.0.1:5432/vfsdb",
            schema="tenant_a",
            posture="read",
        )
        assert isinstance(fs_pg.mounts()[0].storage, PostgresStorage)
        await fs_pg.close()

        fs_pg_psy = router_from_url(
            "postgresql+psycopg://user:pass@127.0.0.1:5432/vfsdb",
            schema="tenant_b",
        )
        assert isinstance(fs_pg_psy.mounts()[0].storage, PostgresStorage)
        await fs_pg_psy.close()

        # 4. Unknown dialect on generic floor -> DatabaseStorage with WARNING and search withheld
        def _fake_db_storage(**kwargs: Any) -> DatabaseStorage:
            return DatabaseStorage(url="sqlite+aiosqlite:///:memory:", posture=kwargs["posture"])

        caplog.set_level(logging.WARNING)
        with pytest.raises(ValueError, match="unsupported or non-async database dialect"):
            router_from_url("nosuchdialect+async://u:supersecret@host/db")

        monkeypatch.setattr(vfs.url, "DatabaseStorage", _fake_db_storage)
        fs_other = router_from_url("duckdb+async://host/db", posture="read")
        assert isinstance(fs_other.mounts()[0].storage, DatabaseStorage)
        await fs_other.close()

        # Simulate generic-floor DatabaseStorage (search withheld) using a real fake dialect name check.
        def _fake_no_module(**kwargs: Any) -> Any:
            raise NoSuchModuleError("no module")

        monkeypatch.setattr(vfs.url, "DatabaseStorage", _fake_no_module)
        with pytest.raises(ValueError, match="unsupported or non-async database dialect") as exc_other:
            router_from_url("otherdb+drv://u:s3cr3t@host/db")
        assert "s3cr3t" not in str(exc_other.value)
        assert exc_other.value.__cause__ is None

    assert not [w for w in caught if issubclass(w.category, ResourceWarning)]

    # 5. Refused bare sync drivers, invalid posture, bad authority, bad embedder, missing postgres extras.
    with pytest.raises(ValueError, match=r"sqlite\+aiosqlite"):
        router_from_url("sqlite:///sync.db")
    with pytest.raises(ValueError, match=r"postgresql\+asyncpg"):
        router_from_url("postgresql://user:pass@localhost/db")
    with pytest.raises(ValueError, match="invalid posture"):
        router_from_url("sqlite+aiosqlite:///:memory:", posture="superadmin")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="Authority"):
        router_from_url("sqlite+aiosqlite:///:memory:", authority="alice")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="embedder"):
        router_from_url("sqlite+aiosqlite:///:memory:", embedder=123)  # ty: ignore[invalid-argument-type]

    # Missing postgres driver dependencies translate cleanly without leaking URLs.
    def _raise_missing(mod_name: str) -> Any:
        def _boom(**kwargs: Any) -> Any:
            raise ModuleNotFoundError(f"No module named {mod_name!r}", name=mod_name)

        return _boom

    monkeypatch.setattr(vfs.url, "PostgresStorage", _raise_missing("asyncpg"))
    with pytest.raises(ImportError, match=r"vfs-py\[postgres\]") as exc_pg:
        router_from_url("postgresql+asyncpg://u:pw123@host/db")
    assert "pw123" not in str(exc_pg.value) and exc_pg.value.__cause__ is None

    monkeypatch.setattr(vfs.url, "PostgresStorage", _raise_missing("psycopg"))
    with pytest.raises(ImportError, match=r"psycopg\[binary\]"):
        router_from_url("postgresql+psycopg://u:pw123@host/db")

    monkeypatch.setattr(vfs.url, "PostgresStorage", _raise_missing("other_dep"))
    with pytest.raises(ImportError, match="missing dependency 'other_dep'"):
        router_from_url("postgresql+asyncpg://u:pw123@host/db")

    monkeypatch.setattr(vfs.url, "DatabaseStorage", _raise_missing("aiomysql"))
    with pytest.raises(ImportError, match="missing dependency 'aiomysql'") as exc_generic_mod:
        router_from_url("mysql+aiomysql://u:pw_secret_987@host:3306/db")
    assert "pw_secret_987" not in str(exc_generic_mod.value) and exc_generic_mod.value.__cause__ is None

    # 6. Invalid / blank / non-str URLs never leak secret passwords in str(exc) or __cause__.
    for bad_url in ("", "   ", 123, "not a url ://u:TOPSECRET_PW@host:badport/db"):
        with pytest.raises(ValueError, match="invalid database URL") as exc_bad:
            router_from_url(bad_url)  # ty: ignore[invalid-argument-type]
        assert "TOPSECRET_PW" not in str(exc_bad.value)
        assert exc_bad.value.__cause__ is None
