"""What `kernel` sends to the host for a search of many common words, on the corpus of `twenty_words.py`: megabytes and round trips."""
import json, sys
from pathlib import Path
sys.path[:0] = [str(next(Path(__file__).resolve().parent.parent.glob("14-*")))]
import contest
K = contest.load("kernel"); d = K("kernel", "w20"); wire = contest.Wire(d.port); far = K("kernel", "w20", wire.port)
for n in (3, 6, 12, 20):
    for c in ("whole", "10000"): a = ([f"w{i * 20 // n:02d}" for i in range(n)], 1000, *contest.callers(d, c), False); far.search(*a); wire.bytes = wire.trips = 0; far.search(*a); print(json.dumps({"words": n, "caller": c, "k": 1000, "mb": round(wire.bytes / 1e6, 1), "round_trips": wire.trips}), flush=True)
