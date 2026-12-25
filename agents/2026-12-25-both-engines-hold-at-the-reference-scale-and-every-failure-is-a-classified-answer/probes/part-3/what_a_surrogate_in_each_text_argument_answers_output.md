# What an unpaired surrogate in each text argument answers

EXECUTED on 2026-12-25 on the tree at `0b0dbfda`, on SQLite 3.55.0, by [the probe](what_a_surrogate_in_each_text_argument_answers.py).

## The run

```text
RAISED builtins.UnicodeEncodeError: "'utf-8' codec can't encode character '\\ud800' in position 1: surrogates not allo"
    glob ext, grep ext, search ext
RAISED builtins.UnicodeEncodeError: "'utf-8' codec can't encode character '\\ud800' in position 7: surrogates not allo"
    search query
RAISED builtins.ValueError: 'Path contains lone surrogate: U+D800'
    remove_mount path, update_mount path, install_extensions path
RAISED pydantic_core._pydantic_core.ValidationError: "1 validation error for Entry\n  Value error, 'utf-8' codec can't encode character"
    write entry content
RAISED vfs.exceptions.ValidationError: 'Invalid: a session id contains lone surrogate: U+D800'
    session id
RAISED vfs.exceptions.ValidationError: 'Invalid: after is a value a page returned'
    sessions after
RAISED vfs.exceptions.ValidationError: 'Invalid: owner is an owner id as a listing shows it'
    sessions owner
RAISED vfs.exceptions.ValidationError: 'Invalid: principal is not a lawful principal id'
    session principal
answered vfs.invalid 
    read path, stat path, ls path, tree path, versions path, delete path, restore path, destroy path, mkdir path, grants path, accept_body path, write path, write content, write request_key, write if_vids key, write if_vids value, edit old, edit new, chmod path, move src, move dest, copy src, copy dest, restore to, ls after, tree after, glob pattern, glob paths, glob globs_not, glob after, grep pattern, grep globs, grep globs_not, traverse edge_types_not, versions after, search globs, grant principal, grant level, revoke principal, set_posture posture, add_member group, add_member member, remove_member member, mkedge source, mkedge edge_type, rmedge edge_type, traverse method, traverse edge_types, cli line, cli cwd, exec path, exec cwd
answered vfs.unavailable 
    search ext_not
served
    read columns, glob ext_not, grep ext_not, exec args, exec arguments, exec env name, exec env value
```
