import os, shutil, subprocess, sys, tempfile
from pathlib import Path
W = str(Path(__file__).resolve().parents[5])  # the checkout this file sits in
M = tempfile.mkdtemp(prefix="fix_mutate-")
MUT = {
 "M6": ("    if arms == 1 or site.profile.range_source is None:\n        return 1\n", "    if arms == 1:\n        return 1\n", "generic_floor_sends"),
 "M11": ("    if types + len(near_ids) + len(far_ids) <= site.membership_budget:\n", "    if len(near_ids) + len(far_ids) <= site.membership_budget:\n", "induced_fetch_counts"),
}
for name, (old, new, k) in MUT.items():
    shutil.rmtree(M, ignore_errors=True)
    shutil.copytree(f"{W}/src/vfs", f"{M}/vfs", ignore=shutil.ignore_patterns("__pycache__"))
    dst = f"{M}/vfs/storage/backends/database/traverse.py"
    t = open(dst).read(); assert t.count(old) == 1
    open(dst, "w").write(t.replace(old, new))
    for label, env in (("mutant", dict(os.environ, PYTHONPATH=M)), ("tree", dict(os.environ))):
        r = subprocess.run(["timeout", "300", "uv", "run", "--no-sync", "pytest", "tests/storage/database/test_traverse.py", "-k", k, "-n", "0", "-p", "no:cacheprovider", "-q", "-rf"], cwd=W, env=env, capture_output=True, text=True)
        lines = [l for l in r.stdout.splitlines() if l.startswith(("FAILED", "E  ")) or " passed" in l or " failed" in l]
        print(f"== {name} {label} rc={r.returncode}"); print("\n".join([l for l in lines if l.startswith("FAILED")] + lines[-1:]))
    if name == "M6":
        r = subprocess.run(["timeout","60","uv","run","--no-sync","python","-c","import vfs.storage.backends.database.traverse as t; print(t.__file__)"], cwd=W, env=dict(os.environ, PYTHONPATH=M), capture_output=True, text=True); print("mutant import:", r.stdout.strip())
shutil.rmtree(M, ignore_errors=True)
