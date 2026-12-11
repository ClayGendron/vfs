"""Merge check, question 2: the two JSON fixtures the merge regenerated hold what dev answers and what the merge answers.

`tests/fixtures/params/table.json` freezes the parameter table, the shape rules and the value rules; dev wrote the table
by hand in `vfs/params.py` and the pull request builds it from the step classes. `tests/fixtures/judgements/answers.json`
freezes, for 80 cases over the changing verbs, the answer and the sequence of SQL statement verbs. A fixture regenerated
inside a merge commit proves nothing by itself: it could have been recorded from code the merge broke. This probe records
both from dev's own sources (git archive 85936954 of src/vfs and tests/support into a temporary directory, with the
worktree's built vfs/_native*.so copied in) and from the merged head, and compares each with the checked-in fixture.
The 80 cases are the ones `tests/storage/database/test_judgement_answers.py` lists; the module is loaded by path in both
runs, with the four call classes dev does not have stubbed for the import.
HOLDS means the three agree. Run from the worktree of the merged head: uv run --no-sync python <this file>
`--dump <out.json>` records one run.
"""
import asyncio
import glob
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

DEV = "85936954"
CASES = "tests/storage/database/test_judgement_answers.py"


def serialize(spec) -> dict:
    default = list(spec.default) if isinstance(spec.default, tuple) else spec.default
    return {"name": spec.name, "kind": spec.kind, "required": spec.required, "nullable": spec.nullable, "minimum": spec.minimum, "maximum": spec.maximum,
            "choices": sorted(spec.choices) if spec.choices is not None else None, "default": default, "default_type": type(spec.default).__name__, "doc": spec.doc}


def dump(out: str, cases_file: str) -> None:
    import vfs
    import vfs.storage as storage_pkg
    from vfs.params import PARAMS, RULES, VALUE_RULES

    record: dict = {"vfs_file": vfs.__file__, "params": {op: [serialize(s) for s in specs] for op, specs in PARAMS.items()},
                    "rules": {op: [repr(r) for r in rules] for op, rules in RULES.items()}, "value_rules": {op: [repr(r) for r in rules] for op, rules in VALUE_RULES.items()}}
    for name in ("AcceptBodyCall", "CopyCall", "MoveCall", "RestoreCall"):
        if not hasattr(storage_pkg, name):
            setattr(storage_pkg, name, object)
    spec = importlib.util.spec_from_file_location("merged_judgement_cases", cases_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    async def run() -> dict:
        got = {}
        for name, setup, call in module._cases():
            try:
                answer, verbs = await module._run_case(setup, call)
                got[name] = {"answer": answer, "statements": verbs}
            except Exception as exc:  # a raise is a result to compare, never a crash of the run
                got[name] = {"raised": f"{type(exc).__name__}: {exc}"[:300]}
        return got

    record["judgements"] = asyncio.run(run())
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(record, handle, sort_keys=True)


def main() -> None:
    if "--dump" in sys.argv:
        dump(sys.argv[sys.argv.index("--dump") + 1], sys.argv[sys.argv.index("--dump") + 2])
        return
    bad = 0

    def say(ok: bool, tag: str, detail: str) -> None:
        nonlocal bad
        bad += 0 if ok else 1
        print(f"M4F {'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail}")

    here = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        archive = subprocess.run(["git", "archive", DEV, "src/vfs", "tests/support", "tests/__init__.py"], capture_output=True, check=True, timeout=120)
        subprocess.run(["tar", "-x", "-C", tmp], input=archive.stdout, check=True, timeout=120)
        for built in glob.glob("src/vfs/_native*.so"):
            shutil.copy(built, f"{tmp}/src/vfs/")
        runs = {}
        for name, python_path in (("dev", f"{tmp}/src{os.pathsep}{tmp}"), ("merged", f"{here}/src{os.pathsep}{here}")):
            done = subprocess.run([sys.executable, __file__, "--dump", f"{tmp}/{name}.json", f"{here}/{CASES}"], env={**os.environ, "PYTHONPATH": python_path}, capture_output=True, text=True, timeout=600)
            if done.returncode != 0:
                say(False, f"the {name} run", done.stderr[-500:])
                continue
            with open(f"{tmp}/{name}.json", encoding="utf-8") as handle:
                runs[name] = json.load(handle)
    with open("tests/fixtures/params/table.json", encoding="utf-8") as handle:
        table = json.load(handle)
    with open("tests/fixtures/judgements/answers.json", encoding="utf-8") as handle:
        answers = json.load(handle)
    for name, run in runs.items():
        from_dev_tree = "/src/vfs/" in run["vfs_file"] and (name == "merged") == run["vfs_file"].startswith(here)
        say(from_dev_tree, f"the {name} run imported its own sources", run["vfs_file"])
        for part in ("params", "rules", "value_rules"):
            differing = sorted(op for op in set(run[part]) | set(table[part]) if run[part].get(op) != table[part].get(op))
            say(not differing, f"{name}: {part} equal tests/fixtures/params/table.json", f"{len(run[part])} verbs against {len(table[part])}; differing={differing}")
        cases = run["judgements"]
        raised = sorted(case for case, got in cases.items() if "raised" in got)
        answers_differ = sorted(case for case in set(cases) | set(answers) if cases.get(case, {}).get("answer") != answers.get(case, {}).get("answer"))
        statements_differ = sorted(case for case in set(cases) | set(answers) if cases.get(case, {}).get("statements") != answers.get(case, {}).get("statements"))
        say(not raised and not answers_differ, f"{name}: the answers of the cases equal tests/fixtures/judgements/answers.json", f"{len(cases)} cases against {len(answers)}; raised={raised}; differing={answers_differ}")
        say(not statements_differ, f"{name}: the statement sequences of the cases equal the fixture", f"differing={statements_differ}")
    if "dev" in runs:
        verbs = sorted({case.split("_")[0] for case in runs["dev"]["judgements"]})
        say(True, "what the 80 cases reach", f"case name prefixes: {verbs}")
        head = answers.get("destroy_head_expired_below_open", {})
        say(set(head.get("statements", ["?"])) <= {"SELECT"} and not head.get("answer", {}).get("success", True), "the refused retention pass at the trash head issues reads only", f"statements={head.get('statements')}")
        new_forms = [case for case in answers if any(word in case for word in ("replace", "to_", "dest_vid", "accept", "version"))]
        say(True, "cases that name a form #129 added (none means the fixture does not pin the new forms)", f"{new_forms}")
    print(f"M4F {'HOLDS ' if not bad else 'BROKEN'}: total: {bad} broken")


if __name__ == "__main__":
    main()
