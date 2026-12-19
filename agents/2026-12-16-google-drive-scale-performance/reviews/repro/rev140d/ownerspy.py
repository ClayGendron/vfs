import sys, os, runpy
sys.path.insert(0, os.path.dirname(__file__))
from vfs.storage.backends.database import search as S, lexical as L
orig_reach, orig_rank = S.visible_reach, S.chunk_ranking
async def reach(*a, **k):
    r = await orig_reach(*a, **k); print("REACH base", r.base[:6], "n", len(r.base), "ordinals", r.ordinals, "deltas", r.deltas[:3]); return r
async def rank(*a, **k):
    r = await orig_rank(*a, **k); print("RANK depth", a[5], "len", len(r)); return r
S.visible_reach, S.chunk_ranking = reach, rank
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
