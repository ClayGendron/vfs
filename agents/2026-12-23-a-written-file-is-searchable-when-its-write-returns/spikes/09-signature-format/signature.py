"""The recommended format in readable Python, the compiled twin, and the test as SQL on each engine.

    uv run --no-sync python signature.py        # asserts the four agree, prints the worked examples, checks the edges

`Form` also spells the formats the engine runs compare. `FORM` is the recommended one.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import random
import sqlite3
import subprocess
from dataclasses import dataclass
from itertools import accumulate

from data import RESULTS, SCRATCH, load

from vfs.models.code_grams import GRAM_SIZE, folded_bytes, gram_fold_digest, gram_query, unique_code_grams
from vfs.pattern_matching import compile_verifier

MULTIPLIER = 0x9E3779B97F4A7C15
LOW32, LOW64 = (1 << 32) - 1, (1 << 64) - 1


@dataclass(frozen=True)
class Form:
    tenths: int = 60
    k: int = 3
    floor: int = 512
    cap: int = 131_072
    power: bool = False

    def bits_for(self, grams: int) -> int:
        want = (grams * self.tenths + 9) // 10
        up = 1 << max(0, (want - 1).bit_length()) if self.power else (want + 63) // 64 * 64
        return min(self.cap, max(self.floor, up))


FORM = Form()
FORMS = {
    "round one: pow2 2.5, k1": Form(25, 1, 512, 1 << 26, True),
    "fixed 4096, k1": Form(0, 1, 4096, 4096),
    "fixed 8192, k1": Form(0, 1, 8192, 8192),
    "fixed 8192, k2": Form(0, 2, 8192, 8192),
    "4 bits, k3": Form(40),
    "6 bits, k3": FORM,
    "8 bits, k3": Form(80),
}


def hashes(gram: int, k: int) -> list[int]:
    """The k 32-bit hashes of one trigram: one 64-bit multiply, its high half stepped by its low half made odd."""
    x = (gram * MULTIPLIER) & LOW64
    return [((x >> 32) + i * ((x & LOW32) | 1)) & LOW32 for i in range(k)]


def position(h: int, octets: int) -> int:
    """A hash onto the bits of a signature of `octets` bytes: `(h * octets * 8) >> 32`."""
    return (h * octets) >> 29


def oracle(body: str, form: Form = FORM) -> bytes:
    grams = unique_code_grams(body, folded=True)
    out = bytearray(form.bits_for(len(grams)) // 8)
    for gram in grams:
        for h in hashes(gram, form.k):
            at = position(h, len(out))
            out[at >> 3] |= 1 << (at & 7)
    return bytes(out)


def tag() -> int:
    """What the row was made by: 60 bits of a digest of every choice that moves a bit. Another value reads as absent."""
    f = FORM
    text = f"signature=1;gram={GRAM_SIZE};fold=nl+{gram_fold_digest()};bits={f.tenths}/10;k={f.k};floor={f.floor};cap={f.cap};step=64"
    return int(hashlib.sha256(text.encode()).hexdigest()[:15], 16)


def wanted(groups: list[list[int]], k: int, width: int = 16, terms: int = 1 << 30) -> list[list[int]]:
    """The hashes to test: at most `width` trigrams a group, fewer when the whole plan would pass `terms` tests.

    A group's trigrams are taken evenly along its sorted keys, so no statistics are read. All first hashes come before
    any second: a file that lacks a trigram is refused soonest by a new trigram, not by the same one again.
    """
    width = max(1, min(width, terms // (k * len(groups))))
    out = []
    for group in groups:
        n = len(group)
        kept = group if n <= width else [group[i * n // width] for i in range(width)]
        out.append([hashes(g, k)[i] for i in range(k) for g in kept])
    return out


# --- the compiled twin -------------------------------------------------------------------------------------------------


def built() -> ctypes.CDLL:
    library, source = SCRATCH / "libsignature.so", RESULTS.parent / "kernel.rs"
    if not library.exists() or library.stat().st_mtime < source.stat().st_mtime:
        subprocess.run(["rustc", "--edition", "2021", "-O", "--crate-type", "cdylib", "-o", library, source], check=True, timeout=120)
    lib = ctypes.CDLL(str(library))
    lib.sig_build.restype = ctypes.c_size_t
    lib.sig_build.argtypes = [ctypes.c_char_p, ctypes.c_size_t, *[ctypes.c_uint32] * 5, ctypes.c_void_p]
    lib.sig_admits.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    lib.sig_scan.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]  # fmt: skip
    return lib


LIB = built()
OUT = ctypes.create_string_buffer(1 << 22)


def compiled(folded: bytes, form: Form = FORM) -> bytes:
    return OUT[: LIB.sig_build(folded, len(folded), form.tenths, form.k, form.floor, form.cap, form.power, OUT)]


class Plan:
    """A plan's hashes as the kernel takes them."""

    def __init__(self, tests: list[list[int]]) -> None:
        flat = [h for g in tests for h in g]
        self.hashes = (ctypes.c_uint32 * len(flat))(*flat)
        self.ends = (ctypes.c_uint32 * len(tests))(*accumulate(map(len, tests)))
        self.args = (self.hashes, len(flat), self.ends, len(tests))

    def admits(self, bits: bytes) -> int:
        return LIB.sig_admits(bits, len(bits), *self.args)

    def scan(self, rows: list[bytes]) -> bytes:
        ends = (ctypes.c_uint64 * len(rows))(*accumulate(map(len, rows)))
        out = ctypes.create_string_buffer(len(rows) + 1)
        LIB.sig_scan(b"".join(rows), ends, len(rows), *self.args, out)
        return out.raw[: len(rows)]


# --- the test as SQL ---------------------------------------------------------------------------------------------------


def postgres_test(tests: list[list[int]], bits: str = "s.bits") -> str:
    at = f"get_bit({bits}, (({{}}::bigint * octet_length({bits})) >> 29)::int) = 1"
    return "(" + " OR ".join("(" + " AND ".join(at.format(h) for h in g) + ")" for g in tests) + ")"


ORDERED = bytes(b for bit in range(8) for b in range(256) if b >> bit & 1).hex()
"""For each bit, the 128 byte values that have it set: SQLite has no bit test on a blob, so a byte is looked up here."""


def sqlite_test(tests: list[list[int]], bits: str = "s.bits") -> str:
    def one(h: int) -> str:
        at = f"(({h} * length({bits})) >> 29)"
        return f"instr(substr(x'{ORDERED}', ({at} & 7) * 128 + 1, 128), substr({bits}, ({at} >> 3) + 1, 1)) > 0"

    return "(" + " OR ".join("(" + " AND ".join(map(one, g)) + ")" for g in tests) + ")"


def main() -> None:
    data = load()
    rng = random.Random(1)
    picks = rng.sample(data["tier"], 300)
    edges = {
        "empty": "", "one byte": "a", "two bytes": "ab", "three bytes": "abc", "crlf": "a\r\nb\r\nc\r\n", "nul": "a\0b\0c\0" * 40,
        "control": "".join(map(chr, range(32))) * 4, "japanese": "\u65e5\u672c\u8a9e\u306e\u30c6\u30ad\u30b9\u30c8" * 9, "emoji": "\U0001f600\U0001f601",
        "turkish": "\u0130stanbul I\u0131i\u0130", "kelvin": "300 \u212a kelvin", "surrogate": "x\ud800y", "one run": "a" * 5000,
    }  # fmt: skip
    for form in FORMS.values():
        for body in [*edges.values(), *(t for _, _, t in picks[:100])]:
            assert compiled(folded_bytes(body), form) == oracle(body, form)
    # A literal taken from inside a body always passes, whatever its letters and case; so does the matcher's own plan.
    checked = 0
    for body in [*edges.values(), *(t for _, _, t in picks)]:
        bits = oracle(body)
        lines = [line for line in body.split("\n") if len(line.strip("\r")) >= 3] or ["ab"]
        for _ in range(20):
            line = rng.choice(lines).strip("\r")
            at = rng.randrange(max(1, len(line) - 2))
            needle = line[at : at + rng.randint(3, 30)]
            if "\ud800" in needle:  # no pattern may hold a lone surrogate; a body may
                continue
            for mode, asked in (("sensitive", needle), ("insensitive", needle.upper()), ("insensitive", needle.lower())):
                verifier = compile_verifier(asked, fixed_strings=True, word_regexp=False, case_mode=mode)
                query = gram_query(verifier.gram_plan())
                hit = verifier.count_lines([body.encode("utf-8", "surrogatepass")], cap=1, invert=False, budget=9.0)[0][0]
                if query.is_any():
                    continue
                groups = [sorted(b.grams) for b in getattr(query, "branches", (query,))]
                assert not hit or Plan(wanted(groups, 3)).admits(bits), (needle, mode)
                checked += bool(hit)
    db = sqlite3.connect(":memory:")
    same = 0
    for i in rng.sample(data["kept"], 60):
        tests = wanted(data["patterns"][i]["groups"], 3)
        plan = Plan(tests)
        sql = f"SELECT {sqlite_test(tests, '?1')}"
        for _, _, body in picks[:40]:
            bits = oracle(body)
            slow = any(all(bits[position(h, len(bits)) >> 3] >> (position(h, len(bits)) & 7) & 1 for h in g) for g in tests)
            assert plan.admits(bits) == slow == db.execute(sql, (bits,)).fetchone()[0]
            same += 1
    out = {"parity": f"{len(FORMS)} forms by {len(edges) + 100} bodies, Python and compiled equal byte for byte",
           "true matches admitted": checked, "kernel, Python and SQLite SQL agree": same, "tag": tag(), "edges": {}, "examples": []}  # fmt: skip
    for name, body in edges.items():
        bits = oracle(body)
        out["edges"][name] = {"grams": len(unique_code_grams(body, folded=True)), "octets": len(bits), "bits set": sum(b.bit_count() for b in bits)}
    for text in ("abc", "ret", "\u65e5"):
        raw = folded_bytes(text)
        key = int.from_bytes(raw, "big")
        x = (key * MULTIPLIER) & LOW64
        example = {"trigram": text, "bytes": raw.hex(), "key": key, "product": f"{x:016x}", "hashes": hashes(key, 3)}
        for octets in (64, 512, 1024, 8192):
            at = [position(h, octets) for h in hashes(key, 3)]
            example[f"{octets * 8} bits"] = {"positions": at, "byte, mask": [(p >> 3, 1 << (p & 7)) for p in at]}
        out["examples"].append(example)
    for n in (0, 86, 1112, 5000, 20_000, 30_000):
        out.setdefault("sizes", {})[n] = FORM.bits_for(n)
    out["abc alone"] = oracle("abc").hex()
    RESULTS.joinpath("signature.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
