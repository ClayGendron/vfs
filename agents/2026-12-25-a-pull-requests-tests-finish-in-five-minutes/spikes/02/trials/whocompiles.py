import collections, traceback, sys
from sqlalchemy.sql import compiler
C=collections.Counter(); T=collections.Counter()
import time
init=compiler.SQLCompiler.__init__
def f(self,dialect,statement,*a,**k):
    t=time.perf_counter()
    try: return init(self,dialect,statement,*a,**k)
    finally:
        fr=sys._getframe(1); names=[]
        while fr and len(names)<5:
            fn=fr.f_code.co_filename
            if 'src/vfs' in fn or '/tests/' in fn: names.append(fn.rsplit('/',1)[1]+':'+fr.f_code.co_name)
            fr=fr.f_back
        key=(type(statement).__name__, 'nokey' if k.get('cache_key') is None else 'key', ' < '.join(names[:3]))
        C[key]+=1; T[key]+=time.perf_counter()-t
compiler.SQLCompiler.__init__=f
def pytest_terminal_summary(terminalreporter):
    for k,v in T.most_common(25): terminalreporter.write_line(f"{v:.2f}s {C[k]} {k}")
