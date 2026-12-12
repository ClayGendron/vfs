"""Point 6: each fix of groups 1 and 2 reverted in an extracted copy of 98800d18, and the tests that pin it run.

HOLDS when the pinning tests fail with the fix reverted. The copy is restored from a backup after each mutant.
Observed: all eight mutants fail their tests.
Run from the worktree: uv run --no-sync python <this file> [title words]      (about eight minutes)
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _trees import AFTER, extract  # noqa: E402
import pathlib, shutil, subprocess
M = pathlib.Path(extract(AFTER))
PY = sys.executable
MUTS = [
 ("session actor binding dropped", "src/vfs/mcp/serve.py",
  "return AuthenticatedUser(AccessToken(token=\"\", client_id=actor, scopes=[], subject=subjects))",
  "return AuthenticatedUser(AccessToken(token=\"\", client_id=\"vfs.mcp\", scopes=[], subject=subjects))",
  ["tests/mcp/test_sessions.py"]),
 ("start-up check skipped", "src/vfs/command_line.py",
  "    for mount in fs.mounts():\n        storage = mount.storage\n        if not isinstance(storage, DatabaseStorage):",
  "    for mount in ():\n        storage = mount.storage\n        if not isinstance(storage, DatabaseStorage):",
  ["tests/test_cli.py", "tests/test_command_line.py", "tests/mcp/test_command.py"]),
 ("start-up check password unmasked", "src/vfs/command_line.py",
  "return line.replace(secret, \"***\") if secret else line", "return line",
  ["tests/test_cli.py", "tests/test_command_line.py"]),
 ("versions key by leading run", "src/vfs/mcp/reply.py",
  "keys = answer.next_versions_keeping(frozenset(kept_indices))",
  "keys = answer.next_versions_after(next((at for at, index in enumerate(kept_indices) if index != at), len(kept_indices)))",
  ["tests/mcp/test_reply.py", "tests/results/test_versions.py"]),
 ("more lines not drawn", "src/vfs/results/render.py",
  "            self._more = more_lines(file_keys.whole)", "            self._more = \"\"",
  ["tests/mcp/test_reply.py", "tests/results/test_render.py"]),
 ("unstated mark: default value read as unstated", "src/vfs/mcp/serve.py",
  "stated = {name: setting for name, setting in keywords.items() if setting is not _UNSTATED}",
  "stated = {name: setting for name, setting in keywords.items() if setting is not _UNSTATED and setting != defaults.get(name, _UNSTATED)}",
  ["tests/mcp/test_serve.py"]),
 ("proofs run at once", "src/vfs/base.py",
  "        refusals: list[tuple[int, A]] = []\n        for position, proof in enumerate(extra):\n            refusal = await proof(who)\n            if refusal is not None:\n                refusals.append((position, refusal))\n        return refusals",
  "        got = await asyncio.gather(*(proof(who) for proof in extra))\n        return [(position, r) for position, r in enumerate(got) if r is not None]",
  ["tests/base/test_policies.py::test_the_proofs_of_three_cross_mount_groups_read_the_callers_rights_once_a_mount_at_any_size"]),
 ("anon name not stripped", "src/vfs/command_line.py",
  "    name = as_principal.strip()", "    name = as_principal",
  ["tests/test_command_line.py", "tests/mcp/test_command.py"]),
]
only = sys.argv[1:]
for title, rel, old, new, tests in MUTS:
    if only and not any(o in title for o in only): continue
    path = M / rel
    backup = M.parent / (M.name + "-" + path.name + ".bak")
    shutil.copy(path, backup)
    text = path.read_text()
    assert text.count(old) == 1, (title, text.count(old))
    path.write_text(text.replace(old, new))
    try:
        done = subprocess.run([PY, "-m", "pytest", *tests, "-q", "-p", "no:cov", "-p", "no:cacheprovider", "-n", "3", "-q"],
                              cwd=M, env=dict(os.environ, PYTHONPATH=str(M / "src")), capture_output=True, text=True, timeout=900)
        last = [l for l in done.stdout.splitlines() if " passed" in l or " failed" in l or "error" in l.lower()][-1:]
        print(f"{'HOLDS ' if done.returncode == 1 else 'BROKEN'}: {title}: pinning tests rc={done.returncode} {last}", flush=True)
    finally:
        shutil.copy(backup, path)
