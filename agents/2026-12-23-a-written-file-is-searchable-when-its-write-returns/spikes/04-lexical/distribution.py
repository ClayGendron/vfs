"""The per-chunk and per-file distributions: bytes, chunks, tokens, distinct terms, posting rows by shape."""

from __future__ import annotations

from collections import Counter

from common import corpus, counted, quantiles, save, split

files = corpus()
texts = split(files)
chunk_terms, chunk_tokens, chunk_bytes = [], [], []
per_file: dict[str, list[float]] = {k: [] for k in ("bytes", "chunks", "chunk_bytes", "loose_rows", "file_terms")}
df: Counter[str] = Counter()
term_bytes = postings = 0
median_band = []
for file, chunks in zip(files, texts, strict=True):
    docs = [counted(text) for text in chunks]
    union = set().union(*(d.tfs for d in docs))
    for d in docs:
        chunk_terms.append(len(d.tfs))
        chunk_tokens.append(d.dl)
        chunk_bytes.append(len(d.text.encode()))
        df.update(d.tfs.keys())
        term_bytes += sum(len(t.encode()) for t in d.tfs)
        postings += len(d.tfs)
    size = len(file.body.encode())
    row = (size, len(chunks), sum(len(d.text.encode()) for d in docs), sum(len(d.tfs) for d in docs), len(union))
    for key, value in zip(per_file, row, strict=True):
        per_file[key].append(value)
    if 3500 <= size <= 4700:
        median_band.append(row)
band = {k: quantiles([r[i] for r in median_band]) for i, k in enumerate(per_file)}
save(
    "distribution.json",
    {
        "files": len(files),
        "chunks": len(chunk_terms),
        "postings": postings,
        "vocabulary": len(df),
        "mean_term_bytes": round(term_bytes / postings, 2),
        "df1_terms": sum(1 for v in df.values() if v == 1),
        "top_df": [(t, round(n / len(chunk_terms), 3)) for t, n in df.most_common(12)],
        "per_chunk": {
            "distinct_terms": quantiles(chunk_terms),
            "tokens": quantiles(chunk_tokens),
            "bytes": quantiles(chunk_bytes),
        },
        "per_file": {k: quantiles(v) for k, v in per_file.items()},
        "files_of_3500_to_4700_bytes": {"files": len(median_band), **band},
    },
)
