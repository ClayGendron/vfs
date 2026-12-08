"""Probe B: what replacing a file whole (temporary file, flush, rename over the target) does on Linux.

Run: uv run --no-project python b_replace.py <scratch directory on the file system under test>
Each case prints what was observed. Nothing here is asserted from memory.
"""

from __future__ import annotations

import errno
import mmap
import os
import stat
import sys
import tempfile

ROOT = sys.argv[1]
os.makedirs(ROOT, exist_ok=True)
os.umask(0o022)


def replace(path: str, body: bytes, *, keep_mode: bool = False, fsync: bool = True) -> None:
    """The routine under test: a temporary file beside the target, written, flushed, renamed over it."""
    directory = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".vfs-tmp-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
            handle.flush()
            if keep_mode:
                try:
                    os.fchmod(handle.fileno(), stat.S_IMODE(os.stat(path).st_mode))
                except FileNotFoundError:
                    pass
            if fsync:
                os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def fresh(name: str, body: bytes = b"old\n", mode: int = 0o644) -> str:
    path = os.path.join(ROOT, name)
    with open(path, "wb") as handle:
        handle.write(body)
    os.chmod(path, mode)
    return path


def facts(path: str) -> str:
    st = os.lstat(path)
    return f"ino={st.st_ino} mode={stat.filemode(st.st_mode)} uid={st.st_uid} gid={st.st_gid} nlink={st.st_nlink} size={st.st_size}"


print("# 1 mode: the target was 0755; mkstemp makes 0600")
p = fresh("mode.sh", mode=0o755)
print("  before:", facts(p))
replace(p, b"new\n")
print("  after plain replace:", facts(p))
p = fresh("mode2.sh", mode=0o755)
replace(p, b"new\n", keep_mode=True)
print("  after replace that copies the mode first:", facts(p))
p = os.path.join(ROOT, "created.txt")
replace(p, b"new\n")
print("  a file that did not exist, made by the routine:", facts(p), "(open() under umask 022 would give -rw-r--r--)")

print("# 2 owner and group: the target belonged to uid 1234 gid 4321; the writer is uid", os.getuid())
p = fresh("owner.txt")
os.chown(p, 1234, 4321)
print("  before:", facts(p))
replace(p, b"new\n", keep_mode=True)
print("  after:", facts(p))

print("# 3 extended attributes")
p = fresh("xattr.txt")
try:
    os.setxattr(p, "user.note", b"kept?")
    print("  before:", os.listxattr(p))
    replace(p, b"new\n", keep_mode=True)
    print("  after:", os.listxattr(p))
except OSError as exc:
    print("  xattr not supported here:", exc)

print("# 4 hard links: a second name for the target")
p = fresh("link-a.txt")
q = os.path.join(ROOT, "link-b.txt")
os.link(p, q)
print("  before:", facts(p), "|", facts(q))
replace(p, b"new\n", keep_mode=True)
print("  after:", facts(p), open(p, "rb").read(), "|", facts(q), open(q, "rb").read())

print("# 5 a symlink at the target")
real = fresh("real.txt")
link = os.path.join(ROOT, "sym.txt")
os.symlink("real.txt", link)
replace(link, b"new\n")
print("  target path is now:", facts(link), "islink=", os.path.islink(link))
print("  the file it pointed at:", open(real, "rb").read())
real = fresh("real2.txt")
link = os.path.join(ROOT, "sym2.txt")
os.symlink("real2.txt", link)
with open(link, "wb") as handle:
    handle.write(b"written in place\n")
print("  an in-place open(path,'wb') instead: islink=", os.path.islink(link), "pointed-at file:", open(real, "rb").read())
dangling = os.path.join(ROOT, "dangling.txt")
os.symlink("nowhere.txt", dangling)
replace(dangling, b"new\n")
print("  a dangling symlink replaced: islink=", os.path.islink(dangling), "nowhere.txt exists=", os.path.exists(os.path.join(ROOT, "nowhere.txt")))

print("# 6 a reader that has the file open")
p = fresh("open.txt", b"old content\n")
reader = open(p, "rb")
mapped_fd = os.open(p, os.O_RDONLY)
mapped = mmap.mmap(mapped_fd, 0, prot=mmap.PROT_READ)
before = os.fstat(reader.fileno())
replace(p, b"new content\n", keep_mode=True)
after_fd = os.fstat(reader.fileno())
print("  open descriptor reads:", reader.read(), "mmap holds:", bytes(mapped[:]), "its inode nlink is now", after_fd.st_nlink)
print("  inode by name before/after:", before.st_ino, os.stat(p).st_ino, "| by the open descriptor:", after_fd.st_ino)
reader.close()
mapped.close()
os.close(mapped_fd)
p = fresh("open2.txt", b"old content, longer\n")
reader = open(p, "rb")
with open(p, "wb") as handle:
    handle.write(b"short\n")
print("  in-place truncate+write instead: the open descriptor reads:", reader.read(), "same inode:", os.fstat(reader.fileno()).st_ino == os.stat(p).st_ino)
reader.close()

print("# 7 an editor that saves in place after the replace (it opened the old inode by name again)")
p = fresh("editor.txt", b"old\n")
replace(p, b"from vfs\n", keep_mode=True)
with open(p, "r+b") as handle:
    handle.seek(0, os.SEEK_END)
    handle.write(b"appended by a tool\n")
print("  result:", open(p, "rb").read())

print("# 8 the errors the routine raises")


def attempt(label: str, call) -> None:
    try:
        call()
        print(f"  {label}: no error")
    except OSError as exc:
        print(f"  {label}: {type(exc).__name__} errno={errno.errorcode.get(exc.errno, exc.errno)} ({exc.strerror})")
    except ValueError as exc:
        print(f"  {label}: ValueError, not an OSError ({exc})")


d = os.path.join(ROOT, "isdir")
os.makedirs(os.path.join(d, "child"), exist_ok=True)
attempt("target is a non-empty directory", lambda: replace(d, b"x"))
e = os.path.join(ROOT, "emptydir")
os.makedirs(e, exist_ok=True)
attempt("target is an empty directory", lambda: replace(e, b"x"))
f = fresh("afile")
attempt("a file where a directory is wanted", lambda: replace(os.path.join(f, "under.txt"), b"x"))
attempt("parent directory missing", lambda: replace(os.path.join(ROOT, "missing", "x.txt"), b"x"))
attempt("name of 255 bytes (the vfs limit)", lambda: replace(os.path.join(ROOT, "n" * 255), b"x"))
attempt("name of 256 bytes", lambda: replace(os.path.join(ROOT, "n" * 256), b"x"))


def suffixed_tmp(path: str) -> None:
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(fd)
    os.replace(path + ".tmp", path)


attempt("a temporary name made as <name>.tmp for a 255-byte name", lambda: suffixed_tmp(os.path.join(ROOT, "m" * 255)))
deep = ROOT
while len(deep.encode()) < 4100:
    deep = os.path.join(deep, "d" * 200)
attempt(f"a path of {len(deep.encode()) + 6} bytes", lambda: (os.makedirs(deep, exist_ok=True), replace(os.path.join(deep, "x.txt"), b"x")))
attempt("a name holding a NUL", lambda: replace(os.path.join(ROOT, "nul\x00.txt"), b"x"))
attempt("os.replace across file systems", lambda: (open(os.path.join(ROOT, "x-src"), "wb").close(), os.replace(os.path.join(ROOT, "x-src"), "/dev/shm/vfs-study-10-x-dst")))

print("# 9 as a caller without rights (child process, uid 65534)")
locked = os.path.join(ROOT, "locked")
os.makedirs(locked, exist_ok=True)
target = os.path.join(locked, "t.txt")
with open(target, "wb") as handle:
    handle.write(b"old\n")
os.chmod(target, 0o666)
os.chmod(locked, 0o755)
os.chmod(ROOT, 0o755)
dfd = os.open(locked, os.O_RDONLY | os.O_DIRECTORY)
own = os.path.join(ROOT, "own")
os.makedirs(own, exist_ok=True)
with open(os.path.join(own, "ro.txt"), "wb") as handle:
    handle.write(b"read-only\n")
os.chmod(os.path.join(own, "ro.txt"), 0o444)
os.chown(os.path.join(own, "ro.txt"), 65534, 65534)
os.chown(own, 65534, 65534)
ofd = os.open(own, os.O_RDONLY | os.O_DIRECTORY)
pid = os.fork()
if pid == 0:
    # The directory is reached through a descriptor opened before the rights are dropped, so only
    # the directory's own mode (0755, owner 0) and the file's (0666) are judged.
    os.setgid(65534)
    os.setuid(65534)

    def by_replace() -> None:
        fd = os.open(".vfs-tmp-probe", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=dfd)
        os.write(fd, b"x")
        os.close(fd)
        os.replace(".vfs-tmp-probe", "t.txt", src_dir_fd=dfd, dst_dir_fd=dfd)

    def in_place() -> None:
        fd = os.open("t.txt", os.O_WRONLY | os.O_TRUNC, dir_fd=dfd)
        os.write(fd, b"in place by 65534\n")
        os.close(fd)

    attempt("replace in a directory the caller may not write (the file itself is 0666)", by_replace)
    attempt("in-place write of the same file", in_place)

    def ro_replace() -> None:
        fd = os.open(".vfs-tmp-probe", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=ofd)
        os.write(fd, b"replaced\n")
        os.close(fd)
        os.replace(".vfs-tmp-probe", "ro.txt", src_dir_fd=ofd, dst_dir_fd=ofd)

    def ro_in_place() -> None:
        os.close(os.open("ro.txt", os.O_WRONLY | os.O_TRUNC, dir_fd=ofd))

    attempt("in-place write of a 0444 file in the caller's own directory", ro_in_place)
    attempt("replace of that 0444 file", ro_replace)
    os._exit(0)
os.waitpid(pid, 0)
print("  file after the child:", open(target, "rb").read())
print("  the 0444 file after the child:", open(os.path.join(own, "ro.txt"), "rb").read(), facts(os.path.join(own, "ro.txt")))

print("# 10 leftovers: temporary files still in the directory")
print("  ", sorted(n for n in os.listdir(ROOT) if n.startswith(".vfs-tmp-")))

print("# 11 a symlinked directory on the way to the target, pointing out of the folder")
folder = os.path.join(ROOT, "served")
outside = os.path.join(ROOT, "outside")
os.makedirs(folder, exist_ok=True)
os.makedirs(outside, exist_ok=True)
if not os.path.islink(os.path.join(folder, "docs")):
    os.symlink(outside, os.path.join(folder, "docs"))
replace(os.path.join(folder, "docs", "note.txt"), b"written through the link\n")
print("  files now outside the served folder:", os.listdir(outside))
resolved = os.path.realpath(os.path.join(folder, "docs", "note.txt"))
print("  realpath is inside the folder:", resolved.startswith(os.path.realpath(folder) + os.sep))
