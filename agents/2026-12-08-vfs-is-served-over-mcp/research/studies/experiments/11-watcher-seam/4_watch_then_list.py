"""Placing watches while another program makes new directories: list-then-watch against watch-then-list.

Raw inotify through ctypes, Linux only. Case 1 is the spec review's probe 1, rerun. Case 2 places the
watches over an existing tree of 200 directories while a second thread makes 10 chains of 10 nested new
directories, a file `a` in each. A directory created event is handled as the watcher's subtree rule does:
its watches are placed below it in the same order. Once nothing more arrives, a file `b` is written in each
of the 100 new directories, and the events for `b` are counted. Twenty runs for each order.
"""
import ctypes, os, select, struct, tempfile, threading, time

libc = ctypes.CDLL("libc.so.6", use_errno=True)
IN_MODIFY, IN_CLOSE_WRITE, IN_MOVED_TO, IN_CREATE, IN_DELETE, IN_ISDIR = 0x2, 0x8, 0x80, 0x100, 0x200, 0x40000000
MASK = IN_CREATE | IN_MODIFY | IN_CLOSE_WRITE | IN_MOVED_TO | IN_DELETE
SCRATCH = os.environ.get("SCRATCH")


class Watches:
    def __init__(self, root):
        self.root, self.fd, self.wds, self.adds = root, libc.inotify_init1(os.O_NONBLOCK), {}, 0

    def add(self, path):
        self.adds += 1
        wd = libc.inotify_add_watch(self.fd, path.encode(), MASK)
        if wd >= 0:
            self.wds[wd] = path

    def read(self, wait):
        out = []
        while select.select([self.fd], [], [], wait)[0]:
            buf = os.read(self.fd, 1 << 20); i = 0
            while i < len(buf):
                wd, mask, _cookie, ln = struct.unpack_from("iIII", buf, i)
                name = buf[i + 16:i + 16 + ln].rstrip(b"\0").decode()
                if wd in self.wds:
                    out.append((os.path.join(self.wds[wd], name), mask))
                i += 16 + ln
            wait = 0.05
        return out


def walk(top):
    """Yield each directory before its children are listed, as spec 4's walk hands them out."""
    stack = [top]
    while stack:
        d = stack.pop()
        yield d                                    # the caller watches d here, before the listing
        try:
            with os.scandir(d) as it:
                stack.extend(sorted((e.path for e in it if e.is_dir(follow_symlinks=False)), reverse=True))
        except FileNotFoundError:
            pass


def place_list_then_watch(w, top, batch=1_000):
    found = list(walk(top))                        # the walk lists every directory first, as decision 22 was written
    for i in range(0, len(found), batch):
        for d in found[i:i + batch]:
            w.add(d)


def place_watch_then_list(w, top):
    for d in walk(top):
        w.add(d)                                   # one add for each directory, before the walk lists it


def case_1():
    for name, order in (("list, then watch", "list"), ("watch, then list", "watch")):
        root = tempfile.mkdtemp(dir=SCRATCH); d = os.path.join(root, "D"); os.mkdir(d)
        w = Watches(root)
        if order == "list":
            listed = os.listdir(d); os.mkdir(os.path.join(d, "E")); w.add(d)
        else:
            w.add(d); os.mkdir(os.path.join(d, "E")); listed = os.listdir(d)
        for n in listed:
            w.add(os.path.join(d, n))
        with open(os.path.join(d, "E", "later.txt"), "w") as f:
            f.write("x")
        seen = [os.path.relpath(p, root) for p, _ in w.read(0.3)]
        print(f"case 1, {name}: listing of D {listed}; watched {sorted(os.path.relpath(p, root) for p in w.wds.values())}; events {seen}")
        os.close(w.fd)


def one_run(order):
    root = tempfile.mkdtemp(dir=SCRATCH)
    for i in range(20):
        for j in range(10):
            os.makedirs(os.path.join(root, f"old{i:02}", f"sub{j}"))
    new = [os.path.join(root, f"new{c}", *[f"n{k}" for k in range(1, depth + 1)]) for c in range(10) for depth in range(10)]
    w = Watches(root)
    place = place_list_then_watch if order == "list" else place_watch_then_list
    go = threading.Event()

    def make():
        go.wait()
        for path in new:                           # each chain from its top down, a file in each
            os.makedirs(path, exist_ok=True)
            with open(os.path.join(path, "a"), "w") as f:
                f.write("a")
            time.sleep(0.0002)

    t = threading.Thread(target=make); t.start(); go.set()
    place(w, root)
    t.join()
    while True:                                    # the subtree rule: a created directory has its watches placed
        evs = w.read(0.2)
        made = [p for p, m in evs if m & IN_CREATE and m & IN_ISDIR]
        if not evs:
            break
        for p in made:
            place(w, p)
    watched = set(w.wds.values())
    unwatched = [p for p in new if p not in watched]
    for path in new:
        with open(os.path.join(path, "b"), "w") as f:
            f.write("b")
    arrived = {os.path.dirname(p) for p, _ in w.read(0.3) if os.path.basename(p) == "b"}
    os.close(w.fd)
    return len(arrived), len(unwatched), w.adds


def case_2():
    for name, order in (("list, then watch in batches of 1,000", "list"), ("watch, then list, one add a directory", "watch")):
        runs = [one_run(order) for _ in range(20)]
        lost = [100 - a for a, _, _ in runs]
        print(f"case 2, {name}: 20 runs; files b arrived per run {[a for a, _, _ in runs]}; "
              f"runs with a loss {sum(1 for x in lost if x)}; b lost in all {sum(lost)} of 2000; "
              f"new directories left unwatched in all {sum(u for _, u, _ in runs)}; add calls per run {runs[0][2]}..{max(r[2] for r in runs)}")


def case_3():
    """The cost of one add for each directory: 11,111 directories, the crossing being ctypes here, not pyo3."""
    root = tempfile.mkdtemp(dir=SCRATCH)
    for i in range(11):
        for j in range(10):
            for k in range(100):
                os.makedirs(os.path.join(root, f"{i}", f"{j}", f"{k}"))
    for name, place in (("list, then watch", place_list_then_watch), ("watch, then list", place_watch_then_list)):
        w = Watches(root); t0 = time.perf_counter(); place(w, root); dt = time.perf_counter() - t0
        print(f"case 3, {name}: {len(w.wds)} watches, {w.adds} adds, {dt * 1000:.0f} ms walk and watch together")
        os.close(w.fd)


case_1(); case_2(); case_3()
