"""Tests for ``embedder_from_spec`` across hash, model2vec, and openai schemes."""

from __future__ import annotations

import importlib
import types
from typing import Any

import pytest

import vfs.embedding
import vfs.embedding.model2vec as m2v_mod
from vfs.embedding import (
    HashEmbeddingProvider,
    Model2VecEmbeddingProvider,
    OpenAIEmbeddingProvider,
    embedder_from_spec,
)


class _FakeStaticModel:
    dim = 128

    def __init__(self, name: str) -> None:
        self.name = name

    def encode(self, texts: list[str]) -> list[list[float]]:
        return [[0.0] * self.dim for _ in texts]


class _FakeStaticLoader:
    @staticmethod
    def from_pretrained(name: str) -> _FakeStaticModel:
        return _FakeStaticModel(name)


class _FakeAsyncOpenAI:
    def __init__(self, *, api_key: str) -> None:
        self.api_key = api_key


@pytest.fixture
def offline_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stub model2vec and openai imports so spec resolution runs offline."""
    monkeypatch.setattr(m2v_mod, "static_model_loader", lambda: _FakeStaticLoader)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-secret")
    fake_openai = types.SimpleNamespace(AsyncOpenAI=_FakeAsyncOpenAI)
    real_import = importlib.import_module

    def _patched_import(name: str, package: str | None = None) -> Any:
        if name == "openai":
            return fake_openai
        return real_import(name, package)

    monkeypatch.setattr(importlib, "import_module", _patched_import)


def test_embedder_from_spec_reexported_at_package_root() -> None:
    """``vfs.embedding.embedder_from_spec`` re-exports the canonical resolver."""
    assert vfs.embedding.embedder_from_spec is embedder_from_spec


@pytest.mark.parametrize(
    ("spec", "expected_cls", "expected_id"),
    [
        ("hash", HashEmbeddingProvider, HashEmbeddingProvider().model_id),
        ("hash:128", HashEmbeddingProvider, HashEmbeddingProvider(dimension=128).model_id),
        (
            "model2vec",
            Model2VecEmbeddingProvider,
            Model2VecEmbeddingProvider(_FakeStaticModel("minishlab/potion-base-8M")).model_id,
        ),
        (
            "model2vec:minishlab/potion-base-8M",
            Model2VecEmbeddingProvider,
            Model2VecEmbeddingProvider(
                _FakeStaticModel("minishlab/potion-base-8M"),
                model_name="minishlab/potion-base-8M",
            ).model_id,
        ),
        (
            "openai:text-embedding-3-small",
            OpenAIEmbeddingProvider,
            OpenAIEmbeddingProvider(_FakeAsyncOpenAI(api_key="k"), "text-embedding-3-small").model_id,
        ),
        (
            "openai:text-embedding-3-small@1024",
            OpenAIEmbeddingProvider,
            OpenAIEmbeddingProvider(_FakeAsyncOpenAI(api_key="k"), "text-embedding-3-small", dimensions=1024).model_id,
        ),
    ],
)
def test_embedder_from_spec_resolves_scheme_to_provider(
    spec: str,
    expected_cls: type[Any],
    expected_id: str,
    offline_providers: None,
) -> None:
    """Every supported spec resolves offline to the exact provider class and model_id."""
    provider = embedder_from_spec(spec)
    assert isinstance(provider, expected_cls)
    assert provider.model_id == expected_id


@pytest.mark.parametrize("api_key", [None, "   "], ids=["missing", "blank"])
def test_embedder_from_spec_openai_requires_api_key(
    api_key: str | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OpenAI specs fail clearly when ``OPENAI_API_KEY`` is unset or blank."""
    if api_key is None:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("OPENAI_API_KEY", api_key)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        embedder_from_spec("openai:text-embedding-3-small")


def test_embedder_from_spec_openai_missing_extra_redacts_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing ``openai`` package raises ``ImportError`` naming ``vfs-py[openai]`` without echoing the key."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-do-not-echo")
    real_import = importlib.import_module

    def _missing_openai(name: str, package: str | None = None) -> Any:
        if name == "openai":
            raise ModuleNotFoundError("No module named 'openai'", name="openai")
        return real_import(name, package)

    monkeypatch.setattr(importlib, "import_module", _missing_openai)
    with pytest.raises(ImportError, match=r"vfs-py\[openai\]") as exc_oai:
        embedder_from_spec("openai:text-embedding-3-small")
    assert "sk-do-not-echo" not in str(exc_oai.value)


def test_embedder_from_spec_model2vec_missing_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing ``model2vec`` package raises ``ImportError`` naming ``vfs-py[embed-local]``."""
    real_import = importlib.import_module

    def _missing_m2v(name: str, package: str | None = None) -> Any:
        if name == "model2vec":
            raise ModuleNotFoundError("No module named 'model2vec'", name="model2vec")
        return real_import(name, package)

    monkeypatch.setattr(importlib, "import_module", _missing_m2v)
    with pytest.raises(ImportError, match=r"vfs-py\[embed-local\]"):
        embedder_from_spec("model2vec")


@pytest.mark.parametrize(
    "bad_spec",
    [
        "",
        "   ",
        123,
        "unknown:x",
        "hash:",
        "hash:0",
        "hash:-1",
        "hash:abc",
        "model2vec:",
        "openai:",
        "openai:@1024",
        "openai:text-embedding-3-small@0",
        "openai:text-embedding-3-small@bad",
    ],
)
def test_embedder_from_spec_rejects_malformed_spec(bad_spec: object) -> None:
    """Malformed or non-string embedder specs raise ``ValueError``."""
    with pytest.raises(ValueError):
        embedder_from_spec(bad_spec)  # ty: ignore[invalid-argument-type]
