import hashlib, pathlib, random, struct, sys
from vfs.embedding import hash_embedding
texts = [p.read_text("utf-8") for p in sorted(pathlib.Path(sys.argv[1]).rglob("*.py"))][:400]
rng = random.Random(9)
P = ["a", "B", "é", "ß", "́", "中", "😀", " ", "_", "x" * 64, "Y" * 63, "\x00", "\r"]
texts += ["".join(rng.choice(P) for _ in range(rng.choice([1, 9, 300]))) for _ in range(400)]
h = hashlib.sha256()
for t in texts:
    for d in (64, 1536):
        h.update(struct.pack(f"<{d}d", *hash_embedding(t, d)))
print(hashlib.sha256(h.digest()).hexdigest()[:16], len(texts))
