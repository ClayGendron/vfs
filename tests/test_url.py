"""Tests for ``router_from_url`` signature, dispatch, driver rules, and credential masking."""

from __future__ import annotations

import inspect
import warnings
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterator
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


def _missing_module_raiser(mod_name: str) -> Any:
    def _boom(**kwargs: Any) -> Any:
        raise ModuleNotFoundError(f"No module named {mod_name!r}", name=mod_name)

    return _boom


@pytest.fixture
def no_resource_warnings() -> Iterator[None]:
    """Assert that closing a constructed router emits zero ``ResourceWarning`` records."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        yield
    assert not [w for w in caught if issubclass(w.category, ResourceWarning)]


def test_mcp_reexports_router_from_url() -> None:
    """``vfs.mcp.router_from_url`` is the exact same function object as ``vfs.url.router_from_url``."""
    assert vfs.mcp.router_from_url is vfs.url.router_from_url


def test_router_from_url_signature_keyword_only_options() -> None:
    """``url`` is positional-or-keyword and every optional argument is keyword-only in fixed order."""
    sig = inspect.signature(router_from_url)
    assert list(sig.parameters) == ["url", "schema", "embedder", "posture", "authority", "engine_arguments"]
    assert sig.parameters["url"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    for name in ("schema", "embedder", "posture", "authority", "engine_arguments"):
        assert sig.parameters[name].kind is inspect.Parameter.KEYWORD_ONLY


async def test_router_from_url_plain_sqlite_file_uses_sqlite_storage(
    tmp_path: FsPath,
    no_resource_warnings: None,
) -> None:
    """Plain SQLite file URLs construct ``SQLiteStorage`` and attach ``default_authority``."""
    db_file = tmp_path / "app.db"
    auth = Authority.of(Principal("alice", kind="user"))
    fs = router_from_url(
        f"sqlite+aiosqlite:///{db_file}",
        embedder="hash:32",
        posture="read",
        authority=auth,
    )
    try:
        assert isinstance(fs, AsyncVirtualFileSystem)
        root = fs.mounts()[0].storage
        assert isinstance(root, SQLiteStorage)
        assert fs._default_authority == auth
    finally:
        await fs.close()


async def test_router_from_url_in_memory_sqlite_uses_static_pool_database_storage(
    no_resource_warnings: None,
) -> None:
    """In-memory SQLite URLs route to ``DatabaseStorage`` with ``StaticPool`` and preserve ``embedder=None``."""
    fs = router_from_url("sqlite+aiosqlite:///:memory:", embedder=None, posture="none")
    try:
        storage = fs.mounts()[0].storage
        assert type(storage) is DatabaseStorage
        assert isinstance(storage.engine.pool, StaticPool)
        assert storage.embedder is None
    finally:
        await fs.close()


async def test_router_from_url_query_sqlite_url_uses_database_storage(
    tmp_path: FsPath,
    no_resource_warnings: None,
) -> None:
    """Query-bearing SQLite ``URL`` objects route to ``DatabaseStorage`` and accept an ``EmbeddingProvider``."""
    fs = router_from_url(
        make_url(f"sqlite+aiosqlite:///{tmp_path / 'q.db'}?cache=shared"),
        embedder=HashEmbeddingProvider(dimension=16),
    )
    try:
        assert type(fs.mounts()[0].storage) is DatabaseStorage
    finally:
        await fs.close()


@pytest.mark.parametrize(
    ("url", "schema", "posture"),
    [
        ("postgresql+asyncpg://user:pass@127.0.0.1:5432/vfsdb", "tenant_a", "read"),
        ("postgresql+psycopg://user:pass@127.0.0.1:5432/vfsdb", "tenant_b", "read_write"),
    ],
    ids=["asyncpg", "psycopg"],
)
async def test_router_from_url_postgresql_async_drivers_use_postgres_storage(
    url: str,
    schema: str,
    posture: Any,
    no_resource_warnings: None,
) -> None:
    """PostgreSQL async drivers construct ``PostgresStorage`` without contacting the server on init."""
    fs = router_from_url(url, schema=schema, posture=posture)
    try:
        assert isinstance(fs.mounts()[0].storage, PostgresStorage)
    finally:
        await fs.close()


async def test_router_from_url_unknown_dialect_dispatches_to_database_storage(
    monkeypatch: pytest.MonkeyPatch,
    no_resource_warnings: None,
) -> None:
    """An async dialect outside SQLite/PostgreSQL falls through to ``DatabaseStorage``."""

    def _fake_db_storage(**kwargs: Any) -> DatabaseStorage:
        return DatabaseStorage(url="sqlite+aiosqlite:///:memory:", posture=kwargs["posture"])

    monkeypatch.setattr(vfs.url, "DatabaseStorage", _fake_db_storage)
    fs = router_from_url("duckdb+async://host/db", posture="read")
    try:
        assert isinstance(fs.mounts()[0].storage, DatabaseStorage)
    finally:
        await fs.close()


def test_router_from_url_unresolvable_unknown_dialect_raises_value_error() -> None:
    """An unknown dialect with no installed SQLAlchemy plugin raises ``ValueError`` without leaking secrets."""
    with pytest.raises(ValueError, match="unsupported or non-async database dialect") as exc:
        router_from_url("nosuchdialect+async://u:supersecret@host/db")
    assert "supersecret" not in str(exc.value)
    assert exc.value.__cause__ is None


def test_router_from_url_no_such_module_redacts_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """``NoSuchModuleError`` from ``DatabaseStorage`` becomes ``ValueError`` with credentials suppressed."""

    def _fake_no_module(**kwargs: Any) -> Any:
        raise NoSuchModuleError("no module")

    monkeypatch.setattr(vfs.url, "DatabaseStorage", _fake_no_module)
    with pytest.raises(ValueError, match="unsupported or non-async database dialect") as exc:
        router_from_url("otherdb+drv://u:s3cr3t@host/db")
    assert "s3cr3t" not in str(exc.value)
    assert exc.value.__cause__ is None


@pytest.mark.parametrize(
    ("url", "expected_hint"),
    [
        ("sqlite:///sync.db", r"sqlite\+aiosqlite"),
        ("postgresql://user:pass@localhost/db", r"postgresql\+asyncpg"),
    ],
    ids=["sqlite-sync", "postgresql-sync"],
)
def test_router_from_url_refuses_sync_driver(url: str, expected_hint: str) -> None:
    """Sync SQLite and PostgreSQL URLs are refused with a hint naming the required async driver."""
    with pytest.raises(ValueError, match=expected_hint):
        router_from_url(url)


def test_router_from_url_rejects_invalid_posture() -> None:
    """Unknown posture strings raise ``ValueError``."""
    with pytest.raises(ValueError, match="invalid posture"):
        router_from_url("sqlite+aiosqlite:///:memory:", posture="superadmin")  # ty: ignore[invalid-argument-type]


def test_router_from_url_rejects_non_authority() -> None:
    """Passing a non-``Authority`` object for ``authority`` raises ``TypeError``."""
    with pytest.raises(TypeError, match="Authority"):
        router_from_url("sqlite+aiosqlite:///:memory:", authority="alice")  # ty: ignore[invalid-argument-type]


def test_router_from_url_rejects_invalid_embedder_type() -> None:
    """Passing an unsupported ``embedder`` type raises ``TypeError``."""
    with pytest.raises(TypeError, match="embedder"):
        router_from_url("sqlite+aiosqlite:///:memory:", embedder=123)  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize(
    ("missing_mod", "url", "expected_msg"),
    [
        ("asyncpg", "postgresql+asyncpg://u:pw123@host/db", r"vfs-py\[postgres\]"),
        ("psycopg", "postgresql+psycopg://u:pw123@host/db", r"psycopg\[binary\]"),
        ("other_dep", "postgresql+asyncpg://u:pw123@host/db", "missing dependency 'other_dep'"),
    ],
    ids=["asyncpg", "psycopg", "other-dep"],
)
def test_router_from_url_postgres_missing_dependency_redacts_credentials(
    missing_mod: str,
    url: str,
    expected_msg: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing PostgreSQL driver modules translate to ``ImportError`` with no URL credentials or ``__cause__``."""
    monkeypatch.setattr(vfs.url, "PostgresStorage", _missing_module_raiser(missing_mod))
    with pytest.raises(ImportError, match=expected_msg) as exc:
        router_from_url(url)
    assert "pw123" not in str(exc.value)
    assert exc.value.__cause__ is None


def test_router_from_url_generic_missing_dependency_redacts_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing driver modules on generic dialects raise ``ImportError`` with credentials redacted."""
    monkeypatch.setattr(vfs.url, "DatabaseStorage", _missing_module_raiser("aiomysql"))
    with pytest.raises(ImportError, match="missing dependency 'aiomysql'") as exc:
        router_from_url("mysql+aiomysql://u:pw_secret_987@host:3306/db")
    assert "pw_secret_987" not in str(exc.value)
    assert exc.value.__cause__ is None


@pytest.mark.parametrize(
    "bad_url",
    ["", "   ", 123, "not a url ://u:TOPSECRET_PW@host:badport/db"],
    ids=["empty", "blank", "non-str", "malformed-with-password"],
)
def test_router_from_url_invalid_url_redacts_credentials(bad_url: object) -> None:
    """Invalid, blank, or non-string URLs raise ``ValueError`` without leaking secrets or ``__cause__``."""
    with pytest.raises(ValueError, match="invalid database URL") as exc:
        router_from_url(bad_url)  # ty: ignore[invalid-argument-type]
    assert "TOPSECRET_PW" not in str(exc.value)
    assert exc.value.__cause__ is None


def test_router_from_url_sqlite_url_the_engine_refuses_raises_value_error() -> None:
    """A SQLite URL that parses but the engine refuses raises ``ValueError`` and never echoes its password."""
    with pytest.raises(ValueError, match="invalid database URL") as exc:
        router_from_url("sqlite+aiosqlite://user:TOPSECRET_PW@/tmp/x.db")
    assert "TOPSECRET_PW" not in str(exc.value)
    assert exc.value.__cause__ is None
