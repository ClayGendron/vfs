"""What one process pays to start the Python program, and when a guest's write reaches a writable mount.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 600 uv run --no-sync python <this file>

The clock readings are research only; no test of vfs asserts on time.
"""

import time

import wasiverse
from wasiverse import Mount, Stat

# A provider mounted at /w is handed paths relative to its mount point: the guest's /w/d.csv is /d.csv here.
FILES: dict[str, bytes] = {
    "/d.csv": b"a,b\n1,2\n3,4\n",
}


class Rec:
    """A writable path provider over a dict that records every call in order."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str]] = []
        self.files = dict(FILES)

    def _is_dir(self, p: str) -> bool:
        pre = p.rstrip("/") + "/"
        return p == "/" or any(k.startswith(pre) for k in self.files)

    def stat(self, path: str) -> Stat:
        self.seen.append(("stat", path))
        if path in self.files:
            return Stat("file", len(self.files[path]))
        if self._is_dir(path):
            return Stat("dir")
        raise FileNotFoundError(path)

    def list(self, path: str) -> list[str]:
        self.seen.append(("list", path))
        pre = "/" if path == "/" else path + "/"
        return sorted({k[len(pre) :].split("/")[0] for k in self.files if k.startswith(pre)})

    def read(self, path: str) -> bytes:
        self.seen.append(("read", path))
        return self.files[path]

    def write(self, path: str, data: bytes) -> None:
        self.seen.append(("write", f"{path} {len(data)} bytes"))
        self.files[path] = bytes(data)

    def mkdir(self, path: str) -> None:
        self.seen.append(("mkdir", path))

    def remove(self, path: str) -> None:
        self.seen.append(("remove", path))
        self.files.pop(path, None)

    def rmdir(self, path: str) -> None:
        self.seen.append(("rmdir", path))

    def rename(self, src: str, dst: str) -> None:
        self.seen.append(("rename", f"{src} -> {dst}"))
        self.files[dst] = self.files.pop(src)


def run(label: str, code: str, **kw: object) -> Rec:
    rec = Rec()
    t0 = time.perf_counter()
    done = wasiverse.run(["-c", code], program="python3", mounts=[Mount(rec, "/w", writable=True)], **kw)
    took = time.perf_counter() - t0
    print(f"--- {label}")
    print("exit", done.exit_code, "trapped", done.trapped, f"wall {took:.2f}s (research only)")
    print("stdout", done.stdout[:200])
    print("stderr", done.stderr[-200:])
    print("provider saw", rec.seen)
    print("files.calls", dict(done.files.calls), "refused", done.files.refused)
    print("stats", wasiverse.stats())
    return rec


print("== A. the first and second run in one process")
run("first run: print", "print(1)")
run("second run: print", "print(2)")

print("== B. pandas over a mounted file")
run("pandas read_csv", "import pandas as pd; print(int(pd.read_csv('/w/d.csv')['b'].sum()))")

print("== C. when a write reaches the provider")
run("a missing file", "open('/w/nope.txt').read()")
run(
    "write, read back, exit 0",
    "open('/w/o.txt','w').write('x'); print('guest read back', open('/w/o.txt').read()); print('done')",
)
run("write then exit 3", "import sys; open('/w/o.txt','w').write('x'); sys.exit(3)")
run("write then trap on fuel", "open('/w/o.txt','w').write('x')\nwhile True: pass", fuel=2_000_000_000)
run("overwrite a file read first, exit 0", "s=open('/w/d.csv').read(); open('/w/d.csv','w').write(s+'5,6\\n')")
