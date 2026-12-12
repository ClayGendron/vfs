"""Resolve an embedder name string into an :class:`~vfs.embedding.EmbeddingProvider`.

Supported specs carry no credentials:

- ``hash`` or ``hash:<dim>`` — deterministic zero-dependency :class:`~vfs.embedding.HashEmbeddingProvider`.
- ``model2vec`` or ``model2vec:<model>`` — offline :class:`~vfs.embedding.Model2VecEmbeddingProvider`.
- ``openai:<model>`` or ``openai:<model>@<dim>`` — :class:`~vfs.embedding.OpenAIEmbeddingProvider`
  reading ``OPENAI_API_KEY`` from the environment and importing ``openai`` lazily.
"""

from __future__ import annotations

import importlib
import os
from typing import TYPE_CHECKING, Final

from vfs.embedding.hashing import HASH_DIMENSION, HashEmbeddingProvider
from vfs.embedding.model2vec import DEFAULT_MODEL, Model2VecEmbeddingProvider
from vfs.embedding.openai import OpenAIEmbeddingProvider

if TYPE_CHECKING:
    from vfs.embedding.provider import EmbeddingProvider

SUPPORTED_EMBEDDER_SCHEMES: Final[tuple[str, ...]] = ("hash", "model2vec", "openai")
"""Schemes accepted by :func:`embedder_from_spec`."""


def _parse_positive_int(raw: str, *, what: str) -> int:
    if not (raw.isascii() and raw.isdigit()):
        msg = f"invalid {what} {raw!r}: expected a positive integer"
        raise ValueError(msg)
    value = int(raw)
    if value < 1:
        msg = f"invalid {what} {raw!r}: expected a positive integer"
        raise ValueError(msg)
    return value


def embedder_from_spec(spec: str) -> EmbeddingProvider:
    """Resolve a colon-delimited embedder *spec* into an :class:`~vfs.embedding.EmbeddingProvider`.

    Supported schemes are ``hash``, ``model2vec``, and ``openai``. Credentials
    are never accepted in *spec*: the ``openai`` scheme reads
    ``OPENAI_API_KEY`` from ``os.environ`` and never echoes it in error text.
    """
    schemes = ", ".join(SUPPORTED_EMBEDDER_SCHEMES)
    if not isinstance(spec, str) or not spec.strip():
        msg = f"embedder spec must be a nonblank string (supported schemes: {schemes})"
        raise ValueError(msg)

    raw_scheme, sep, raw_rest = spec.strip().partition(":")
    scheme = raw_scheme.strip()
    rest = raw_rest.strip()

    if scheme == "hash":
        if not sep:
            return HashEmbeddingProvider(dimension=HASH_DIMENSION)
        dim = _parse_positive_int(rest, what="hash dimension")
        return HashEmbeddingProvider(dimension=dim)

    if scheme == "model2vec":
        if not sep:
            return Model2VecEmbeddingProvider(model_name=DEFAULT_MODEL)
        if not rest:
            msg = "model2vec embedder spec requires a model name after ':'"
            raise ValueError(msg)
        return Model2VecEmbeddingProvider(model_name=rest)

    if scheme == "openai":
        if not sep or not rest:
            msg = "openai embedder spec requires 'openai:<model>' or 'openai:<model>@<dim>'"
            raise ValueError(msg)
        if "@" in rest:
            model_part, _, dim_part = rest.partition("@")
            model = model_part.strip()
            if not model:
                msg = "openai embedder spec requires a model name before '@'"
                raise ValueError(msg)
            dimensions: int | None = _parse_positive_int(dim_part.strip(), what="openai dimensions")
        else:
            model = rest
            dimensions = None

        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            msg = "openai embedder requires a nonblank OPENAI_API_KEY environment variable"
            raise ValueError(msg)
        try:
            openai_mod = importlib.import_module("openai")
        except ImportError as exc:
            msg = "openai embedder needs the 'openai' package: install vfs-py[openai]"
            raise ImportError(msg) from exc
        return OpenAIEmbeddingProvider(openai_mod.AsyncOpenAI(api_key=api_key), model, dimensions=dimensions)

    msg = f"unknown embedder scheme {scheme!r} (supported schemes: {schemes})"
    raise ValueError(msg)
