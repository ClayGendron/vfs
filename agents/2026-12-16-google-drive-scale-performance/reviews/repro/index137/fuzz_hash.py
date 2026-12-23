"""Fuzz the Rust hash_embedding against the dev-era Python reference (hashlib.blake2b + engine tokenize).

Tokenize is forced through the Unicode scanner by appending a non-ASCII separator, so the
ASCII fast path is also checked against the scanner it claims to equal.
"""

import hashlib
import math
import random
import string
import sys
from itertools import pairwise

from vfs.native import extension

ext = extension()


def tokenize_ref(text: str) -> list[str]:
    return ext.tokenize(text + " —")


def ref_embed(text: str, dim: int) -> list[float]:
    buckets = [0.0] * dim
    tokens = tokenize_ref(text)
    for feature in tokens + [f"{a} {b}" for a, b in pairwise(tokens)]:
        d = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        v = int.from_bytes(d, "little")
        buckets[v % dim] += 1.0 if v >> 63 else -1.0
    n = math.sqrt(sum(w * w for w in buckets)) or 1.0
    return [w / n for w in buckets]


rng = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 7)
ALPH = string.ascii_letters + string.digits + "_ \n\t.-\r\x00"
UNI = "éÉßẞİıΣσςǅ́̀ﬁＡａ٣中文字😀Kµ"
mismatch_tok = mismatch_emb = 0
cases = 0


def gen() -> str:
    kind = rng.random()
    n = rng.choice([0, 1, 2, 5, 30, 200, 2000])
    if kind < 0.4:
        return "".join(rng.choice(ALPH) for _ in range(n))
    if kind < 0.7:
        return "".join(rng.choice(ALPH + UNI) for _ in range(n))
    # Tokens at the 64-byte cap so bigrams straddle the 128-byte block.
    a = "".join(rng.choice(string.ascii_lowercase) for _ in range(rng.choice([62, 63, 64, 65])))
    b = "".join(rng.choice(string.ascii_lowercase) for _ in range(rng.choice([62, 63, 64, 65])))
    c = "".join(rng.choice(string.ascii_lowercase + "é") for _ in range(rng.choice([31, 32, 33, 64])))
    return f"{a} {b} {c} {a}_{b}"


for _ in range(4000):
    t = gen()
    cases += 1
    if ext.tokenize(t) != tokenize_ref(t):
        mismatch_tok += 1
        if mismatch_tok < 4:
            print("TOKENIZE MISMATCH", repr(t[:120]))
    for dim in (64, 1536, 99_991):
        if ext.hash_embedding(t, dim) != ref_embed(t, dim):
            mismatch_emb += 1
            if mismatch_emb < 4:
                print("EMBED MISMATCH", dim, repr(t[:120]))
# batch path across the parallel threshold
texts = [gen() for _ in range(300)]
batch = ext.hash_embedding_batch(texts, 256)
bad_batch = sum(1 for t, v in zip(texts, batch, strict=True) if v != ref_embed(t, 256))
# lengths of hashed features: max bigram bytes
print(f"cases={cases} tokenize_mismatch={mismatch_tok} embed_mismatch={mismatch_emb} batch_mismatch={bad_batch}")
