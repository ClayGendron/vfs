# What the corrected sentences rest on

Captured at `0b0dbfda` on 2026-12-25 by `timeout 240 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-10/what_the_corrected_sentences_rest_on.py`.

- ops: 28 ; tools offered for a file system that serves them all: 23
- never offered: ['accept_body', 'add_member', 'destroy', 'remove_member', 'set_posture'] ; the developer's ops: ['accept_body', 'add_member', 'destroy', 'remove_member', 'set_posture']
- offered equals AGENT_OPS: True
- `grep` of `a{99999999999999999999}` (23 characters): raises OverflowError
- `grep` of `((((((((((((((((((((((((` (1001 characters): raises RecursionError
- `grep` of `a{9999999999999999999999` (5003 characters): raises ValueError
- `grep` of `(?u)(?a)a` (9 characters): raises ValueError
- `grep` of `a(` (2 characters): success=False; errors=['vfs.invalid']
- `ls(3)`: success=False; errors=['vfs.invalid']
- `read(path='relative')`: success=False; errors=['vfs.not_found']
- `grep(3)`: success=False; errors=['vfs.invalid']
- `glob(3)`: success=False; errors=['vfs.invalid']
- `exec` of a stored WebAssembly module: 126  success=False; errors=['vfs.wrong_kind']
