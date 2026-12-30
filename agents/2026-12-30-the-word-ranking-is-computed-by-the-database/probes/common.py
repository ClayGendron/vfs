"""What every probe shares: the two servers, the size of a relation, and one backend's peak memory."""
from __future__ import annotations
import json, re, subprocess, sys, threading, time
from pathlib import Path
import psycopg

PORTS: dict[int | str, int] = {15: 15415, 16: 15416, 17: 15417, 18: 15418, 19: 15419, "paradedb": 15501, "vectorchord": 15502, "textsearch": 15503, "newest": 15505, 20: 15420}
SCRATCH = Path("/tmp/claude-0/s/584050242253/scratchpad")

def connect(version: int, schema: str | None = None, **settings: object) -> psycopg.Connection:
    conn = psycopg.connect(f"postgresql://vfs:vfs@localhost:{PORTS[version]}/vfs", autocommit=True)
    if schema:
        conn.execute(f'set search_path = "{schema}", public')
    for name, value in settings.items():
        conn.execute(f"select set_config('{name}', '{value}', false)")
    return conn

HOST_PIDS: dict[tuple[int, int], str] = {}

def memory(version: int, conn: psycopg.Connection) -> dict[str, int]:
    """The backend's own resident memory in KB, now and at its peak: anonymous pages, so shared buffers are out."""
    key = (version, conn.info.backend_pid)
    if key not in HOST_PIDS:
        inside = subprocess.run(["docker", "inspect", "-f", "{{.State.Pid}}", f"bm25pg{version}"], capture_output=True, text=True, check=True).stdout.strip()
        for p in Path("/proc").glob("[0-9]*"):
            try:
                status = (p / "status").read_text()  # a backend is a child of the container's first process
                if re.search(rf"^PPid:\s{inside}$", status, re.M) and re.search(rf"^NSpid:.*\s{key[1]}$", status, re.M): HOST_PIDS[key] = p.name
            except (FileNotFoundError, ProcessLookupError): continue
    text = Path(f"/proc/{HOST_PIDS[key]}/status").read_text()
    return {k: int(re.search(rf"{k}:\s+(\d+)", text)[1]) for k in ("RssAnon", "VmHWM", "RssShmem")}

class Peak(threading.Thread):
    """The greatest anonymous memory one backend held while a block ran, read every millisecond."""
    def __init__(self, version: int, conn: psycopg.Connection) -> None:
        super().__init__(daemon=True); self.version, self.conn, self.go = version, conn, True; self.most = memory(version, conn)["RssAnon"]
    def run(self) -> None:
        while self.go: self.most = max(self.most, memory(self.version, self.conn)["RssAnon"]); time.sleep(0.001)
    def __enter__(self) -> "Peak": self.start(); return self
    def __exit__(self, *_: object) -> None: self.go = False; self.join()
    @property
    def mb(self) -> float: return round(self.most / 1024, 1)

ASK = "select * from rank_words(%s, %s, %s, %s, %s, true)"
def asked(terms: list[str], k: int, lo: list[str] | None = None, hi: list[str] | None = None) -> tuple:
    """The arguments of one search, with no path ranges for a caller who reads everything."""
    return terms, k, lo or [], hi or [], lo is None

def plan(conn: psycopg.Connection, query: str, params: object = None) -> dict:
    return conn.execute("explain (analyze, buffers, format json) " + query, params).fetchone()[0][0]

def walk(node: dict):
    yield node
    for child in node.get("Plans", ()):
        yield from walk(child)

def counts(p: dict) -> dict[str, object]:
    top = p["Plan"]
    nodes = list(walk(top))
    return {
        "pages": top["Shared Hit Blocks"] + top["Shared Read Blocks"],
        "temp_mb": round((top["Temp Written Blocks"]) * 8 / 1024, 1),
        "rows_visited": max(int(n["Actual Rows"] * n["Actual Loops"]) for n in nodes),
        "hash_mb": round(sum(n.get("Peak Memory Usage", 0) for n in nodes) / 1024, 1),
        "batches": max([n.get("HashAgg Batches", 0) for n in nodes] + [0]),
        "ms": round(p["Execution Time"]),
        "nodes": [n["Node Type"] for n in nodes],
    }
