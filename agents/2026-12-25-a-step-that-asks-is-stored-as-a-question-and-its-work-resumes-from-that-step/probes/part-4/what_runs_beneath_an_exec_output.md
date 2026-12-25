# Output of `what_runs_beneath_an_exec.py`

Run on 2026-12-25 at `0b0dbfda` with `PYTHONPATH=. uv run --no-sync python`, Python 3.13.

```text
default_authority is the system actor, so every call that names no authority passes every rights check and is shown to no policy
a tool with an @path argument: <exec /bin/count stat(depth 1) read(depth 1) exec(depth 1) exec>
a shipped word: <exec /bin/true exec(depth 0) exec>
a stored script: <exec /w/run.sh exec(depth 0) read(depth 1) stat(depth 1) read(depth 1) exec>
a script whose first line names a word: <exec /w/count.sh exec(depth 0) read(depth 1) exec>
a line: stat(depth 0) read(depth 0) stat(depth 0) stat(depth 0) write(depth 0) stat(depth 0) delete(depth 0)
a line that runs a tool: stat(depth 0) <exec /bin/count stat(depth 1) read(depth 1) exec(depth 1) exec>
== the ten verbs, a policy denying each
accept_body: vfs.permission_denied; asked []; admitted []
add_member: vfs.permission_denied; asked []; admitted ['add_member(depth 0)']
remove_member: vfs.permission_denied; asked []; admitted ['remove_member(depth 0)']
mkedge: vfs.permission_denied.policy; asked ['mkedge']; admitted ['mkedge(depth 0)']
traverse: vfs.permission_denied.policy; asked ['traverse']; admitted ['traverse(depth 0)']
rmedge: vfs.permission_denied.policy; asked ['rmedge']; admitted ['rmedge(depth 0)']
grants: vfs.permission_denied.policy; asked ['grants']; admitted ['grants(depth 0)']
set_posture: vfs.permission_denied.policy; asked ['set_posture']; admitted ['set_posture(depth 0)']
restore: vfs.permission_denied.policy; asked ['restore']; admitted ['restore(depth 0)']
destroy: vfs.permission_denied.policy; asked ['destroy']; admitted ['destroy(depth 0)']
in STEPS: 28
```
