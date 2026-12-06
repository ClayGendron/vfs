import os, sys, errno
d = sys.argv[1]
def child(label, fn):
    sys.stdout.flush()
    pid = os.fork()
    if pid == 0:
        try:
            fn()
        except OSError as e:
            print(label, "child OSError:", errno.errorcode[e.errno], flush=True); os._exit(99)
    _, st = os.waitpid(pid, 0)
    print(label, "exit =", os.waitstatus_to_exitcode(st), flush=True)
child("raw execve, no #!:", lambda: os.execv(d+"/noshebang", ["noshebang"]))
child("raw execve, nested #!:", lambda: os.execv(d+"/nested", ["nested"]))
child("raw execve, #!/usr/bin/printf <%s> x  y:", lambda: os.execv(d+"/fmtargs", ["argv0", "A", "B"]))
print()
os.environ["PATH"] = d + ":/usr/bin:/bin"
try:
    pid = os.posix_spawnp("noshebang", ["noshebang"], os.environ)
    print("posix_spawnp exit =", os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]))
except OSError as e:
    print("posix_spawnp OSError:", errno.errorcode[e.errno])
