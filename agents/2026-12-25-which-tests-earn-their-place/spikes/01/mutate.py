"""Apply one fault at a time to a copy of the repository and see which tests fail, with a removal set deselected.

    python mutate.py <book.py> [key ...]        run the faults of a book, all of them or the keys named

A book is a module with ``MUTANTS``: key -> dict(edits=[(path, old, new)], scope=[pytest args], drop="B").
Each fault runs its scope twice where it must: with the set deselected, and, when nothing fails then, with
everything. A fault that only the second run fails has its only killer in the set. The copy is restored from the
text kept in memory, and the outcome is one JSON line in ``mutants.jsonl``.
"""
from __future__ import annotations
import importlib.util, json, os, pathlib, re, subprocess, sys, time
HERE = pathlib.Path(__file__).resolve().parent
TREE = pathlib.Path(os.environ.get("TREE", HERE / "tree"))
PY = os.environ.get("PY", sys.executable)


def run(scope, drop, deadline, jobs=os.environ.get("JOBS", "4")):
    env = {**os.environ, "PYTHONPATH": f"{TREE}/src:{TREE}:{HERE}/plug", "PYTHONDONTWRITEBYTECODE": "1",
           "VFS_TEST_PROGRAMS_REQUIRED": "1", "DROP_IDS": str(HERE / "lists" / f"{drop}-sqlite.txt") if drop else "/dev/null",
           "VFS_TEST_HANG_DIR": str(HERE / "mut-hangs")}
    began = time.time()
    args = [PY, "-m", "pytest", "-p", "drop_ids", "-q", "-rfE", "--tb=no", "-n", jobs, "-o", f"cache_dir={HERE}/cache-mut", *scope]
    proc = subprocess.Popen(args, cwd=TREE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        out, _ = proc.communicate(timeout=deadline)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, 9)
        out, _ = proc.communicate()
        out += "\nDEADLINE"
    failed = sorted({m[1] for m in re.finditer(r"^(?:FAILED|ERROR) (\S+(?:\[.*?\])?)(?: - |$)", out, re.M)})
    tail = [line for line in out.strip().splitlines() if line.strip()][-1]
    return {"rc": proc.returncode, "failed": failed, "tail": tail, "seconds": round(time.time() - began, 1)}


def main():
    spec = importlib.util.spec_from_file_location("book", sys.argv[1])
    book = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(book)
    for key in sys.argv[2:] or list(book.MUTANTS):
        mutant = book.MUTANTS[key]
        kept = {}
        problem = ""
        for path, old, new in mutant["edits"]:
            text = (TREE / path).read_text()
            kept.setdefault(path, text)
            if text.count(old) != mutant.get("count", 1):
                problem = f"{path}: {text.count(old)} places for {old[:60]!r}"
                break
            (TREE / path).write_text(text.replace(old, new))
        record = {"key": key, "why": mutant.get("why", ""), "edits": mutant["edits"], "scope": mutant["scope"]}
        try:
            if problem:
                record["outcome"] = "not applied: " + problem
            else:
                drop, deadline = mutant.get("drop", "B"), mutant.get("deadline", 400)
                record["without"] = run(mutant["scope"], drop, deadline)
                if record["without"]["rc"] == 0 or mutant.get("both"):
                    record["with"] = run(mutant["scope"], None, deadline)
                bad = record["without"]["rc"] not in (0, 1)
                killed = record["without"]["rc"] == 1
                record["outcome"] = ("rc " + str(record["without"]["rc"])) if bad else "killed without the set" if killed else (
                    "ONLY IN THE SET" if record["with"]["rc"] == 1 else "survives everything")
        finally:
            for path, text in kept.items():
                (TREE / path).write_text(text)
        with open(HERE / "mutants.jsonl", "a") as log:
            log.write(json.dumps(record) + "\n")
        shown = record.get("with") or record.get("without") or {}
        print(key, "|", record["outcome"], "|", (record.get("without") or {}).get("tail"), "|", len(shown.get("failed", [])), [f.rsplit("::", 1)[-1][:90] for f in shown.get("failed", [])[:4]], flush=True)


main()
