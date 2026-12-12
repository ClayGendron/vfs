"""Parity pin: the store-back sites after the gate are what keep a policy's step equal to what the storage receives.

`edit` with `edits` given as a generator: the verb lists it, and `call["edits"] = ops` stores the list back. The step the
policy is shown holds the operations only because of that line. Run on the tree in the working directory, or with
argv[1] = "mutant" to run the same call with that line's key misspelt in a scratch copy of src/ (argv[2]).
Run from the worktree: uv run --no-sync python <this file> [mutant <scratch dir>]
"""
import os
import shutil
import subprocess
import sys

CHILD = r'''
import asyncio
from vfs import AsyncVirtualFileSystem, Authority, Decision, EditStep, Principal, policy
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.replace import EditOperation
ALICE = Authority.of(Principal("alice"))
seen = []
@policy
async def watch(step: EditStep) -> Decision:
    seen.append(step.edits)
    return Decision.allow()
async def main():
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[watch])
    await fs.write(path="/a.md", content="one two", authority=Authority.system())
    ops = (op for op in [EditOperation(old="one", new="uno")])
    answer = await fs.edit("/a.md", edits=ops, authority=ALICE)
    body = await fs.read("/a.md", authority=Authority.system())
    await fs.close()
    print(len(seen[0]) if seen else "no-step", answer.success, [e.kind for e in answer.errors], repr(body.rows[0].content) if body.rows else None)
asyncio.run(main())
'''


def run(src: str) -> str:
    env = dict(os.environ, PYTHONPATH=src)
    done = subprocess.run([sys.executable, "-c", CHILD], env=env, capture_output=True, text=True, timeout=120)
    return (done.stdout + done.stderr[-600:]).strip()


here = run(os.path.abspath("src"))
print(f"unmutated: edits the policy saw, success, body: {here}")
if len(sys.argv) > 2 and sys.argv[1] == "mutant":
    scratch = os.path.join(os.path.abspath(sys.argv[2]), "src")
    if os.path.exists(scratch):
        shutil.rmtree(scratch)
    shutil.copytree("src", scratch, ignore=shutil.ignore_patterns("__pycache__"))
    base = os.path.join(scratch, "vfs", "base.py")
    text = open(base).read()
    open(base, "w").write(text.replace('call["edits"] = ops', 'call["edit"] = ops', 1))
    there = run(scratch)
    print(f"mutant:    edits the policy saw, success, body: {there}")
    differs = here.split()[0] != there.split()[0]
    print(f"{'BROKEN' if differs else 'HOLDS '}: the policy sees the same edits under the mutant (the pin passes on it, x08)")
    shutil.rmtree(scratch)
