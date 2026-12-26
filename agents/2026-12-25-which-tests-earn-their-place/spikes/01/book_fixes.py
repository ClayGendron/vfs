"""The fault each Remove or Merge test was added with, put back: does a test that stays fail for it?"""
DB = "src/vfs/storage/backends/database/"
T = "tests/storage/database/"
CONF = "tests/storage/test_conformance.py"


def m(path, old, new, *scope, **more):
    return dict(edits=[(path, old, new)], scope=list(scope), **more)


MUTANTS = {
    "FX-bump-guard": m(DB + "writes.py", "        if matched != len(chunk):\n            raise StaleSnapshot(f\"{len(chunk) - matched} parent(s)", "        if False:\n            raise StaleSnapshot(f\"{len(chunk) - matched} parent(s)", T + "test_coherence.py", T + "test_writes.py", why="67aa7bdc3"),
    "FX-bump-live": m(DB + "writes.py", "entry.c.path == incoming.c.v_path, entry.c.deleted_at.is_(None))", "entry.c.path == incoming.c.v_path)", T + "test_coherence.py", T + "test_writes.py", T + "test_trash.py", T + "test_races.py", why="67aa7bdc3"),
    "FX-redrive-classify": m(DB + "writes.py", "    if profile.guard_miss == \"redrive\":\n        raise StaleSnapshot(f\"{len(missed)} guarded update(s) missed their snapshot\")\n    present", "    present", T + "test_coherence.py", T + "test_writes.py", why="67aa7bdc3"),
    "FX-first-touch": m(DB + "engine.py", "            except StaleSnapshot as exc:\n                return self.classify_failure(exc, context=\"first touch\")\n", "            except StaleSnapshot:\n                raise\n", T + "test_coherence.py", T + "test_engine.py", CONF, why="82f9754e6"),
    "FX-read-exhausted": m(DB + "core.py", "return classified(ErrorKind.conflict, retryable=True, detail=detail, data=data)\n        origin", "return classified(ErrorKind.conflict, retryable=False, detail=detail, data=data)\n        origin", T + "test_coherence.py", T + "test_engine.py", T + "test_core.py", T + "test_failures.py", why="0c200b45a"),
    "FX-embed-split": m(DB + "embed.py", "            if len(batch) == 1:\n                return Embedding([], None, tuple(batch))", "            if len(batch) >= 1:\n                return Embedding([], None, tuple(batch))", T + "test_embed.py", why="ae0be9561"),
    "FX-embed-canary": m(DB + "embed.py", "            middle = len(batch) // 2", "            middle = 1", T + "test_embed.py", why="ae0be9561"),
    "FX-tail-or": m(DB + "lexical.py", "    if profile.tuple_in:\n        triples", "    if False:\n        triples", T + "test_lexical.py", T + "test_search.py", "tests/ranking", why="be80a65b5"),
    "FX-walk-wall": m(DB + "traverse.py", "    level = 0\n    while frontier and (request.depth is None or level < request.depth):\n        if deadline is not None and deadline.expired():", "    level = 0\n    while frontier and (request.depth is None or level < request.depth):\n        if False:", T + "test_traverse.py", why="9c41cb122"),
    "FX-walk-no-wall": m(DB + "traverse.py", "    deadline = Deadline.after(WALL_TIME_BUDGET)\n", "    deadline = None\n", T + "test_traverse.py", why="9c41cb122"),
    "FX-seam-silent": m(DB + "topology.py", 'await seam("transfer:post-collect")', "pass", T + "test_coherence.py", T + "test_topology.py", T + "test_races.py", T + "test_labels.py", why="67aa7bdc3"),
    "FX-merge-same-error": m("src/vfs/results/envelope.py", "            if e not in seen:\n                seen.append(e)", "            if not seen:\n                seen.append(e)", "tests/results", "tests/base/test_dispatch.py", why="cdd21ea54"),
    "FX-merge-no-dedup": m("src/vfs/results/envelope.py", "            if e not in seen:\n                seen.append(e)", "            if True:\n                seen.append(e)", "tests/results", "tests/base/test_dispatch.py", why="cdd21ea54"),
}
