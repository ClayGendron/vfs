"""Build a deterministic corpus for the search review.  usage: build.py URL NFILES"""
import asyncio, random, sys, time
from vfs.storage.backends.database import DatabaseStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path

URL, N = sys.argv[1], int(sys.argv[2])
SYSTEM = Authority.system()
rng = random.Random(7)
WORDS = [f"w{i:04d}" for i in range(3000)] + ["lantern", "harbor", "quartz", "meadow"]
weights = [1.0 / (i + 1) for i in range(len(WORDS))]


def body(i: int) -> str:
    lines = []
    for _ in range(rng.randint(150, 350)):
        lines.append(" ".join(rng.choices(WORDS, weights, k=10)))
    if i % 97 == 0:
        lines.append("lantern quartz rare marker")
    return "\n".join(lines) + "\n"


def paths(n: int) -> list[str]:
    out = []
    wide = n // 20  # 5% under /wide
    for i in range(n):
        if i < wide:
            out.append(f"/wide/d{i // 10:04d}/f{i % 10}.md")
        else:
            out.append(f"/d{i // 10:05d}/f{i % 10}.md")
    return out


async def main() -> None:
    st = DatabaseStorage(url=URL, embedder=HashEmbeddingProvider(64))
    ps = paths(N)
    t = time.time()
    for k in range(0, N, 2000):
        ents = [Entry(path=Path(p), content=body(i)) for i, p in enumerate(ps[k : k + 2000], start=k)]
        r = await st.write(entries=ents, parents=True, authority=SYSTEM)
        assert r.success, r.errors
    print("written", N, time.time() - t, flush=True)
    # zero-vector file: tokenless
    await st.write(entries=[Entry(path=Path("/pub/empty.yaml"), content="---\n...\n")], parents=True, authority=SYSTEM)
    assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await st.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success
    # anonymous: a public file inside a hidden directory, a hidden file inside a public directory
    assert (await st.set_posture(path=Path("/d00100/f1.md"), posture="read", authority=SYSTEM)).success
    await st.write(entries=[Entry(path=Path("/pub/secret.md"), content="lantern quartz pubsecret\n"),
                            Entry(path=Path("/pub/open.md"), content="lantern quartz pubopen\n")],
                   parents=True, authority=SYSTEM)
    assert (await st.set_posture(path=Path("/pub/secret.md"), posture="none", authority=SYSTEM)).success
    # carol: one wide grant (5%)
    assert (await st.grant(path=Path("/wide"), principal="carol", level="read", authority=SYSTEM)).success
    # bob: 1000 point grants on files outside /wide, 5% if N=20000
    others = [p for p in ps if not p.startswith("/wide")]
    picks = random.Random(11).sample(others, min(1000, len(others)))
    t = time.time()
    for p in picks:
        assert (await st.grant(path=Path(p), principal="bob", level="read", authority=SYSTEM)).success
    print("grants", time.time() - t, flush=True)
    t = time.time()
    r = await st.rebuild()
    assert r.success, r.errors
    print("rebuild", time.time() - t, flush=True)
    await st.close()


asyncio.run(main())
