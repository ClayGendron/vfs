"""Fuzz the PR 137 ULID codec against the dev behaviour (ULID library) both ways."""

import random
import string

from ulid import ULID

from vfs.models.rows import ULIDKey, _int_to_ulid, _ulid_to_int, entry_key_of
from sqlalchemy.dialects import postgresql, sqlite

ALPHA = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_OLD_TABLE = str.maketrans(ALPHA, "0123456789abcdefghijklmnopqrstuv")


def old_bind(value):
    try:
        return ("ok", ULID.from_str(value).bytes)
    except Exception as exc:  # noqa: BLE001
        return ("err", type(exc).__name__)


def new_bind(value):
    try:
        return ("ok", _ulid_to_int(value).to_bytes(16, "big"))
    except Exception as exc:  # noqa: BLE001
        return ("err", type(exc).__name__)


def old_entry_key(value):
    try:
        return ("ok", int(value.translate(_OLD_TABLE), 32).to_bytes(16, "big"))
    except Exception as exc:  # noqa: BLE001
        return ("err", type(exc).__name__)


def new_entry_key(value):
    try:
        return ("ok", entry_key_of(value))
    except Exception as exc:  # noqa: BLE001
        return ("err", type(exc).__name__)


rng = random.Random(137)
cases = []
for _ in range(50000):
    cases.append("".join(rng.choice(ALPHA) for _ in range(26)))
pool = ALPHA + ALPHA.lower() + "ILOUilou" + "_-+ ~!?٣０" + string.punctuation
for _ in range(200000):
    n = rng.choice([25, 26, 26, 26, 27])
    cases.append("".join(rng.choice(pool) for _ in range(n)))
for first in "0123456789ABZ":
    cases.append(first + "Z" * 25)
cases += ["7ZZZZZZZZZZZZZZZZZZZZZZZZZ", "80000000000000000000000000", "0" * 26, "", "01ARZ3NDEKTSV4RRFFQ69G5FAV".lower()]
cases += ["01ARZ3NDEKTSV4RRFFQ69G5FA_", "01ARZ3NDEKTSV4RRFFQ69G5F_A", " 1ARZ3NDEKTSV4RRFFQ69G5FAV", "01ARZ3NDEKTSV4RRFFQ69G5FA٣"]

diff_bind = []
diff_key = []
for c in cases:
    o, n = old_bind(c), new_bind(c)
    if o != n:
        diff_bind.append((c, o, n))
    o2, n2 = old_entry_key(c), new_entry_key(c)
    if o2 != n2:
        diff_key.append((c, o2, n2))
print("cases", len(cases))
print("process_bind_param diffs vs ULID.from_str:", len(diff_bind))
for row in diff_bind[:8]:
    print("  ", row)
print("entry_key_of diffs vs dev entry_key_of:", len(diff_key))
kinds = {}
for c, o, n in diff_key:
    kinds.setdefault((o[0], n[0]), []).append(c)
for k, v in kinds.items():
    print("  ", k, len(v), v[:3])

# result side: encode every 128-bit boundary and random ints
bad = 0
for n in [0, 1, 2**128 - 1, 2**127, 2**80 - 1] + [rng.getrandbits(128) for _ in range(100000)]:
    if _int_to_ulid(n) != str(ULID.from_bytes(n.to_bytes(16, "big"))):
        bad += 1
print("result-side encode diffs:", bad)
# out of range ints silently truncate?
print("encode 2**128 ->", _int_to_ulid(2**128), "(ULID lib would refuse 17 bytes)")
key = ULIDKey()
print("short 15-byte blob decodes to:", key.process_result_value(b"\x01" * 15, sqlite.dialect()))
try:
    print("dev would:", str(ULID.from_bytes(b"\x01" * 15)))
except Exception as exc:  # noqa: BLE001
    print("dev would raise:", type(exc).__name__, exc)
