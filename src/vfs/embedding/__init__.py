"""Embedding providers: the seam ``rebuild`` fills ``chunks.embedding`` through.

``provider`` holds the protocol and the CPU-provider base; ``hashing``
the deterministic zero-dependency floor; ``model2vec``, ``openai`` and
``langchain`` the adapters, each importing its library lazily or not at
all so the core stays dependency-free.
"""

from vfs.embedding.hashing import HASH_DIMENSION, HashEmbeddingProvider, hash_embedding
from vfs.embedding.langchain import LangChainEmbeddingProvider
from vfs.embedding.model2vec import Model2VecEmbeddingProvider
from vfs.embedding.openai import OpenAIEmbeddingProvider
from vfs.embedding.provider import (
    Embedded,
    EmbeddingProvider,
    LocalEmbeddingProvider,
    estimate_tokens,
    qualified_model_id,
)
from vfs.embedding.spec import embedder_from_spec
from vfs.models.vector import NativeEmbeddingConfig

__all__ = [
    "HASH_DIMENSION",
    "Embedded",
    "EmbeddingProvider",
    "HashEmbeddingProvider",
    "LangChainEmbeddingProvider",
    "LocalEmbeddingProvider",
    "Model2VecEmbeddingProvider",
    "NativeEmbeddingConfig",
    "OpenAIEmbeddingProvider",
    "embedder_from_spec",
    "estimate_tokens",
    "hash_embedding",
    "qualified_model_id",
]
