"""Regenerate the notebook fixture with 256-dimensional local model vectors."""

from __future__ import annotations

import json
import struct
import sys
from pathlib import Path
from typing import LiteralString, cast

import psycopg
from model2vec import StaticModel
from pipeline import WORDS, notebook

from vfs.embedding import Model2VecEmbeddingProvider
from vfs.storage.backends.database.embed import unit_vector

DIM = 256
COUNT = 10_000
QUERY_COUNT = 32


def main(model: str, root: str) -> None:
    provider = Model2VecEmbeddingProvider(StaticModel.from_pretrained(model))
    prompts = [
        f"Report {(n * 613) % COUNT:07} section {n % 10} {WORDS[n]} {WORDS[n + 1]} {WORDS[n + 2]}"
        for n in range(QUERY_COUNT)
    ]
    (Path(root) / "model_queries.json").write_text(json.dumps([unit_vector(v) for v in provider.embed_batch(prompts)]))
    with psycopg.connect() as pg:
        pg.execute("CREATE SCHEMA model")
        pg.execute("SET search_path TO model,public")
        pg.execute("CREATE UNLOGGED TABLE entries AS SELECT * FROM vec1m.entries WHERE entry_id < 10000")
        pg.execute("ALTER TABLE entries ADD PRIMARY KEY (entry_id)")
        pg.execute("CREATE INDEX entry_rights ON entries(bucket,entry_id)")
        pg.execute(
            "CREATE UNLOGGED TABLE chunks(id int NOT NULL,entry_id int NOT NULL, embedding vector(256) NOT NULL)"
        )
        binary = struct.Struct(f"!hh{DIM}f")
        with pg.cursor().copy("COPY chunks FROM STDIN (FORMAT binary)") as stream:
            stream.set_types(["int4", "int4", "bytea"])
            for start in range(0, COUNT, 32):
                texts = [
                    c["source"]
                    for i in range(start, min(COUNT, start + 32))
                    for c in json.loads(notebook(i, 1))["cells"]
                ]
                for i, vector in enumerate(provider.embed_batch(texts), start=start * 10):
                    encoded = binary.pack(DIM, 0, *unit_vector(vector))
                    stream.write_row((i, i // 10, encoded))
        pg.execute("CREATE INDEX chunk_owner ON chunks(entry_id)")
        rights = (Path(__file__).with_name("ddl") / "rights.sql").read_text()
        pg.execute(cast("LiteralString", rights))
        pg.execute("ANALYZE entries")
        pg.execute("ANALYZE chunks")
        count = pg.execute("SELECT count(*) FROM chunks").fetchone()
        assert count == (COUNT * 10,)


if __name__ == "__main__":
    main(*sys.argv[1:])
