"""Shared pieces of the slot spike: a corpus, the lines an agent sends, a sampler of the slots, and percentiles."""
import asyncio, os, random, statistics, time, threading
from vfs import AsyncVirtualFileSystem, Authority, DatabaseStorage, Entry, Path, Principal, ToolContext, tool
SYSTEM = Authority.system(); PG = os.environ["VFS_SPIKE_URL"]
DIRS, PER = 40, 50
BODY = "\n".join(f"line {n} of a page about policy and leases" for n in range(40)) + "\nneedle\n"
def who(n): return Authority.of(Principal(f"agent{n}"))
LINES = {
    "echo": lambda d: "echo hi",
    "read": lambda d: f"cat /docs/d{d}/f7.md | head -n 5",
    "search": lambda d: f"grep -rl needle /docs/d{d} | wc -l",
    "loop": lambda d: f"for f in /docs/d{d}/f1*.md; do wc -l $f; done | sort -n | tail -3",
}
@tool
def napper(seconds: float) -> str:
    """Wait as a call to a slow service does, on a thread."""
    time.sleep(seconds); return "ok"
@tool
async def anapper(seconds: float) -> str:
    """Wait as a call to a slow service does, on the loop."""
    await asyncio.sleep(seconds); return "ok"
@tool(deadline=8.0)
def outer(ctx: ToolContext) -> str:
    """Work a little, then run one shell line."""
    time.sleep(0.2); r = ctx.cli("cat /docs/d1/f7.md | wc -l"); return f"{r.exit_code}"
async def make(kind, lines=None, places=None, deadline_ms=None, engine=None, seed=True):
    budgets = {k: v for k, v in (("lines", lines), ("deadline_ms", deadline_ms)) if v}
    storage = None if kind == "memory" else DatabaseStorage(url=PG, **({"engine_arguments": engine} if engine else {}))
    fs = AsyncVirtualFileSystem(**({"storage": storage} if storage else {}), log=False, shell_budgets=budgets or None, **({"tool_places": places} if places else {}))
    for t in (napper, anapper, outer): fs.add_tool(t)
    if seed and not (await fs.stat("/docs/d39/f49.md", authority=SYSTEM)).success:
        r = await fs.write(entries=[Entry(path=Path(f"/docs/d{d}/f{n}.md"), content=BODY) for d in range(DIRS) for n in range(PER)], parents=True, authority=SYSTEM)
        assert r.success, r.errors
    r = await fs.cli("echo warm", authority=who(0)); assert r.success, r.errors
    return fs
def rss():
    with open("/proc/self/status") as f: return int(next(l for l in f if l.startswith("VmRSS")).split()[1]) / 1024
def pct(xs, p): xs = sorted(xs); return xs[min(len(xs) - 1, int(len(xs) * p))] if xs else 0.0
class Sampler:
    """Every 10 ms: shell slots held and waited for, tool slots held and waited for, memory, and how late the loop woke."""
    def __init__(self, fs): self.fs, self.rows, self.lag = fs, [], []
    async def __aenter__(self): self.t = asyncio.create_task(self._run()); return self
    async def __aexit__(self, *a): self.t.cancel()
    async def _run(self):
        turns = self.fs._lines.turns; total = self.fs._lines.budgets.lines; n = 0
        while True:
            t = time.perf_counter(); await asyncio.sleep(0.01); self.lag.append((time.perf_counter() - t - 0.01) * 1000)
            n += 1
            waiting = sum(1 for w in (turns._waiters or ()) if not w.done())
            self.rows.append((total - turns._value, waiting, self.fs._tool_places.held_count, self.fs._tool_places.waiting_count, rss() if n % 10 == 0 else 0))
    def col(self, i): return [r[i] for r in self.rows]
    def mean(self, i): return statistics.fmean(self.col(i)) if self.rows else 0
    def top(self, i): return max(self.col(i), default=0)
