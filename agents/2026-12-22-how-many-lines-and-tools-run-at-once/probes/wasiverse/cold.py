import time, wasiverse
def go(label, prog, code, **k):
    ts = []
    for _ in range(3):
        t = time.perf_counter(); r = wasiverse.run(prog, ["-c" if prog == "python" else "-e", code], **k); ts.append(time.perf_counter() - t); assert r.exit_code == 0, r.stderr[:300]
    print(f"{label:34} {1000*sorted(ts)[1]:7.0f} ms", flush=True)
go("python, no snapshot, print", "python", "print(1)"); go("python, no snapshot, import pandas", "python", "import pandas")
go("js, no snapshot", "js", "console.log(1)"); go("perl, no snapshot", "perl", 'print 1')
