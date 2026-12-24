"""The corpus, the pattern mix and the truth every script of study 09 reads. Run it first, about three minutes.

    uv run --no-sync python data.py

Files are the distinct tracked UTF-8 files of the checkouts beside this one, 20% prose and 80% code and data, no more
than 3,000 code files from one checkout, shuffled by a fixed seed. The first 25,000 are the pending tier, so a smaller
tier is a prefix. The next 5,000 are held out: patterns are also drawn from them, as an agent greps for text that is not
in what was just written. Files the index gate refuses are kept apart. The truth is vfs's own matcher over every body.
"""

from __future__ import annotations

import json
import pickle
import random
import re
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from vfs.models.code_grams import distinct_gram_count, gram_query, normalize_content
from vfs.native import extension
from vfs.pattern_matching import compile_verifier
from vfs.storage.backends.database.grep import _plan_groups
from vfs.storage.backends.database.indexing import MAX_DISTINCT_GRAMS, MAX_INDEXABLE_BYTES

SCRATCH = Path("/tmp/claude-0/s/006390282487/scratchpad/09")
RESULTS = Path(__file__).parent / "results"
HOME = Path("/home/user")
TIER, HELD = 25_000, 5_000
TIERS = (100, 1_000, 2_500, 10_000, 25_000)
PROSE = {"md", "mdx", "txt", "rst", "sgml", "adoc", "asciidoc", "html", "tex", "org"}
PROSE_SHARE, PER_SOURCE, SEED = 0.2, {"prose": 6_000, "code": 3_000}, 9

# The share of each class in the mix. No measurement of what agents grep for was found: these are an assumption.
WEIGHTS = {
    "identifier": 0.35, "word": 0.10, "phrase": 0.08, "insensitive": 0.10, "regex": 0.17,
    "short3": 0.02, "short4": 0.05, "common": 0.05, "absent": 0.08,
}  # fmt: skip


def read_all() -> tuple[list, list]:
    """Every distinct text file as `(name, kind, text)`: those the index gate takes, then those it refuses."""
    taken: dict[tuple[str, str], list] = {}
    refused, seen = [], set()
    for repo in sorted(p for p in HOME.iterdir() if (p / ".git").exists()):
        listed = subprocess.run(["git", "ls-files", "-z"], cwd=repo, capture_output=True, check=True, timeout=60).stdout
        names = listed.decode("utf-8", "replace").split("\0")
        random.Random(SEED).shuffle(names)
        for name in names:
            path = repo / name
            kind = "prose" if name.rsplit(".", 1)[-1].lower() in PROSE else "code"
            if not name or path.is_symlink() or not path.is_file() or "2026-12-23-a-written" in name:
                continue
            full = len(taken.get((repo.name, kind), ())) >= PER_SOURCE[kind]
            size = path.stat().st_size
            if not 1 <= size <= 32 << 20 or (full and size < 200_000):
                continue
            raw = path.read_bytes()
            if b"\0" in raw or hash(raw) in seen:
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            seen.add(hash(raw))
            folded = extension().gram_fold(normalize_content(text))
            row = (f"{repo.name}/{name}", kind, text)
            if len(raw) > MAX_INDEXABLE_BYTES or distinct_gram_count(folded, MAX_DISTINCT_GRAMS) > MAX_DISTINCT_GRAMS:
                refused.append(row)
            elif not full:
                taken.setdefault((repo.name, kind), []).append(row)
    return [row for rows in taken.values() for row in rows], refused


IDENTIFIER = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{7,24}\b")
WORD = re.compile(r"\b[A-Za-z]{4,10}\b")


def drawn(rng: random.Random, files: list, kind: str | None) -> tuple[str, str]:
    while True:
        name, k, text = rng.choice(files)
        if (kind is None or k == kind) and len(text) > 200:
            return name, text


def patterns(files: list) -> list[dict]:
    """The mix: every literal is drawn from a real file, in the tier or held out, never invented but for `absent`."""
    rng, out = random.Random(SEED), []

    def one(cls: str, make, count: int) -> None:
        held: set[str] = set()
        while len(held) < count:
            got = make()
            if got and got not in held:
                held.add(got)
                out.append({"class": cls, "pattern": got, "fixed": cls != "regex", "case": "insensitive" if cls == "insensitive" else "sensitive"})  # fmt: skip

    def identifier() -> str:
        found = [i for i in IDENTIFIER.findall(drawn(rng, files, "code")[1]) if "_" in i.strip("_") or re.search(r"[a-z][A-Z]", i)]
        return rng.choice(found) if found else ""

    def word() -> str:
        found = WORD.findall(drawn(rng, files, "prose")[1])
        return rng.choice(found) if found else ""

    def short(n: int):
        def make() -> str:
            if rng.random() < 0.6:
                found = re.findall(rf"\b[A-Za-z_][A-Za-z0-9_]{{{n - 1}}}\b", drawn(rng, files, None)[1])
            else:  # an operator, a prefix, a fragment with punctuation
                found = re.findall(rf"(?<=\s)[^\s]{{{n}}}", drawn(rng, files, "code")[1])
            return rng.choice(found) if found else ""
        return make

    def phrase() -> str:
        words = rng.choice(drawn(rng, files, None)[1].splitlines() or [""]).split(" ")
        n = rng.randint(2, 5)
        at = rng.randrange(max(1, len(words) - n + 1))
        got = " ".join(words[at : at + n]).strip()
        return got if 9 <= len(got) <= 60 and got.isascii() and " " in got and re.search("[a-z]{3}", got) else ""

    def insensitive() -> str:
        got = identifier() if rng.random() < 0.5 else word()
        return rng.choice((str.lower, str.upper))(got)

    def regex() -> str:
        a, b, c, w, v = identifier(), identifier(), identifier(), word(), word()
        if not all((a, b, c, w, v)):
            return ""
        shapes = (
            f"({a}|{b}|{c})", f"({w}|{v})", rf"{a}\s*\(", rf"(def|class|fn|func|struct)\s+{a}", rf"{a}.*{b}",
            rf"\b{a[:len(a) * 2 // 3]}\w*", f"[{a[0].upper()}{a[0].lower()}]{a[1:]}", rf"{w}[ _-]?{v}",
            f"(TODO|FIXME|XXX).*{w}", f"(import|from|use|include).*{a}", rf"{a}\s*[=:]", rf"^\s*{w}\s+{v}",
        )  # fmt: skip
        return rng.choice(shapes)

    def absent() -> str:
        """A name built of real parts that no file holds, the hard case: many of its trigrams are present."""
        a, b = identifier(), identifier()
        got = a[: len(a) // 2] + b[len(b) // 2 :]
        return got if 8 <= len(got) <= 25 and not any(got in text for _, _, text in files) else ""

    common = ["return", "import", "self", "test", "error", "license", "value", "string", "function", "class", "config", "public static", "https://", "version", "data", "the "]  # fmt: skip
    one("identifier", identifier, 60)
    one("word", word, 40)
    one("phrase", phrase, 40)
    one("insensitive", insensitive, 40)
    one("regex", regex, 60)
    one("short3", short(3), 40)
    one("short4", short(4), 40)
    one("common", iter(common).__next__, len(common))
    one("absent", absent, 40)
    return out


def main() -> None:
    files, refused = read_all()
    rng = random.Random(SEED)
    rng.shuffle(files)
    prose = [f for f in files if f[1] == "prose"]
    code = [f for f in files if f[1] == "code"]
    cut = int((TIER + HELD) * PROSE_SHARE)
    print(len(prose), "prose", len(code), "code", len(refused), "refused", flush=True)
    assert len(prose) >= cut and len(code) >= TIER + HELD - cut
    files = prose[:cut] + code[: TIER + HELD - cut]
    rng.shuffle(files)
    found = patterns(files)
    tier = files[:TIER]
    for one in found:
        verifier = compile_verifier(one["pattern"], fixed_strings=one["fixed"], word_regexp=False, case_mode=one["case"])
        query = gram_query(verifier.gram_plan())
        one["groups"] = None if query.is_any() else [list(g) for g in _plan_groups(query)]
        one["verifier"] = verifier
    gramless = Counter(p["class"] for p in found if p["groups"] is None)
    texts = [t.encode() for _, _, t in tier]
    parts = [range(at, min(at + 1_000, TIER)) for at in range(0, TIER, 1_000)]

    def truth(one: dict) -> bytes:
        got = bytearray()
        for part in parts:
            counts, done = one["verifier"].count_lines([texts[i] for i in part], cap=1, invert=False, budget=600.0)
            assert done
            got += bytes(1 if c else 0 for c in counts)
        return bytes(got)

    with ThreadPoolExecutor(3) as pool:
        hits = list(pool.map(truth, found))
    for one, got in zip(found, hits, strict=True):
        del one["verifier"]
        one["matches"] = sum(got)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    write_flat("tier", tier)
    write_flat("refused", refused)
    kept = [i for i, p in enumerate(found) if p["groups"] is not None]
    SCRATCH.joinpath("truth.bin").write_bytes(b"".join(hits[i] for i in kept))
    SCRATCH.joinpath("plans.txt").write_text("".join(";".join(",".join(map(str, g)) for g in found[i]["groups"]) + "\n" for i in kept))
    pickle.dump({"tier": tier, "refused": refused, "patterns": found, "kept": kept, "hits": hits}, SCRATCH.joinpath("data.pickle").open("wb"), protocol=5)  # fmt: skip
    RESULTS.joinpath("patterns.json").write_text(
        json.dumps({"weights": WEIGHTS, "gramless": gramless, "patterns": [{**p, "groups": p["groups"] and [len(g) for g in p["groups"]]} for p in found]}) + "\n"
    )
    print(len(found), "patterns", dict(gramless), "without a gram;", len(kept), "kept")


def write_flat(name: str, rows: list) -> None:
    """The folded stream of each body end to end, and beside it `length, stored bytes, is prose` a file."""
    with SCRATCH.joinpath(f"{name}.bin").open("wb") as out, SCRATCH.joinpath(f"{name}.txt").open("w") as facts:
        for _, kind, text in rows:
            folded = extension().gram_fold(normalize_content(text))
            out.write(folded)
            facts.write(f"{len(folded)} {len(text.encode())} {int(kind == 'prose')}\n")


def load() -> dict:
    with SCRATCH.joinpath("data.pickle").open("rb") as held:
        return pickle.load(held)


if __name__ == "__main__":
    main()
