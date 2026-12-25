"""What `StaticModel.from_pretrained` leaves open, and what it asks the Hub for, with a model built here.

Run with `-W error::ResourceWarning`. A second argument names a folder that holds another version of the
library, which is then imported in place of the installed one.
"""

from __future__ import annotations

import gc
import hashlib
import struct
import sys
import tempfile
from pathlib import Path

if len(sys.argv) > 1:
    sys.path.insert(0, sys.argv[1])

import huggingface_hub
import model2vec
import model2vec.persistence.persistence as persistence
import numpy as np
from tokenizers import Tokenizer, models, pre_tokenizers

raised: list[str] = []
sys.unraisablehook = lambda hook: raised.append(f"{type(hook.exc_value).__name__}: {str(hook.exc_value)[:40]}")

asked: list[tuple[str, dict[str, object]]] = []


def refused(name: str, **options: object) -> str:
    asked.append((name, options))
    raise RuntimeError("the probe reaches no Hub")


words = ["[UNK]", "alpha", "bravo", "cat", "delta"]
tokenizer = Tokenizer(models.WordLevel({word: place for place, word in enumerate(words)}, unk_token="[UNK]"))
tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
rng = np.random.default_rng(7)
model = model2vec.StaticModel(rng.random((5, 8), dtype=np.float32), tokenizer, normalize=True)

with tempfile.TemporaryDirectory() as folder:
    cache = Path(folder) / "models--acme--tiny" / "snapshots" / "0001"
    cache.mkdir(parents=True)
    model.save_pretrained(cache)
    gc.collect()
    raised.clear()

    print(f"- version loaded: {persistence.__file__.split('site-packages/')[-1].split('/p3/')[-1]}")
    loaded = model2vec.StaticModel.from_pretrained(cache)
    print(f"- unraisable while loading from a folder, before any collection: {raised}")
    texts = {"two words": "alpha cat", "2,000 words": "alpha bravo cat delta delta " * 400}
    for name, text in texts.items():
        vector = loaded.encode([text])[0]
        digest = hashlib.sha256(struct.pack("<8f", *(float(v) for v in vector))).hexdigest()
        print(f"- vector digest, {name}: {digest[:16]}")

    huggingface_hub.snapshot_download = refused
    persistence.huggingface_hub.snapshot_download = refused
    sys.modules["model2vec.persistence.hf"].HF_HUB_CACHE = folder
    for options in ({}, {"force_download": False}):
        asked.clear()
        try:
            model2vec.StaticModel.from_pretrained("acme/tiny", **options)
            answer = "loaded"
        except RuntimeError as exc:
            answer = f"raised: {exc}"
        print(f"- a cached name, options {options}: {answer}; Hub asked {len(asked)} times")
