"""Print, for each driver call over 0.2 s, the vfs frames that awaited it and when it began."""
import asyncio, time
from sqlalchemy import event, Engine
import greenlet, traceback
from aiosqlite import core
T0=time.perf_counter(); OUT=[]
run=core.Connection._execute
async def _execute(self, fn, *a, **k):
    t=time.perf_counter()
    task=asyncio.current_task(); fr=[]
    c=task.get_coro()
    while c is not None and len(fr)<40:
        f=getattr(c,'cr_frame',None) or getattr(c,'gi_frame',None) or getattr(c,'ag_frame',None)
        if f and ('src/vfs' in f.f_code.co_filename or '/tests/' in f.f_code.co_filename): fr.append(f"{f.f_code.co_name}:{f.f_lineno}")
        c=getattr(c,'cr_await',None) or getattr(c,'gi_yieldfrom',None) or getattr(c,'ag_await',None)
    if 'BEGIN IMM' in str(a):
        g=greenlet.getcurrent(); 
        while g.parent is not None: g=g.parent
        fr+=['|']+[x.name for x in traceback.extract_stack(g.gr_frame) if 'src/vfs' in x.filename or '/tests/' in x.filename] if g.gr_frame else []
    try: return await run(self, fn, *a, **k)
    finally:
        d=time.perf_counter()-t
        if d>0.2: OUT.append(f"at {t-T0:.1f} for {d:.2f}s {str(a)[:50]} {task.get_name()} {' '.join(fr)[:600]}")
core.Connection._execute=_execute
def pytest_terminal_summary(terminalreporter):
    for l in OUT: terminalreporter.write_line(l)
