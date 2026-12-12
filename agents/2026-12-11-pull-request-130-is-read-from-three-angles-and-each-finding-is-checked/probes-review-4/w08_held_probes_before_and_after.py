"""Point 1: the held probes run on c27fc2c7 and on 98800d18; the copy run on 98800d18 gets a shim for the renamed modules.

The shim maps `vfs.mcp.adapter` onto `vfs.mcp.budgets`, `vfs.mcp.reply` and `vfs.mcp.testing`, `vfs.mcp.cli` onto
`vfs.mcp.line_tool`, `step.paths` onto `step.reach` and `router_from_url` onto `kernel_from_url`; the probe files
themselves are unchanged. Prints IDENTICAL or DIFFERS for each run and writes both outputs beside a temporary copy.
Observed: 15 identical; m03 (one fewer versions row under text=600, the named more: lines), r04 (a private name made
public), r06 (TypeError for a wrong type), v01 and v02 (V1 and V2 fixed), v04 (15,15,19 became 15,15,15), v06 (V3
fixed, the probe stops at the now refused keyword) and three that differ by timings or stop on the same import.
Run from the worktree: uv run --no-sync python <this file>      (about 25 minutes on four cores)
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _trees import AFTER, BEFORE, extract  # noqa: E402
import concurrent.futures as cf, os, re, subprocess, sys, pathlib
import tempfile
PY = sys.executable
HELD = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(tempfile.mkdtemp(prefix="held-"))
TREES = {"before": extract(BEFORE), "after": extract(AFTER)}
SHIM = '''import sys as _s, types as _t
import vfs.mcp.reply as _R, vfs.mcp.budgets as _B, vfs.mcp.testing as _T, vfs.mcp.line_tool as _L
_m = _t.ModuleType("vfs.mcp.adapter")
for _src in (_B, _R, _T):
    for _k, _v in vars(_src).items():
        if not _k.startswith("__"):
            setattr(_m, _k, _v)
            if _k.isupper() and not _k.startswith("_") and not hasattr(_m, "_" + _k):
                setattr(_m, "_" + _k, _v)
for _k in ("compact_bytes", "json_safe", "model_to_dict", "truncated_warning"):
    setattr(_m, "_" + _k, getattr(_B, _k))
_s.modules["vfs.mcp.adapter"] = _m
import vfs.mcp as _vm
_s.modules["vfs.mcp.cli"] = _L
_vm.adapter = _m; _vm.cli = _L
'''
def prepare(src: pathlib.Path, tree: str) -> pathlib.Path:
    text = src.read_text()
    if tree == "after":
        text = re.sub(r"\bstep\.paths\b", "step.reach", text)
        text = text.replace("router_from_url", "kernel_from_url")
        lines = text.split("\n")
        idx = 0
        for i, line in enumerate(lines):
            if line.startswith("from __future__"):
                idx = i + 1
        lines.insert(idx, SHIM)
        text = "\n".join(lines)
    dest = OUT / tree / src.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text)
    # c_harness etc. live beside the probe
    for sib in src.parent.glob("c_harness.py"):
        (dest.parent / sib.name).write_text(sib.read_text())
    return dest

def run(job):
    rel, args, tag = job
    res = {}
    for tree in ("before", "after"):
        p = prepare(HELD / rel, tree)
        env = dict(os.environ, PYTHONPATH=os.path.join(TREES[tree], "src"))
        try:
            done = subprocess.run([PY, str(p), *args], cwd=TREES[tree], env=env, capture_output=True, text=True, timeout=900)
            out = done.stdout + "\n--stderr--\n" + done.stderr[-3000:] + f"\n--rc {done.returncode}"
        except subprocess.TimeoutExpired:
            out = "TIMEOUT"
        (OUT / f"{tag}.{tree}.txt").write_text(out)
        res[tree] = out
    return tag, res["before"] == res["after"]

jobs = [ (a, b.split(), c) for a, b, c in [
    ("probes/c_held_rights_matrix_dev_against_pull_request.py", "", "rights"),
    ("probes/c_held_rights_matrix_dev_against_pull_request.py", "--policy", "rights_policy"),
    ("probes-merge-check/m02_new_surface_matrix_dev_against_the_merge.py", "--emit", "m02"),
    ("probes-merge-check/m02_new_surface_matrix_dev_against_the_merge.py", "--emit --policy", "m02_policy"),
    ("probes-merge-check/m02_new_surface_matrix_dev_against_the_merge.py", "--emit --deny", "m02_deny"),
    ("probes-merge-check/m01_new_history_and_transfer_surface_under_a_folder_policy.py", "", "m01"),
    ("probes-merge-check/m03_versions_and_new_arguments_through_the_served_tools.py", "", "m03"),
    ("probes-re-review/r01_served_surface_has_no_resources_and_no_links.py", "", "r01"),
    ("probes-re-review/r02_trash_address_and_folder_policies.py", "", "r02"),
    ("probes-re-review/r04_r05_kind_tables_and_one_base64_decoder.py", "", "r04"),
    ("probes-re-review/r06_public_builder_and_transport_values.py", "", "r06"),
    ("probes-re-review/r08_real_answers_against_the_derived_output_schema.py", "", "r08"),
    ("probes-re-review/r09_typed_calls_agree_with_the_verbs.py", "", "r09"),
    ("probes-re-review/r11_wire_budgets_forward_and_roundtrip.py", "", "r11"),
    ("probes-review-3/v01_versions_pages_every_version_once_under_many_budgets.py", "", "v01"),
    ("probes-review-3/v02_a_cut_versions_batch_keys_follow_the_rows_on_the_wire.py", "", "v02"),
    ("probes-review-3/v03_trash_listing_forms_under_a_folder_policy.py", "", "v03"),
    ("probes-review-3/v04_cross_mount_copy_proof_oracle_parity_and_steps.py", "", "v04"),
    ("probes-review-3/v06_serve_keywords_honoured_or_refused.py", "", "v06"),
    ("probes/c_held_served_tools_take_hostile_arguments.py", "", "c_hostile_args"),
    ("probes/c_held_jwt_verifier_and_token_door.py", "", "c_jwt"),
    ("probes/c_held_wire_budgets_forward_and_roundtrip.py", "", "c_budgets"),
    ("probes/c_held_inverse_adapter_hostile_replies.py", "", "c_inverse"),
]]
print("outputs in", OUT, flush=True)
with cf.ThreadPoolExecutor(3) as ex:
    for tag, same in ex.map(run, jobs):
        print(tag, "IDENTICAL" if same else "DIFFERS", flush=True)
