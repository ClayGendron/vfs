# What a wrong value for each argument answers

Captured at `0b0dbfda` on 2026-12-25 by `timeout 550 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-10/arguments/what_a_wrong_value_for_each_argument_answers.py`, on SQLite in a file.

Each argument of each verb was read from `PARAMS` and given up to 15 values of other types and 11 odd texts, one at a time, in a call that is otherwise lawful. No value of a wrong type raised, and each was answered `vfs.invalid`. Four odd texts raised, each holding half of a surrogate pair. `cli` is no verb of the table and is not here.

```text
ops with no lawful call here: []
the lawful calls: {'accept_body': 'served', 'add_member': 'served', 'chmod': 'served', 'copy': 'vfs.not_found', 'delete': 'vfs.not_found', 'destroy': 'vfs.not_found', 'edit': 'served', 'exec': 'served', 'glob': 'served', 'grant': 'served', 'grants': 'served', 'grep': 'served', 'ls': 'served', 'mkdir': 'served', 'mkedge': 'served', 'move': 'vfs.not_found', 'read': 'served', 'remove_member': 'served', 'restore': 'vfs.not_found', 'revoke': 'served', 'rmedge': 'served', 'search': 'served', 'set_posture': 'served', 'stat': 'served', 'traverse': 'served', 'tree': 'served', 'versions': 'served', 'write': 'served'}
calls: 4827 ; answers by first kind: {'served': 132, 'vfs.exists': 4, 'vfs.invalid': 4655, 'vfs.invalid.unindexable_pattern': 1, 'vfs.not_found': 20, 'vfs.wrong_kind': 11}
raised: 4
- odd value: glob ext (str_seq): UnicodeEncodeError: [surrogate]
- odd value: grep ext (str_seq): UnicodeEncodeError: [surrogate]
- odd value: search ext (str_seq): UnicodeEncodeError: [surrogate]
- odd value: search query (str): UnicodeEncodeError: surrogate
answered otherwise than `vfs.invalid`: 167
- odd value: accept_body path (path): vfs.not_found: open [, open {
- odd value: add_member member (str): served: open [, open {
- odd value: add_member path (path): served: '', open [, open {
- odd value: chmod path (path): vfs.not_found: open [, open {
- odd value: copy dest (path): served: open [, open {
- odd value: copy request_key (request_key): vfs.not_found: open [, open {
- odd value: copy src (path): vfs.not_found: open [, open {
- odd value: delete path (path): served: open [, open {
- odd value: delete request_key (request_key): vfs.not_found: open [, open {
- odd value: edit new (str): served: ''
- odd value: edit path (path): vfs.not_found: open [, open {
- odd value: exec args (str_seq): served: ['']
- odd value: exec cwd (path): served: '', open [, open {
- odd value: exec path (path): vfs.not_found: open [, open {
- odd value: exec path (path): vfs.wrong_kind: ''
- odd value: glob after (path): served: '', open [, open {
- odd value: glob columns (str_set): served: [surrogate], [NUL], ['']
- odd value: glob ext (str_seq): served: [NUL], ['']
- odd value: glob ext_not (str_seq): served: [surrogate], [NUL], ['']
- odd value: glob globs_not (str_seq): served: [NUL]
- odd value: glob paths (str_seq): served: ['']
- odd value: glob pattern (str): served: NUL, long, deep, open [
- odd value: grant path (path): served: '', open [, open {
- odd value: grant principal (str): served: open [, open {
- odd value: grant request_key (request_key): served: open [, open {
- odd value: grants path (path): served: '', open [, open {
- odd value: grep columns (str_set): served: [surrogate], [NUL], ['']
- odd value: grep ext (str_seq): served: [NUL], ['']
- odd value: grep ext_not (str_seq): served: [surrogate], [NUL], ['']
- odd value: grep globs (str_seq): served: [NUL]
- odd value: grep globs_not (str_seq): served: [NUL]
- odd value: grep paths (str_seq): served: ['']
- odd value: grep pattern (str): served: NUL, long, deep
- odd value: ls after (path): served: open [, open {
- odd value: ls columns (str_set): served: [surrogate], [NUL], ['']
- odd value: ls path (path): served: ''
- odd value: ls path (path): vfs.not_found: open [, open {
- odd value: ls paths (path_seq): served: ['']
- odd value: mkdir path (path): served: open [, open {
- odd value: mkedge edge_type (str): served: long, open [, open {
- odd value: mkedge source (path): served: open [, open {
- odd value: mkedge target (path): served: open [, open {
- odd value: move dest (path): vfs.exists: open [, open {
- odd value: move src (path): vfs.not_found: open [, open {
- odd value: read columns (str_set): served: [surrogate], [NUL], ['']
- odd value: read path (path): vfs.wrong_kind: '', open [, open {
- odd value: read paths (path_seq): vfs.wrong_kind: ['']
- odd value: remove_member member (str): served: open [, open {
- odd value: remove_member path (path): served: '', open [, open {
- odd value: restore path (path): vfs.exists: open [, open {
- odd value: restore to (path): vfs.not_found: open [, open {
- odd value: revoke path (path): served: '', open [, open {
- odd value: revoke principal (str): served: open [, open {
- odd value: rmedge edge_type (str): served: long, open [, open {
- odd value: rmedge source (path): served: open [, open {
- odd value: rmedge target (path): served: open [, open {
- odd value: search columns (str_set): served: [surrogate], [NUL], ['']
- odd value: search ext (str_seq): served: [NUL], ['']
- odd value: search ext_not (str_seq): served: [surrogate], [NUL], ['']
- odd value: search globs (str_seq): served: [NUL]
- odd value: search globs_not (str_seq): served: [NUL]
- odd value: search paths (str_seq): served: ['']
- odd value: set_posture path (path): served: '', open [, open {
- odd value: stat columns (str_set): served: [surrogate], [NUL], ['']
- odd value: stat path (path): served: '', open [, open {
- odd value: stat paths (path_seq): served: ['']
- odd value: traverse columns (str_set): served: [surrogate], [NUL], ['']
- odd value: traverse path (path): served: '', open [, open {
- odd value: traverse paths (path_seq): served: ['']
- odd value: tree after (path): served: open [, open {
- odd value: tree columns (str_set): served: [surrogate], [NUL], ['']
- odd value: tree path (path): served: '', open [, open {
- odd value: versions path (path): vfs.wrong_kind: '', open [, open {
- odd value: versions paths (path_seq): vfs.wrong_kind: ['']
- odd value: write content (str): served: '', long, deep, open [, open {
- odd value: write path (path): vfs.wrong_kind: open [, open {
```
