"""The hashing embedder's oracle.

``hashlib``'s BLAKE2b, one digest a feature, integer buckets and one
division: slow and obviously right. The buckets are whole numbers and the
engine takes the same square root and the same quotient of them, so the
vectors are bit-comparable with the engine's.
"""

from __future__ import annotations

import hashlib
import math
import struct

from tests.support.oracles.lexical import pure_tokenize


def pure_hash_embedding(text: str, dimension: int) -> list[float]:
    """The unit vector of *text*'s hashed tokens and bigrams in *dimension* buckets."""
    tokens = pure_tokenize(text)
    buckets = [0] * dimension
    for index, token in enumerate(tokens):
        for feature in (token, f"{tokens[index - 1]} {token}") if index else (token,):
            digest = struct.unpack("<Q", hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest())[0]
            buckets[digest % dimension] += 1 if (digest >> 63) else -1
    norm = math.sqrt(sum(w * w for w in buckets))
    scale = 1.0 if norm == 0.0 else norm
    return [w / scale for w in buckets]
