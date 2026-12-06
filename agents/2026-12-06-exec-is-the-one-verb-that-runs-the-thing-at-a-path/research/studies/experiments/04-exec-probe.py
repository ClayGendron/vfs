import os, sys, ctypes, errno
d = sys.argv[1]
def child(fn):
    pid = os.fork()
    if pid == 0:
        try:
            fn()
        except OSError as e:
            print("  child OSError:", errno.errorcode[e.errno]); os._exit(99)
        os._exit(98)
    _, st = os.waitpid(pid, 0)
    print("  wait status exit =", os.waitstatus_to_exitcode(st))
print("1 os.execv (raw execve) on a script with no #!:")
child(lambda: os.execv(d+"/noshebang", ["noshebang", "x"]))
print("2 libc execvp on the same file (PATH lookup + ENOEXEC fallback):")
def via_libc():
    libc = ctypes.CDLL(None, use_errno=True)
    os.environ["PATH"] = d + ":/usr/bin:/bin"
    argv = (ctypes.c_char_p * 3)(b"noshebang", b"x", None)
    libc.execvp(b"noshebang", argv)
    raise OSError(ctypes.get_errno(), "execvp")
child(via_libc)
print("3 posix_spawn on the same file:")
try:
    pid = os.posix_spawn(d+"/noshebang", ["noshebang"], os.environ)
    print("  spawned, exit =", os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]))
except OSError as e:
    print("  posix_spawn OSError:", errno.errorcode[e.errno])
print("4 posix_spawnp on the same file:")
try:
    pid = os.posix_spawnp("noshebang", ["noshebang"], {"PATH": d})
    print("  spawned, exit =", os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]))
except OSError as e:
    print("  posix_spawnp OSError:", errno.errorcode[e.errno])
print("5 execv on '#!/bin/echo first second  third' with args A B:")
child(lambda: os.execv(d+"/twoargs", ["twoargs-argv0", "A", "B"]))
print("6 execv on a script whose #! interpreter is itself a #! script:")
child(lambda: os.execv(d+"/nested", ["nested-argv0", "A"]))
print("7 posix_spawn file action: stdout redirected to a file by data, not code:")
fa = [(os.POSIX_SPAWN_OPEN, 1, d+"/out.txt", os.O_WRONLY|os.O_CREAT|os.O_TRUNC, 0o644)]
pid = os.posix_spawn("/bin/echo", ["echo", "via file action"], os.environ, file_actions=fa)
os.waitpid(pid, 0); print("  out.txt:", open(d+"/out.txt").read().strip())
