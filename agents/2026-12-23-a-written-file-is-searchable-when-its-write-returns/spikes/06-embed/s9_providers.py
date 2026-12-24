"""What a 10,000-file write asks of each provider: chunks, estimated tokens, requests under the declared caps, local speed.

model2vec's own model could not be fetched (huggingface.co is refused here), so its library runs a made-up table of the
default model's shape, 29,528 tokens by 256: the speed is the library's, the vectors mean nothing.
"""

from __future__ import annotations

import re
import time
from collections import Counter

import numpy as np
from common import corpus, save
from model2vec import StaticModel
from tokenizers import Tokenizer, models, normalizers, pre_tokenizers

from vfs.embedding import HashEmbeddingProvider, Model2VecEmbeddingProvider
from vfs.embedding.langchain import LangChainEmbeddingProvider
from vfs.embedding.openai import OpenAIEmbeddingProvider
from vfs.models.chunk import Chunk
from vfs.paths import Path
from vfs.storage.backends.database.embed import EmbedRow, token_batched

FILES = 10_000
texts: list[str] = []
sample = list(corpus(2_000, seed=0))
for path, body in sample:
    texts += [piece.content for piece in Chunk.split(file=Path(path), content=body, ext=path.rsplit(".", 1)[-1])]
scale = FILES // len(sample)
rows = [EmbedRow(i, None, body) for i, body in enumerate(texts * scale)]

words = Counter(w for body in texts for w in re.findall(r"[a-z]+|[^\sa-z]", body.lower()))
vocab = {"[UNK]": 0, "[PAD]": 1}
for piece in [chr(c) for c in range(33, 127)] + ["##" + chr(c) for c in range(97, 123)] + [w for w, _ in words.most_common(29_000)]:
    vocab.setdefault(piece, len(vocab))
tokenizer = Tokenizer(models.WordPiece(vocab, unk_token="[UNK]"))
tokenizer.normalizer = normalizers.BertNormalizer()
tokenizer.pre_tokenizer = pre_tokenizers.BertPreTokenizer()
table = np.random.default_rng(6).normal(size=(len(vocab), 256)).astype(np.float32)
providers = {
    "hash 256": HashEmbeddingProvider(dimension=256),
    "model2vec 256, made-up table": Model2VecEmbeddingProvider(StaticModel(table, tokenizer), model_name="made-up"),
}


def speed(provider) -> dict:
    batch = (texts * 2)[:8_192]
    provider.embed_batch(batch[:64])
    wall, cpu = time.perf_counter(), time.process_time()
    for at in range(0, len(batch), 2_048):
        provider.embed_batch(batch[at : at + 2_048])
    wall, cpu = time.perf_counter() - wall, time.process_time() - cpu
    return {"chunks": len(batch), "chunks_per_wall_s": round(len(batch) / wall), "chunks_per_cpu_s": round(len(batch) / cpu)}


openai = OpenAIEmbeddingProvider(None, "text-embedding-3-small")
chain = LangChainEmbeddingProvider(None, model_id="x/y", dimension=1536)
tokens = sum(openai.estimate_tokens(body) for body in texts) * scale
out = {
    "files": FILES,
    "chunks": len(rows),
    "tokens_estimated": tokens,
    "tokens_per_file": tokens // FILES,
    "tokens_per_chunk": tokens // len(rows),
    "requests": {
        "openai caps (2,048 inputs, 300,000 tokens)": sum(1 for _ in token_batched(rows, openai)),
        "langchain caps (1,000 inputs)": sum(1 for _ in token_batched(rows, chain)),
    },
    "local": {name: speed(provider) for name, provider in providers.items()},
}
rates = {"1 M tokens a minute": 1_000_000, "5 M": 5_000_000, "10 M": 10_000_000}
out["minutes for the batch at a rate limit"] = {name: round(tokens / rate, 1) for name, rate in rates.items()}
requests = out["requests"]["openai caps (2,048 inputs, 300,000 tokens)"]
out["seconds for the batch at four requests in flight"] = {
    f"{latency} s a request": round(requests / 4 * latency, 1) for latency in (0.2, 1.0, 3.0)
}
save("s9_providers", out)
