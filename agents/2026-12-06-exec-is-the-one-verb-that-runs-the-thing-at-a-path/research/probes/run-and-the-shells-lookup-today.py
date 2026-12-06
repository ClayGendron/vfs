"""Probe: what the `run` verb and the shell's command lookup answer today, through the public API only."""

from __future__ import annotations

from vfs import Authority, Principal, VirtualFileSystem


def show(label: str, result: object) -> None:
    success = getattr(result, "success", None)
    errors = [(e.kind.value, e.message[:110]) for e in getattr(result, "errors", [])]
    extra = {}
    for name in ("exit_code", "stdout", "stderr"):
        if hasattr(result, name):
            value = getattr(result, name)
            extra[name] = value[:160] if isinstance(value, (str, bytes)) else value
    print(f"{label}\n    success={success} errors={errors} {extra}")


fs = VirtualFileSystem()
system = Authority.system()
fs.write(path="/work/s.sh", content="#!/bin/bash\necho hi\n", parents=True)
fs.write(path="/secret/tool.md", content="a manual", parents=True)
fs.set_posture("/", "none", authority=system)
fs.grant("/work", "user:ada", "read_write", authority=system) if False else None

ada = Authority.of(Principal("ada"))

print("== run, on the default storage")
show("system run /work/s.sh", fs.run("/work/s.sh", authority=system))
show("ada (no grant) run /secret/tool.md", fs.run("/secret/tool.md", authority=ada))
show("ada (no grant) read /secret/tool.md", fs.read("/secret/tool.md", authority=ada))
show("ada run /nowhere", fs.run("/nowhere", authority=ada))
show("system run /.vfs/bin/grep", fs.run("/.vfs/bin/grep", authority=system))
print("capabilities hold run:", "run" in fs.capabilities())

print("== the shell's lookup, as the system's default line caller is refused; use an open fs")
open_fs = VirtualFileSystem()
open_fs.write(path="/work/s.sh", content="#!/bin/bash\necho hi\n", parents=True)
for line in (
    "type grep",
    "command -v grep",
    "echo $PATH",
    "ls /.vfs",
    "ls /.vfs/bin",
    "/work/s.sh",
    "./work/s.sh",
    "chmod +x /work/s.sh",
    "bash /work/s.sh",
    "source /work/s.sh",
    "nosuchtool --x 1",
    "run /work/s.sh",
):
    show(f"cli: {line}", open_fs.cli(line, authority=ada))
