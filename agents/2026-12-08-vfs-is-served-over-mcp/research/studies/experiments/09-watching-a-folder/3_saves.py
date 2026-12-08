"""Probe 3: what one save looks like to a watcher, for the ways tools write a file.

    uv run --no-project --with watchfiles --with watchdog python 3_saves.py

Each scenario starts from a folder holding /notes/a.txt and two sibling files, runs one action, and
prints what three observers saw: the raw inotify queue, `watchfiles` with its defaults and no
filter, and `watchdog` with its defaults. vim, nano, sed, cp, mv, rm and touch are the real programs.
"""

from __future__ import annotations

import os
import pty
import select
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import watchdog.version
import watchfiles

from harness import machine, scenario, scratch_folder

TOOL_DEADLINE = 15


def run(*argv: str, cwd: str) -> None:
    subprocess.run(argv, cwd=cwd, check=True, timeout=TOOL_DEADLINE, capture_output=True)


# ---------------------------------------------------------------------------
# The ways a file is written
# ---------------------------------------------------------------------------


def write_in_place(root: str) -> None:
    with open(f"{root}/notes/a.txt", "r+b") as handle:
        handle.write(b"CHANGED")


def truncate_and_write(root: str) -> None:
    Path(root, "notes", "a.txt").write_text("a new body\n")


def append(root: str) -> None:
    with open(f"{root}/notes/a.txt", "ab") as handle:
        handle.write(b"one more line\n")


def temporary_file_then_rename(root: str) -> None:
    temporary = f"{root}/notes/.a.txt.tmp-1234"
    with open(temporary, "wb") as handle:
        handle.write(b"a new body\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, f"{root}/notes/a.txt")


def delete_then_recreate(root: str) -> None:
    os.unlink(f"{root}/notes/a.txt")
    Path(root, "notes", "a.txt").write_text("a new body\n")


def backup_beside_then_write(root: str) -> None:
    os.rename(f"{root}/notes/a.txt", f"{root}/notes/a.txt~")
    Path(root, "notes", "a.txt").write_text("a new body\n")


# vim's `backupskip` names /tmp/*, where the scratch folder lives, so it is emptied: a file outside /tmp gets this.
VIM = ("vim", "-u", "NONE", "-N", "-es", "--cmd", "set backupskip=")
VIM_SAVE = ("-c", "$put ='added by vim'", "-c", "wq", "a.txt")


def vim_default(root: str) -> None:
    run(*VIM, *VIM_SAVE, cwd=f"{root}/notes")


def vim_backupcopy_no(root: str) -> None:
    run(*VIM, "--cmd", "set backupcopy=no", *VIM_SAVE, cwd=f"{root}/notes")


def nano_save(root: str) -> None:
    """Type into nano on a pseudo-terminal, write out with Ctrl-O Enter, leave with Ctrl-X."""
    pid, master = pty.fork()
    if pid == 0:
        os.chdir(f"{root}/notes")
        os.execvpe("nano", ["nano", "--ignorercfiles", "a.txt"], {**os.environ, "TERM": "xterm"})
    deadline = time.monotonic() + TOOL_DEADLINE
    for keys in (b"added by nano", b"\x0f", b"\r", b"\x18"):
        time.sleep(0.5)
        while select.select([master], [], [], 0.1)[0]:
            try:
                if not os.read(master, 65536):
                    break
            except OSError:
                break
        os.write(master, keys)
    while time.monotonic() < deadline:
        finished, _ = os.waitpid(pid, os.WNOHANG)
        if finished:
            break
        if select.select([master], [], [], 0.1)[0]:
            try:
                os.read(master, 65536)
            except OSError:
                pass
    else:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
        print("  nano did not leave before the deadline and was killed")
    os.close(master)


def sed_in_place(root: str) -> None:
    run("sed", "-i", "s/first/FIRST/", "a.txt", cwd=f"{root}/notes")


def touch(root: str) -> None:
    run("touch", "a.txt", cwd=f"{root}/notes")


def chmod(root: str) -> None:
    os.chmod(f"{root}/notes/a.txt", 0o600)


def copy_beside(root: str) -> None:
    run("cp", "a.txt", "copy.txt", cwd=f"{root}/notes")


def delete(root: str) -> None:
    run("rm", "a.txt", cwd=f"{root}/notes")


def rename_directory(root: str) -> None:
    run("mv", "notes", "renamed", cwd=root)


def delete_directory(root: str) -> None:
    run("rm", "-rf", "notes", cwd=root)


def new_nested_directories_and_a_file(root: str) -> None:
    run("sh", "-c", "mkdir -p x/y/z && echo body > x/y/z/deep.txt", cwd=root)


SCENARIOS: list[tuple[str, Callable[[str], None]]] = [
    ("A write in place (open, write, close)", write_in_place),
    ("A truncate and write (Python write_text; a shell redirect does the same)", truncate_and_write),
    ("An append", append),
    ("A write to a temporary file, then a rename over the target", temporary_file_then_rename),
    ("A delete, then a recreate", delete_then_recreate),
    ("The old file renamed to a.txt~ beside it, then a new a.txt written", backup_beside_then_write),
    ("vim, its defaults (writebackup, backupcopy=auto), :wq", vim_default),
    ("vim with backupcopy=no, :wq", vim_backupcopy_no),
    ("nano, Ctrl-O Enter Ctrl-X", nano_save),
    ("sed -i", sed_in_place),
    ("touch (no content change)", touch),
    ("chmod (no content change)", chmod),
    ("cp a.txt copy.txt", copy_beside),
    ("rm a.txt", delete),
    ("mv notes renamed (a directory of 3 files)", rename_directory),
    ("rm -rf notes (a directory of 3 files)", delete_directory),
    ("mkdir -p x/y/z and a file written into z at once", new_nested_directories_and_a_file),
]


def main() -> None:
    print(f"machine: {machine()}; Python {sys.version.split()[0]}; scratch on ext4")
    print(f"watchfiles {watchfiles.__version__}; watchdog {watchdog.version.VERSION_STRING}")
    vim = subprocess.run(["vim", "--version"], capture_output=True, text=True, timeout=TOOL_DEADLINE).stdout.splitlines()[0]
    nano = subprocess.run(["nano", "--version"], capture_output=True, text=True, timeout=TOOL_DEADLINE).stdout.splitlines()[0]
    sed = subprocess.run(["sed", "--version"], capture_output=True, text=True, timeout=TOOL_DEADLINE).stdout.splitlines()[0]
    print(f"{vim.strip()}; {nano.strip()}; {sed.strip()}")
    only = sys.argv[1:]
    for number, (title, act) in enumerate(SCENARIOS, 1):
        if only and str(number) not in only:
            continue
        with scratch_folder("save") as root:
            Path(root, "notes").mkdir()
            Path(root, "notes", "a.txt").write_text("first line\nsecond line\n")
            Path(root, "notes", "b.txt").write_text("b\n")
            Path(root, "notes", "c.txt").write_text("c\n")
            scenario(f"{number}. {title}", root, act)


if __name__ == "__main__":
    main()
