import sys; from worst import *
W = [f"w{i:02d}" for i in range(20)]
for n, k in [tuple(map(int, a.split(":"))) for a in sys.argv[1:]]: run("w20", f"{n} common words", (W * 20)[:n], k, None, None, limit=100)
