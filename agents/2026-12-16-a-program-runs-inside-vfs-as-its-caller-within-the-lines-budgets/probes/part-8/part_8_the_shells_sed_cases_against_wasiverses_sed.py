"""Run every case of the shell's corpus that types `sed` twice under bash: once with the host's GNU
sed 4.9 (the baseline, which shows what the harness itself changes) and once with wasiverse's sed,
the module the build probe made at its pinned digest, run by the built wasiverse wheel over the
case's directory. Each run is judged as the corpus judges the shell: stdout and status exactly,
stderr exactly where the case says so and as empty-or-not otherwise, against the answer the
shell gives today (`<case>.shell.json` where a delta exists, bash's record otherwise).

Run: python3 -I part_8_the_shells_sed_cases_against_wasiverses_sed.py   (after the build probe)
"""
import base64, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

SCRATCH = Path("/tmp/claude-0/s/996450330415/scratchpad")
SHELL = Path("/home/user/vfs/tests/shell")
WASIVERSE = Path("/home/user/wasi-python")
STAND_IN = '''import os, stat, sys
import wasiverse
mode = os.fstat(0).st_mode
data = sys.stdin.buffer.read() if (stat.S_ISFIFO(mode) or stat.S_ISREG(mode)) else b""
had_tmp = os.path.exists("tmp")
c = wasiverse.run(sys.argv[1:], program="sed", root=os.getcwd(), stdin=data)
if not had_tmp and os.path.isdir("tmp") and not os.listdir("tmp"):
    os.rmdir("tmp")
sys.stdout.buffer.write(c.stdout); sys.stdout.flush()
sys.stderr.buffer.write(c.stderr); sys.stderr.flush()
if c.trapped: sys.stderr.write("[trapped %s]\\n" % c.trapped)
sys.exit(c.exit_code)
'''


def stand_in() -> Path:
    bin_dir = SCRATCH / "sedbin"
    bin_dir.mkdir(exist_ok=True)
    (SCRATCH / "wsed.py").write_text(STAND_IN)
    sed = bin_dir / "sed"
    sed.write_text(
        "#!/bin/bash\n"
        f"exec env WASIVERSE_ARTIFACTS={SCRATCH}/sedart WASIVERSE_CACHE={WASIVERSE}/build/wasiverse-test-cache "
        f"{WASIVERSE}/.venv/bin/python -I {SCRATCH}/wsed.py \"$@\"\n"
    )
    sed.chmod(0o755)
    return bin_dir


def stream(record: dict, name: str) -> bytes:
    if name in record:
        return record[name].encode()
    return base64.b64decode(record.get(f"{name}_base64", ""))


def run_case(script: Path, extra_path: str) -> tuple[bytes, bytes, int]:
    source = script.read_text()
    with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
        work = Path(tmp) / "work"
        if "# world: seed" in source:
            shutil.copytree(SHELL / "world", work)
        else:
            work.mkdir()
        env = {"HOME": "/home/agent", "PATH": f"{extra_path}/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C.UTF-8",
               "TZ": "UTC", "USER": "agent", "LOGNAME": "agent", "TERM": "dumb"}
        done = subprocess.run(["bash", "--norc", "--noprofile", "-c", source.rstrip("\n"), "bash"], cwd=work,
                              env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        return done.stdout, done.stderr, done.returncode


def judge(script: Path, got: tuple[bytes, bytes, int]) -> str | None:
    delta = script.with_suffix(".shell.json")
    record = json.loads((delta if delta.exists() else script.with_suffix(".json")).read_text())
    exact = "# stderr: exact" in script.read_text()
    out, err, status = got
    why = []
    if out != stream(record, "stdout"):
        why.append(f"stdout {stream(record, 'stdout')!r} -> {out!r}")
    if status != record["status"]:
        why.append(f"status {record['status']} -> {status}")
    want_err = stream(record, "stderr")
    if (exact and err != want_err) or (not exact and bool(err) != bool(want_err)):
        why.append(f"stderr {want_err[:300]!r} -> {err[:300]!r}")
    return "; ".join(why) or None


def main() -> None:
    assert (SCRATCH / "sedart/sed/sed.wasm").exists(), "run the build probe first"
    bin_dir = stand_in()
    word = re.compile(r"(^|[\s|;&(`$])sed(\s|$)")
    cases = sorted(p for p in (SHELL / "cases").rglob("*.sh")
                   if any(word.search(line) for line in p.read_text().splitlines() if not line.startswith("#")))
    print(f"cases that type sed: {len(cases)}")
    harness_noise, differs, same = [], [], []
    for script in cases:
        name = script.relative_to(SHELL / "cases").with_suffix("").as_posix()
        base = judge(script, run_case(script, ""))
        mine = judge(script, run_case(script, f"{bin_dir}:"))
        if base is not None:
            harness_noise.append((name, base, mine))
        elif mine is not None:
            differs.append((name, mine))
        else:
            same.append(name)
    print(f"\n== {len(same)} cases answer the same with wasiverse's sed")
    for name in same:
        print("  ", name)
    print(f"\n== {len(differs)} cases differ with wasiverse's sed where the host's GNU sed matches")
    for name, why in differs:
        print(f"-- {name}\n   {why}")
    print(f"\n== {len(harness_noise)} cases the harness itself changes (host GNU sed does not match either)")
    for name, base, mine in harness_noise:
        print(f"-- {name}\n   GNU: {base}\n   wasiverse: {mine}")


if __name__ == "__main__":
    sys.exit(main())
