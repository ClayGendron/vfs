"""Probe 2: inspect SQLAlchemy URL parsing, password masking, storage dispatch, and embedder spec parsing."""

from __future__ import annotations

import asyncio
import importlib
import os
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from vfs.embedding import (
    EmbeddingProvider,
    HashEmbeddingProvider,
    Model2VecEmbeddingProvider,
    OpenAIEmbeddingProvider,
)
from vfs.embedding.hashing import HASH_DIMENSION
from vfs.embedding.model2vec import DEFAULT_MODEL
from vfs.storage.backends import DatabaseStorage, InMemoryStorage, PostgresStorage, SQLiteStorage


def probe_urls() -> None:
    print("=== 1. SQLAlchemy make_url parsing & password masking ===")
    samples = [
        "sqlite+aiosqlite:///relative.db",
        "sqlite+aiosqlite:////tmp/abs.db",
        "sqlite+aiosqlite:///:memory:",
        "sqlite+aiosqlite://",
        "sqlite+aiosqlite:///file::memory:?uri=true",
        "sqlite+aiosqlite:///x.db?timeout=30",
        "sqlite:///sync.db",
        "postgresql+asyncpg://app:s3cr3t_pw@db.example.com:5432/vfs",
        "postgresql+psycopg://app:s3cr3t_pw@db.example.com/vfs",
        "postgresql://app:s3cr3t_pw@db.example.com/vfs",
        "mysql+aiomysql://app:s3cr3t_pw@db.example.com/vfs",
        "not_a_url_with_s3cr3t_pw",
        "postgresql+asyncpg://app:s3cr3t_pw@db:badport/vfs",
    ]
    for raw in samples:
        try:
            u = make_url(raw)
            print(
                f"  OK  driver={u.drivername!r} backend={u.get_backend_name()!r} "
                f"driver_only={u.get_driver_name()!r} db={u.database!r} query={dict(u.query)!r} "
                f"masked={u.render_as_string(hide_password=True)!r}"
            )
        except Exception as exc:
            leaks = "s3cr3t_pw" in str(exc)
            print(f"  ERR {type(exc).__name__} leaks_secret={leaks} msg={str(exc)!r}")


async def probe_storage_construction() -> None:
    print("\n=== 2. Storage construction on URL variants ===")
    with tempfile.TemporaryDirectory() as tmp:
        db_file = Path(tmp) / "test.db"
        cases: list[tuple[str, str]] = [
            ("sqlite+aiosqlite file", f"sqlite+aiosqlite:///{db_file}"),
            ("sqlite+aiosqlite :memory:", "sqlite+aiosqlite:///:memory:"),
            ("sqlite+aiosqlite empty", "sqlite+aiosqlite://"),
            ("sqlite+aiosqlite uri query", f"sqlite+aiosqlite:///file:{db_file}?uri=true"),
            ("bare sqlite sync driver", f"sqlite:///{db_file}"),
            ("postgresql+asyncpg", "postgresql+asyncpg://app:s3cr3t_pw@127.0.0.1:5432/vfs"),
            ("postgresql+psycopg", "postgresql+psycopg://app:s3cr3t_pw@127.0.0.1:5432/vfs"),
            ("bare postgresql sync driver", "postgresql://app:s3cr3t_pw@127.0.0.1:5432/vfs"),
        ]
        for label, raw in cases:
            try:
                u = make_url(raw)
                st = DatabaseStorage(url=u)
                print(f"  OK  {label}: {type(st).__name__} dialect={st._host.profile.name!r} caps_has_search={'search' in st.capabilities()}")
                await st.close()
            except Exception as exc:
                leaks = "s3cr3t_pw" in str(exc)
                print(f"  ERR {label}: {type(exc).__name__} leaks_secret={leaks} msg={str(exc)!r}")

        # Verify PostgresStorage vs SQLiteStorage
        try:
            pg = PostgresStorage(url="postgresql+asyncpg://app:s3cr3t_pw@127.0.0.1:5432/vfs", schema="vfs")
            print(f"  OK  PostgresStorage(asyncpg, schema='vfs'): dialect={pg._host.profile.name!r}")
            await pg.close()
        except Exception as exc:
            print(f"  ERR PostgresStorage(asyncpg): {type(exc).__name__}: {exc}")

        try:
            pg2 = PostgresStorage(url="postgresql+psycopg://app:s3cr3t_pw@127.0.0.1:5432/vfs")
            print(f"  OK  PostgresStorage(psycopg): dialect={pg2._host.profile.name!r}")
            await pg2.close()
        except Exception as exc:
            print(f"  ERR PostgresStorage(psycopg): {type(exc).__name__}: {exc}")

        sq = SQLiteStorage(path=db_file, posture="none")
        print(f"  OK  SQLiteStorage(path, posture='none'): dialect={sq._host.profile.name!r}")
        await sq.close()

        mem = InMemoryStorage()
        print(f"  OK  InMemoryStorage(): embedder={type(mem._host.embedder).__name__}")
        await mem.close()


def parse_embedder_spec(spec: str, *, openai_client_factory: Any = None) -> EmbeddingProvider:
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError("embedder spec must be a nonblank string (supported schemes: hash, model2vec, openai)")
    scheme, sep, rest = spec.partition(":")
    scheme = scheme.strip()
    rest = rest.strip()
    if scheme == "hash":
        if not sep or not rest:
            return HashEmbeddingProvider(dimension=HASH_DIMENSION)
        if not rest.isdigit() or int(rest) < 1:
            raise ValueError(f"hash embedder dimension must be a positive integer, got {rest!r}")
        return HashEmbeddingProvider(dimension=int(rest))
    if scheme == "model2vec":
        model_name = rest if (sep and rest) else DEFAULT_MODEL
        return Model2VecEmbeddingProvider(model_name=model_name)
    if scheme == "openai":
        if not sep or not rest:
            raise ValueError("openai embedder spec must name a model, e.g. openai:text-embedding-3-small[@1024]")
        model_part, at, dim_part = rest.partition("@")
        model = model_part.strip()
        if not model:
            raise ValueError("openai embedder spec must name a model before '@'")
        dimensions: int | None = None
        if at:
            if not dim_part.isdigit() or int(dim_part) < 1:
                raise ValueError(f"embedder dimension after '@' must be a positive integer, got {dim_part!r}")
            dimensions = int(dim_part)
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("openai embedder requires the OPENAI_API_KEY environment variable")
        if openai_client_factory is not None:
            client = openai_client_factory(api_key=api_key)
        else:
            try:
                openai_mod = importlib.import_module("openai")
            except ImportError as exc:
                msg = "openai embedder needs the 'openai' package: install vfs-py[openai]"
                raise ImportError(msg) from exc
            client = openai_mod.AsyncOpenAI(api_key=api_key)
        return OpenAIEmbeddingProvider(client, model, dimensions=dimensions)
    raise ValueError(f"unknown embedder scheme {scheme!r}; supported schemes: hash, model2vec, openai")


def probe_embedders() -> None:
    print("\n=== 3. Embedder spec parsing & model_id parity ===")
    h1 = parse_embedder_spec("hash")
    assert h1.model_id == HashEmbeddingProvider().model_id
    h2 = parse_embedder_spec("hash:128")
    assert h2.model_id == HashEmbeddingProvider(128).model_id
    print("  hash:", h1.model_id, "| hash:128:", h2.model_id)

    prev = os.environ.pop("OPENAI_API_KEY", None)
    try:
        try:
            parse_embedder_spec("openai:text-embedding-3-small@1024")
            raise AssertionError("should have failed without OPENAI_API_KEY")
        except ValueError as exc:
            print("  openai without env:", exc)

        os.environ["OPENAI_API_KEY"] = "sk-test-never-echoed"
        fake_client = object()
        o1 = parse_embedder_spec("openai:text-embedding-3-small@1024", openai_client_factory=lambda api_key: fake_client)
        assert o1.model_id == OpenAIEmbeddingProvider(fake_client, "text-embedding-3-small", dimensions=1024).model_id
        o2 = parse_embedder_spec("openai:text-embedding-3-small", openai_client_factory=lambda api_key: fake_client)
        assert o2.model_id == OpenAIEmbeddingProvider(fake_client, "text-embedding-3-small").model_id
        print("  openai@1024:", o1.model_id, "| openai default:", o2.model_id)
    finally:
        if prev is None:
            os.environ.pop("OPENAI_API_KEY", None)
        else:
            os.environ["OPENAI_API_KEY"] = prev

    for bad in ("", "unknown:x", "hash:0", "hash:-5", "hash:abc", "openai:", "openai:@1024", "openai:text-embedding-3-small@bad", "openai:text-embedding-3-small@0"):
        try:
            parse_embedder_spec(bad)
            raise AssertionError(f"should have failed: {bad!r}")
        except ValueError as exc:
            print(f"  rejected {bad!r}: {exc}")


async def main() -> None:
    probe_urls()
    await probe_storage_construction()
    probe_embedders()


if __name__ == "__main__":
    asyncio.run(main())
