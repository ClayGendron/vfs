"""What crosses the seam between a notify watcher in a pyo3 class and a Python thread.

Run from this folder after 0_build.sh, which leaves watchprobe.abi3.so beside it:

    uv run --no-project python 1_seam.py          # every case but the limit
    uv run --no-project python 1_seam.py limit    # the watch limit, as user 0

The limit case lowers fs.inotify.max_user_watches to 40 for about a second and puts
the earlier value back in a finally block. On the probed machine a write made inside
`unshare -U -r` changed the value for the whole machine, so the case runs without it,
and nothing else on the machine can place a watch while it runs.

Each case prints counts and states. A wait is for a state, bounded by a deadline that
fails the case; no case reports a time as a result.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import watchprobe  # noqa: E402

LEFT_OUT_NAMES = [".vfs", ".git"]
TEMPORARY_PREFIX = ".vfs-tmp-"
KEEP = [".vfs/config.toml"]
IGNORED_BY_RULE = {"node_modules", "target"}  # stands in for what a .gitignore leaves out
DEADLINE = 20.0


def inotify_watches() -> int:
    """The inotify watches this process holds, counted from the kernel's own record."""
    total = 0
    for descriptor in os.listdir("/proc/self/fdinfo"):
        try:
            text = Path(f"/proc/self/fdinfo/{descriptor}").read_text()
        except OSError:
            continue
        total += sum(1 for line in text.splitlines() if line.startswith("inotify wd:"))
    return total


def os_threads() -> int:
    return len(os.listdir("/proc/self/task"))


def entered_directories(root: Path) -> list[str]:
    """The directories a pass would enter: left-out names and ruled-out names are never listed."""
    found = [""]
    stack = [""]
    while stack:
        below = stack.pop()
        with os.scandir(root / below) as listing:
            for entry in listing:
                if not entry.is_dir(follow_symlinks=False):
                    continue
                if entry.name in LEFT_OUT_NAMES or entry.name in IGNORED_BY_RULE or entry.name.startswith(TEMPORARY_PREFIX):
                    continue
                relative = f"{below}/{entry.name}" if below else entry.name
                found.append(relative)
                stack.append(relative)
    return found


class Reader:
    """One thread that sits in next() and records what it is handed."""

    def __init__(self, watch: watchprobe.FolderWatch, linger_ms: int = 20) -> None:
        self.watch = watch
        self.paths: set[str] = set()
        self.subtrees: set[str] = set()
        self.lost = 0
        self.kept = 0
        self.returns = 0
        self.errors: list[str] = []
        self.closed = threading.Event()
        self.changed = threading.Condition()
        self.thread = threading.Thread(target=self._run, args=(linger_ms,), name="vfs-watch", daemon=True)
        self.thread.start()

    def _run(self, linger_ms: int) -> None:
        while True:
            paths, subtrees, lost, kept, closed, errors = self.watch.next(linger_ms)
            with self.changed:
                self.returns += 1
                self.paths.update(os.fspath(p) for p in paths)
                self.subtrees.update(os.fspath(p) for p in subtrees)
                self.lost += lost
                self.kept += kept
                self.errors.extend(errors)
                self.changed.notify_all()
            if closed:
                self.closed.set()
                return

    def wait_for(self, state, what: str) -> None:  # noqa: ANN001
        with self.changed:
            if not self.changed.wait_for(state, timeout=DEADLINE):
                raise AssertionError(f"the state was not reached before the deadline: {what}")

    def reset(self) -> None:
        with self.changed:
            self.paths.clear()
            self.subtrees.clear()
            self.lost = self.kept = self.returns = 0


def make(root: Path, capacity: int = 100_000, stall_us: int = 0) -> watchprobe.FolderWatch:
    return watchprobe.FolderWatch(
        os.fspath(root), drop_names=LEFT_OUT_NAMES, drop_prefixes=[TEMPORARY_PREFIX], keep=KEEP, capacity=capacity, stall_us=stall_us
    )


def tree(root: Path) -> None:
    for name in ("policies", "policies/hr", "src", "src/deep/deeper", ".vfs", ".git/objects/ab", "target/debug"):
        (root / name).mkdir(parents=True, exist_ok=True)
    for index in range(500):
        (root / "node_modules" / f"pkg{index:03d}").mkdir(parents=True, exist_ok=True)
    (root / "policies" / "mfa.md").write_text("one\n")


def case_placement(root: Path) -> None:
    print("== 1. watches are placed a directory at a time, and a left-out directory takes none")
    tree(root)
    every = sum(1 for _ in os.walk(root))
    before = inotify_watches()
    watch = make(root)
    entered = entered_directories(root)
    placed, refusal = watch.add([*entered, ".vfs"])
    print(f"directories on the disk: {every}")
    print(f"directories a pass would enter: {len(entered)}; plus .vfs, for the config file")
    print(f"placed: {placed}; refusal: {refusal}; inotify watches held: {inotify_watches() - before}")
    watch.close()
    print(f"inotify watches held after close: {inotify_watches() - before}")


def case_events(root: Path) -> None:
    print("== 2. what one batch holds for each act")
    tree(root)
    watch = make(root)
    watch.add([*entered_directories(root), ".vfs"])
    reader = Reader(watch)

    def act(label: str, do, until, what: str) -> None:  # noqa: ANN001
        reader.reset()
        do()
        reader.wait_for(until, what)
        time.sleep(0.2)  # let anything else the act caused arrive, so that it is printed
        with reader.changed:
            print(
                f"{label}: paths={sorted(reader.paths)} subtrees={sorted(reader.subtrees)} "
                f"lost={reader.lost} config={reader.kept} returns={reader.returns}"
            )

    act("write a file in place", lambda: (root / "policies/mfa.md").write_text("two\n"), lambda: "policies/mfa.md" in reader.paths, "the file")
    act("create a file", lambda: (root / "src/new.py").write_text("x\n"), lambda: "src/new.py" in reader.paths, "the file")
    act("delete a file", lambda: (root / "src/new.py").unlink(), lambda: "src/new.py" in reader.paths, "the file")

    def staged() -> None:
        temporary = root / "policies" / f"{TEMPORARY_PREFIX}1234"
        temporary.write_text("three\n")
        os.replace(temporary, root / "policies/mfa.md")

    act("stage under the reserved prefix, then rename into place", staged, lambda: "policies/mfa.md" in reader.paths, "the target")
    act("mkdir", lambda: (root / "policies/new-dir").mkdir(), lambda: "policies/new-dir" in reader.subtrees, "the directory as a subtree")
    act("chmod a directory", lambda: (os.chmod(root / "policies/hr", 0o700), (root / "src/marker").write_text("m")), lambda: "src/marker" in reader.paths, "the marker written after it")
    act("touch a file", lambda: os.utime(root / "policies/mfa.md"), lambda: "policies/mfa.md" in reader.paths, "the file")

    def database_commits() -> None:
        for index in range(100):
            (root / ".vfs/storage.db-wal").write_bytes(b"x" * index)
        (root / ".git/objects/ab/cd").write_text("blob")
        (root / "src/marker2").write_text("m")

    seen, dropped, _, _ = watch.counts()
    act("100 writes under .vfs, one under .git, then a marker", database_commits, lambda: "src/marker2" in reader.paths, "the marker")
    seen2, dropped2, _, _ = watch.counts()
    print(f"  the callback saw {seen2 - seen} events and dropped {dropped2 - dropped} paths before any reached Python")
    act("write .vfs/config.toml", lambda: (root / ".vfs/config.toml").write_text("[files]\n"), lambda: reader.kept > 0, "the config flag")
    act("delete .vfs/config.toml", lambda: (root / ".vfs/config.toml").unlink(), lambda: reader.kept > 0, "the config flag")
    act("write a file under a directory that was never watched", lambda: ((root / "node_modules/pkg001/index.js").write_text("x"), (root / "src/marker3").write_text("m")), lambda: "src/marker3" in reader.paths, "the marker")
    watch.close()
    reader.closed.wait(DEADLINE)


def case_rename(root: Path) -> None:
    print("== 3. a renamed directory: what its watches do, and what replacing them takes")
    tree(root)
    before = inotify_watches()
    watch = make(root)
    watch.add(entered_directories(root))
    reader = Reader(watch)
    print(f"inotify watches held: {inotify_watches() - before}")
    os.rename(root / "src", root / "lib")
    reader.wait_for(lambda: "lib" in reader.subtrees and "src" in reader.paths, "both names of the rename")
    time.sleep(0.2)
    with reader.changed:
        print(f"mv src lib: paths={sorted(reader.paths)} subtrees={sorted(reader.subtrees)}")
    print(f"inotify watches held after the rename, nothing asked of the watch: {inotify_watches() - before}")
    reader.reset()
    (root / "lib/deep/deeper/late.py").write_text("x")
    (root / "policies/marker").write_text("m")
    reader.wait_for(lambda: "policies/marker" in reader.paths, "the marker written after it")
    time.sleep(0.2)
    with reader.changed:
        print(f"write lib/deep/deeper/late.py and then a marker, watches not replaced: paths={sorted(reader.paths)}")
    removed = watch.remove(["src"])
    placed, refusal = watch.add([d for d in entered_directories(root) if d == "lib" or d.startswith("lib/")])
    print(f"the probe's own table forgot {removed} under src; placed under lib: {placed}; refusal: {refusal}; inotify watches held: {inotify_watches() - before}")
    reader.reset()
    (root / "lib/deep/deeper/later.py").write_text("x")
    reader.wait_for(lambda: bool(reader.paths), "any path for the write")
    time.sleep(0.2)
    with reader.changed:
        print(f"write lib/deep/deeper/later.py, watches replaced: paths={sorted(reader.paths)}")
    reader.reset()
    shutil.rmtree(root / "lib")
    reader.wait_for(lambda: "lib" in reader.paths, "the deleted directory")
    time.sleep(0.2)
    with reader.changed:
        print(f"rm -rf lib: paths={sorted(reader.paths)} subtrees={sorted(reader.subtrees)}")
    print(f"inotify watches held after the delete, nothing asked of the watch: {inotify_watches() - before}")
    watch.close()
    reader.closed.wait(DEADLINE)


def case_burst(root: Path) -> None:
    print("== 4. a burst: how often Python wakes, and what the bounded set does past its capacity")
    for linger in (0, 20):
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir()
        (root / "in").mkdir()
        watch = make(root)
        watch.add(["", "in"])
        reader = Reader(watch, linger_ms=linger)
        for index in range(10_000):
            (root / "in" / f"f{index:05d}").write_text("x")
        reader.wait_for(lambda: len(reader.paths) == 10_000, "all 10,000 paths")
        seen, _, stats, _ = watch.counts()
        print(f"10,000 files, linger {linger} ms: events the callback saw={seen}, stats it made={stats}, returns of next()={reader.returns}, distinct paths={len(reader.paths)}, lost={reader.lost}")
        watch.close()
        reader.closed.wait(DEADLINE)
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir()
    (root / "in").mkdir()
    watch = make(root, capacity=1_000)
    watch.add(["", "in"])
    for index in range(3_000):
        (root / "in" / f"f{index:05d}").write_text("x")
    time.sleep(0.5)  # nobody reads: the set fills, and is emptied at its capacity
    paths, subtrees, lost, kept, closed, errors = watch.next(0)
    print(f"3,000 files with nobody reading and a capacity of 1,000: paths handed over={len(paths)}, lost={lost}")
    watch.close()


def case_kernel_overflow(root: Path) -> None:
    print("== 5. a flood: whether the callback keeps up, and how the kernel's overflow reaches Python")
    queue = int(Path("/proc/sys/fs/inotify/max_queued_events").read_text())
    create = "import os,sys\nfor i in range(60000):\n    os.close(os.open(f'{sys.argv[1]}/w{sys.argv[2]}-{i}', os.O_CREAT | os.O_WRONLY))\n"
    touch = "import os,sys\na, b = sys.argv[1] + '/a', sys.argv[1] + '/b'\nfor i in range(100000):\n    os.utime(a)\n    os.utime(b)\n"
    for label, script, writers, stall_us in (
        ("240,000 files created by 4 processes", create, 4, 0),
        ("200,000 touches of two files in turn by 1 process", touch, 1, 200),
    ):
        shutil.rmtree(root, ignore_errors=True)
        (root / "in").mkdir(parents=True)
        (root / "in" / "a").write_text("a")
        (root / "in" / "b").write_text("b")
        watch = make(root, capacity=10_000_000, stall_us=stall_us)
        watch.add(["", "in"])
        reader = Reader(watch)
        workers = [subprocess.Popen([sys.executable, "-c", script, os.fspath(root / "in"), str(n)]) for n in range(writers)]
        try:
            for worker in workers:
                worker.wait(DEADLINE * 3)
        finally:
            for worker in workers:
                worker.kill()
        (root / "in" / "last").write_text("x")
        reader.wait_for(lambda: "in/last" in reader.paths or reader.lost > 0, "the last file or a lost flag")
        reader.wait_for(lambda: not _still_arriving(watch), "the callback to go quiet")
        seen, _, _, _ = watch.counts()
        with reader.changed:
            print(
                f"queue limit {queue}; {label}; the callback stalled {stall_us} us an event: "
                f"events seen={seen}, distinct paths={len(reader.paths)}, batches with the lost flag={reader.lost}, errors={reader.errors[:2]}"
            )
        watch.close()
        reader.closed.wait(DEADLINE)


def _still_arriving(watch: watchprobe.FolderWatch) -> bool:
    first = watch.counts()[0]
    time.sleep(0.5)
    return watch.counts()[0] != first


def case_stop(root: Path) -> None:
    print("== 6. stopping: a caller blocked in next() is woken, and no thread or watch is left")
    tree(root)
    threads_before, os_before, watches_before = threading.active_count(), os_threads(), inotify_watches()
    watch = make(root)
    watch.add(entered_directories(root))
    reader = Reader(watch)
    time.sleep(0.2)
    print(f"while watching: Python threads +{threading.active_count() - threads_before}, OS threads +{os_threads() - os_before}, inotify watches +{inotify_watches() - watches_before}")
    print(f"the reader is blocked in next(): alive={reader.thread.is_alive()}, returns so far={reader.returns}")
    counted = sum(1 for _ in range(2_000_000))  # the main thread runs Python while the reader is blocked
    print(f"the main thread counted to {counted} while the reader was blocked")
    watch.close()
    woke = reader.closed.wait(DEADLINE)
    reader.thread.join(DEADLINE)
    print(f"after close: reader woke={woke}, reader alive={reader.thread.is_alive()}, returns={reader.returns}")
    for _ in range(200):  # notify's thread ends on its own; wait for the state, bounded
        if os_threads() == os_before:
            break
        time.sleep(0.01)
    print(f"after close: Python threads +{threading.active_count() - threads_before}, OS threads +{os_threads() - os_before}, inotify watches +{inotify_watches() - watches_before}")
    again = watch.next(0)
    print(f"next() after close returns at once with closed={again[4]}; add() after close: {watch.add(['policies'])}")


def case_root_gone(root: Path) -> None:
    print("== 7. the folder is renamed away, and deleted: what the watch says")
    tree(root)
    identity = (os.stat(root).st_dev, os.stat(root).st_ino)
    watch = make(root)
    watch.add(entered_directories(root))
    reader = Reader(watch)
    away = root.with_name(root.name + "-away")
    os.rename(root, away)
    time.sleep(0.3)
    with reader.changed:
        print(f"renamed away: paths={sorted(reader.paths)} subtrees={sorted(reader.subtrees)} lost={reader.lost} errors={reader.errors}")
    try:
        os.stat(root)
        print("stat of the folder's path: still there")
    except FileNotFoundError:
        print("stat of the folder's path: no such file")
    (away / "policies/mfa.md").write_text("moved\n")
    time.sleep(0.3)
    with reader.changed:
        print(f"a write under the new name is reported as: paths={sorted(reader.paths)}")
    os.rename(away, root)
    back = (os.stat(root).st_dev, os.stat(root).st_ino)
    print(f"renamed back: the same device and inode: {back == identity}")
    reader.reset()
    shutil.rmtree(root)
    time.sleep(0.3)
    root.mkdir()
    remade = (os.stat(root).st_dev, os.stat(root).st_ino)
    (root / "fresh.txt").write_text("x")
    time.sleep(0.3)
    with reader.changed:
        print(f"deleted and made again: same device and inode: {remade == identity}; lost={reader.lost}; 'fresh.txt' reported: {'fresh.txt' in reader.paths}; errors={reader.errors}")
    print(f"directories the probe still counts as watched: {watch.counts()[3]}; inotify watches the kernel holds: {inotify_watches()}")
    watch.close()
    reader.closed.wait(DEADLINE)


def case_limit(root: Path) -> None:
    print("== 8. the watch limit: what add() answers, and what is kept")
    limit_file = Path("/proc/sys/fs/inotify/max_user_watches")
    before = limit_file.read_text().strip()
    held = inotify_watches()
    print(f"limit before: {before}")
    for index in range(100):
        (root / f"d{index:03d}").mkdir(parents=True)
    watch = make(root)
    entered = entered_directories(root)
    limit_file.write_text("40")
    try:
        print(f"limit while the case runs: {limit_file.read_text().strip()}")
        placed, refusal = watch.add(entered)
        print(f"directories: {len(entered)}; placed: {placed}; refusal: {refusal}; inotify watches held: {inotify_watches() - held}")
        reader = Reader(watch)
        watched = entered[:placed][-1]
        unwatched = entered[-1]
        (root / watched / "seen.txt").write_text("x")
        (root / unwatched / "unseen.txt").write_text("x")
        reader.wait_for(lambda: any(p.endswith("seen.txt") for p in reader.paths), "the file in a watched directory")
        time.sleep(0.3)
        with reader.changed:
            print(f"a file in the last watched directory and one in a directory past the limit: paths={sorted(reader.paths)} lost={reader.lost} errors={reader.errors}")
        placed_again, refusal_again = watch.add([unwatched])
        print(f"one more add past the limit: placed {placed_again}, refusal {refusal_again}")
    finally:
        limit_file.write_text(before)
    print(f"limit restored: {limit_file.read_text().strip()}")
    placed_after, refusal_after = watch.add(entered[placed:])
    print(f"the rest added once the limit is back: placed {placed_after} of {len(entered) - placed}, refusal {refusal_after}")
    watch.close()
    reader.closed.wait(DEADLINE)


def case_scale(root: Path) -> None:
    print("== 9. placing watches on 11,111 directories, 1,000 an add: a measurement, not a result a test may assert")
    for a in range(10):
        for b in range(10):
            for c in range(10):
                for d in range(10):
                    (root / f"a{a}/b{b}/c{c}/d{d}").mkdir(parents=True)
    rss = lambda: int(next(line for line in Path("/proc/self/status").read_text().splitlines() if line.startswith("VmRSS")).split()[1])  # noqa: E731
    before_rss, before = rss(), inotify_watches()
    watch = make(root)
    started = time.perf_counter()
    entered = entered_directories(root)
    walked = time.perf_counter()
    placed = 0
    calls = 0
    for index in range(0, len(entered), 1_000):
        count, refusal = watch.add(entered[index : index + 1_000])
        placed += count
        calls += 1
        if refusal:
            print(f"refusal: {refusal}")
            break
    done = time.perf_counter()
    print(f"directories listed: {len(entered)} in {1000 * (walked - started):.0f} ms; placed: {placed} in {calls} calls and {1000 * (done - walked):.0f} ms")
    print(f"inotify watches held: {inotify_watches() - before}; resident memory grew {rss() - before_rss} kB")
    started = time.perf_counter()
    watch.close()
    print(f"close: {1000 * (time.perf_counter() - started):.0f} ms; inotify watches held: {inotify_watches() - before}")


def main() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    print(f"python {sys.version.split()[0]}; watchprobe with notify: {watchprobe.WATCH}; kernel {os.uname().release}")
    cases = {"limit": [case_limit], "overflow": [case_kernel_overflow], "scale": [case_scale]}.get(
        which, [case_placement, case_events, case_rename, case_burst, case_kernel_overflow, case_stop, case_root_gone, case_scale]
    )
    for case in cases:
        scratch = Path(tempfile.mkdtemp(prefix="watch-seam-", dir=os.environ.get("PROBE_SCRATCH")))
        root = scratch / "folder"
        root.mkdir()
        try:
            case(root)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        print()


if __name__ == "__main__":
    main()
