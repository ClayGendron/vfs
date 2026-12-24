"""The first and the later starts of the shell's module: what compiling 2 MB of WebAssembly costs this runtime. ``shell_compile.py``, in an environment with vfs."""
import time
from vfs.native import extension

for _ in range(3):
    at = time.perf_counter()
    extension().ShellMachine("true", env=[], cwd="/", name="sh", args=[], stdin=b"", programs=[], pid=1)
    print(f"{(time.perf_counter() - at) * 1000:.1f} ms")
