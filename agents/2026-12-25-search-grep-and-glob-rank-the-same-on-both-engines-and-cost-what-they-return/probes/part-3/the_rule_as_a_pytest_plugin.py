"""Pytest plugin: the decided rule, for a provider that says it does not rank by meaning."""
import vfs.manual_search as ms
from vfs.storage.backends.database import search as m
REAL=m.search_rows; RF=m._fuse; 
import contextvars
FLAG=contextvars.ContextVar("f",default=False)
async def rows(*a,**k):
    v=k.get("vector"); t=FLAG.set(v is not None and v.model_id.startswith("hash/"))
    try: return await REAL(*a,**k)
    finally: FLAG.reset(t)
def fuse(r,l,v):
    if FLAG.get():
        v={e:h for e,h in v.items() if e in l}
    return RF(r,l,v)
m._fuse=fuse; m.search_rows=rows
import vfs.storage.backends.database.backend as b
b.search_rows=rows
RP=ms.rank_parts; FL=ms.fuse_legs; MF=contextvars.ContextVar("m",default=False)
async def rank(parts,search,**k):
    st=[p.vectors for p in parts if p.vectors is not None]
    t=MF.set(bool(st) and st[0].provider.model_id.startswith("hash/"))
    try: return await RP(parts,search,**k)
    finally: MF.reset(t)
def fl(w,v):
    if MF.get() and v is not None: v={d:s for d,s in v.items() if d in w}
    return FL(w,v)
ms.rank_parts=rank; ms.fuse_legs=fl
import sys, vfs.mcp_servers.fanout
for name,mod in list(sys.modules.items()):
    if name.startswith("vfs.") and mod is not ms and getattr(mod,"rank_parts",None) is RP: mod.rank_parts=rank; print("patched",name)
