import time, cProfile, pstats
from vfs.base import AsyncVirtualFileSystem
from vfs import tool
fs = AsyncVirtualFileSystem()
def make(name):
    @tool(name=name)
    def _fn(x: str = "ok") -> str:
        """Sample host tool."""
        return x
    return _fn
t=time.perf_counter()
for i in range(10000):
    fs.add_tool(make(f"t{i:05d}"))
    if i % 2000 == 1999: print(i+1, f"{(time.perf_counter()-t)/2000*1000:.2f} ms each"); t=time.perf_counter()
p=cProfile.Profile(); p.enable()
for i in range(500): fs.add_tool(make(f"u{i:05d}"))
p.disable(); pstats.Stats(p).sort_stats("cumulative").print_stats(28)
