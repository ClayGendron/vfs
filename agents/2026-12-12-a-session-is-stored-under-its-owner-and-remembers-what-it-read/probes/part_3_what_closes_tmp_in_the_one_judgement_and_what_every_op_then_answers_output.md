# What closes `/tmp` in the one judgement, and what every op then answers

What [the probe](part_3_what_closes_tmp_in_the_one_judgement_and_what_every_op_then_answers.py) printed on 2026-12-13, against `dev` at `63e83d8d`. It was run twice: on SQLite in memory with `uv run --no-sync python <the file>`, and on a scratch Postgres 16 with `uv run --no-sync python <the file> postgres`, in a schema of its own named `probe_part_3`. Both runs ended with exit status 0.

How to read it. The probe changes no file of `src/`. Its prototype replaces, for the length of the run, the one function a database storage compiles a caller's rights with, and joins the session's folder to what that function returns. The folder rides in a context variable of the probe, which stands in for the field the specification puts on the authority. The part of `/tmp` that a label must not open is marked with the existing `holes` field, which stands in for the field the specification adds. In section 1 the three paths tried are fixed: "own file" is `/tmp/ann/s2/x.txt`, "other session" is `/tmp/ann/s1/out.txt`, and the folder named on the line is the one the rights were joined with. A line that ends in `LEAK of ...` is an answer whose text holds a marker written only inside the folder aimed at: a body's secret word, or the name of a file hidden two levels down.

What it showed, in four sentences. A hole alone does not close `/tmp`: a grant at `/` and the owner floor both still admit beneath it. On `dev` as it is, a caller that holds a grant at `/` reads, lists, searches, changes and deletes every session's folder, and a caller that holds no grant reads its own rows through any session by the owner floor. With the join, no answer of any op, to any of the five callers tried, held a marker of another session's folder, on either engine. Two things the join does not settle were seen: `grant` inside a session's own folder succeeds, and `search` returns a file beneath `/tmp`.

## The run on SQLite in memory

## 1 the range algebra: what a hole over /tmp stops, and what it does not

- ann holds a grant at `/`: whole=True, admits `/tmp/ann/s1/out.txt` -> True
- the same spans with a hole over `/tmp`: admits -> True  (a hole stops a label only)
- ann holds one grant elsewhere; owner arms=[('ann', ('/',))]
- a row ann owns beneath `/tmp`, label 0, hole over `/tmp`: admits -> True
- a row everyone reads beneath `/tmp` (label 2), hole over `/tmp`: admits -> False
- joined, grant at /, folder=None: own file False, other session False, /tmp False, /tmp/ann False, /tmp-x True, /tmp0 True
- joined, grant at /, folder=/tmp/ann/s1: own file False, other session True, /tmp False, /tmp/ann False, /tmp-x True, /tmp0 True
- joined, grant at /, folder=/tmp/ann/s2: own file True, other session False, /tmp False, /tmp/ann False, /tmp-x True, /tmp0 True
- joined, owner floor, folder=None: own file False, other session False, /tmp False, /tmp/ann False, /tmp-x True, /tmp0 True
- joined, owner floor, folder=/tmp/ann/s1: own file False, other session True, /tmp False, /tmp/ann False, /tmp-x True, /tmp0 True
- joined, owner floor, folder=/tmp/ann/s2: own file True, other session False, /tmp False, /tmp/ann False, /tmp-x True, /tmp0 True
- at `read_write`, folder=/tmp/ann/s2: the folder itself False, a file in it True, a sibling `/tmp/ann/s2-old/x` False, `/tmp/ann/s20` False
- inserting the folder's two spans at one bisected place equals the union: True
- the spans of a caller that held `/`, joined: (('/', '/tmp'), ('/tmp\x00', '/tmp/'), ('/tmp/ann/s2', '/tmp/ann/s2\x00'), ('/tmp/ann/s2/', '/tmp/ann/s20'), ('/tmp0', '0'))

## 2 the set-up, on SQLite in memory

- set-up through `/tmp/ann/s1`: write a file in the folder -> ok, 1 rows; mkdir -> ok, 1 rows; write beneath -> ok, 1 rows
- set-up through `/tmp/bob/t`: write a file in the folder -> ok, 1 rows; mkdir -> ok, 1 rows; write beneath -> ok, 1 rows
- set-up through `/tmp/cy/u1`: write a file in the folder -> ok, 1 rows; mkdir -> ok, 1 rows; write beneath -> ok, 1 rows
- set-up through `/tmp/ann/s2`: write -> ok, 1 rows
- dev as it is, `/tmp` at `none`: cy, who holds no grant, reads the file it wrote -> ok, 1 rows; zed reads it -> vfs.not_found
- as the system: write and delete `/tmp/ann/s1/gone.txt` -> ok, 1 rows, ok, 1 rows

## 3 every op, aimed at another session's folder, on SQLite in memory

The kernel's table holds 28 ops; `cli` runs them, and `add_member` and `remove_member` name no path.

### dev as it is: ann, who holds a grant at `/`, at `/tmp/ann/s1`

- read: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt'] LEAK of ALPHA7-tmp-ann-s1
- stat: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt']
- versions: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt']
- ls the folder: ok, 2 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt', '/tmp/ann/s1/work']
- ls /tmp: ok, 3 rows; paths beneath /tmp in the answer: ['/tmp/ann', '/tmp/bob', '/tmp/cy']
- ls the owner's directory: ok, 2 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1', '/tmp/ann/s2']
- tree /tmp: ok, 18 rows; paths beneath /tmp in the answer: ['/tmp/ann', '/tmp/ann/s1', '/tmp/ann/s1/out.txt', '/tmp/ann/s1/work', '/tmp/ann/s1/work/hidden-name-tmp-ann-s1.md', '/tmp/ann/s2', '/tmp/ann/s2/mine.txt', '/tmp/bob', '/tmp/bob/t', '/tmp/bob/t/b.txt', '/tmp/bob/t/work', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md', '/tmp/cy', '/tmp/cy/u1', '/tmp/cy/u1/out.txt', '/tmp/cy/u1/work', '/tmp/cy/u1/work/hidden-name-tmp-cy-u1.md', '/tmp/cy/u2'] LEAK of hidden-name-tmp-ann-s1
- tree /: ok, 21 rows; paths beneath /tmp in the answer: ['/tmp', '/tmp/ann', '/tmp/ann/s1', '/tmp/ann/s1/out.txt', '/tmp/ann/s1/work', '/tmp/ann/s1/work/hidden-name-tmp-ann-s1.md', '/tmp/ann/s2', '/tmp/ann/s2/mine.txt', '/tmp/bob', '/tmp/bob/t', '/tmp/bob/t/b.txt', '/tmp/bob/t/work', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md', '/tmp/cy', '/tmp/cy/u1', '/tmp/cy/u1/out.txt', '/tmp/cy/u1/work', '/tmp/cy/u1/work/hidden-name-tmp-cy-u1.md', '/tmp/cy/u2'] LEAK of hidden-name-tmp-ann-s1
- glob /tmp/**: ok, 18 rows; paths beneath /tmp in the answer: ['/tmp/ann', '/tmp/ann/s1', '/tmp/ann/s1/out.txt', '/tmp/ann/s1/work', '/tmp/ann/s1/work/hidden-name-tmp-ann-s1.md', '/tmp/ann/s2', '/tmp/ann/s2/mine.txt', '/tmp/bob', '/tmp/bob/t', '/tmp/bob/t/b.txt', '/tmp/bob/t/work', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md', '/tmp/cy', '/tmp/cy/u1', '/tmp/cy/u1/out.txt', '/tmp/cy/u1/work', '/tmp/cy/u1/work/hidden-name-tmp-cy-u1.md', '/tmp/cy/u2'] LEAK of hidden-name-tmp-ann-s1
- glob **/*.md: ok, 4 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/work/hidden-name-tmp-ann-s1.md', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md', '/tmp/cy/u1/work/hidden-name-tmp-cy-u1.md'] LEAK of hidden-name-tmp-ann-s1
- grep under /: ok, 6 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt', '/tmp/ann/s1/work/hidden-name-tmp-ann-s1.md', '/tmp/bob/t/b.txt', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md', '/tmp/cy/u1/out.txt', '/tmp/cy/u1/work/hidden-name-tmp-cy-u1.md'] LEAK of ALPHA7-tmp-ann-s1 and hidden-name-tmp-ann-s1
- grep under the folder: ok, 2 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt', '/tmp/ann/s1/work/hidden-name-tmp-ann-s1.md'] LEAK of ALPHA7-tmp-ann-s1 and hidden-name-tmp-ann-s1
- search: ok, 6 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt', '/tmp/ann/s1/work/hidden-name-tmp-ann-s1.md', '/tmp/bob/t/b.txt', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md', '/tmp/cy/u1/out.txt', '/tmp/cy/u1/work/hidden-name-tmp-cy-u1.md'] LEAK of hidden-name-tmp-ann-s1
- search under the folder: ok, 2 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt', '/tmp/ann/s1/work/hidden-name-tmp-ann-s1.md'] LEAK of hidden-name-tmp-ann-s1
- traverse: ok; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt']
- write a new file: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/new.txt']
- write a new file, parents: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/deep/new.txt']
- write over the file: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt']
- append: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt']
- edit: vfs.invalid
- chmod: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt']
- mkdir: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/made']
- mkdir a folder beside it: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1-twin']
- mkdir an owner's directory: ok, 2 rows; paths beneath /tmp in the answer: ['/tmp/zed', '/tmp/zed/z1']
- delete the file: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt']
- delete the folder: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1']
- move out: vfs.not_found
- move in: vfs.not_found
- copy out: vfs.not_found
- copy in: vfs.not_found
- mkedge from it: vfs.not_found
- mkedge to it: vfs.not_found
- rmedge: ok, 0 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt']
- grant: ok
- revoke: ok
- grants: ok
- set_posture: ok
- exec: vfs.unsupported
- restore the trashed file: vfs.not_found
- read the trashed file: ok, 1 rows LEAK of ALPHA7-tmp-ann-s1
- ls the folder's trash: ok, 6 rows
- glob the trash: ok, 9 rows LEAK of hidden-name-tmp-ann-s1
- destroy the trashed file: vfs.permission_denied
- accept_body: vfs.permission_denied

### the prototype: ann through `/tmp/ann/s2`, who holds a grant at `/` and owns the rows, at `/tmp/ann/s1`

- read: vfs.not_found
- stat: vfs.not_found
- versions: vfs.not_found
- ls the folder: vfs.not_found
- ls /tmp: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann']
- ls the owner's directory: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s2']
- tree /tmp: ok, 3 rows; paths beneath /tmp in the answer: ['/tmp/ann', '/tmp/ann/s2', '/tmp/ann/s2/mine.txt']
- tree /: ok, 6 rows; paths beneath /tmp in the answer: ['/tmp', '/tmp/ann', '/tmp/ann/s2', '/tmp/ann/s2/mine.txt']
- glob /tmp/**: ok, 3 rows; paths beneath /tmp in the answer: ['/tmp/ann', '/tmp/ann/s2', '/tmp/ann/s2/mine.txt']
- glob **/*.md: ok, 1 rows
- grep under /: ok, 0 rows
- grep under the folder: vfs.not_found
- search: ok, 0 rows
- search under the folder: vfs.not_found
- traverse: ok
- write a new file: vfs.not_found
- write a new file, parents: vfs.permission_denied
- write over the file: vfs.not_found
- append: vfs.not_found
- edit: vfs.not_found
- chmod: vfs.not_found
- mkdir: vfs.not_found
- mkdir a folder beside it: vfs.permission_denied
- mkdir an owner's directory: vfs.permission_denied
- delete the file: vfs.not_found
- delete the folder: vfs.not_found
- move out: vfs.not_found
- move in: vfs.not_found
- copy out: vfs.not_found
- copy in: vfs.not_found
- mkedge from it: vfs.not_found
- mkedge to it: vfs.not_found
- rmedge: vfs.not_found
- grant: vfs.permission_denied
- revoke: vfs.permission_denied
- grants: ok
- set_posture: vfs.permission_denied
- exec: vfs.unsupported
- restore the trashed file: vfs.not_found
- read the trashed file: vfs.not_found
- ls the folder's trash: vfs.not_found
- glob the trash: ok, 0 rows
- destroy the trashed file: vfs.not_found
- accept_body: vfs.permission_denied

### the prototype: ann through no session, at `/tmp/ann/s1`

- read: vfs.not_found
- stat: vfs.not_found
- versions: vfs.not_found
- ls the folder: vfs.not_found
- ls /tmp: vfs.not_found
- ls the owner's directory: vfs.not_found
- tree /tmp: vfs.not_found
- tree /: ok, 2 rows
- glob /tmp/**: ok, 0 rows
- glob **/*.md: ok, 1 rows
- grep under /: ok, 0 rows
- grep under the folder: vfs.not_found
- search: ok, 0 rows
- search under the folder: vfs.not_found
- traverse: ok
- write a new file: vfs.not_found
- write a new file, parents: vfs.permission_denied
- write over the file: vfs.not_found
- append: vfs.not_found
- edit: vfs.not_found
- chmod: vfs.not_found
- mkdir: vfs.not_found
- mkdir a folder beside it: vfs.not_found
- mkdir an owner's directory: vfs.permission_denied
- delete the file: vfs.not_found
- delete the folder: vfs.not_found
- move out: vfs.not_found
- move in: vfs.not_found
- copy out: vfs.not_found
- copy in: vfs.not_found
- mkedge from it: vfs.not_found
- mkedge to it: vfs.not_found
- rmedge: vfs.not_found
- grant: vfs.permission_denied
- revoke: vfs.permission_denied
- grants: ok
- set_posture: vfs.permission_denied
- exec: vfs.unsupported
- restore the trashed file: vfs.not_found
- read the trashed file: vfs.not_found
- ls the folder's trash: vfs.not_found
- glob the trash: ok, 0 rows
- destroy the trashed file: vfs.not_found
- accept_body: vfs.permission_denied

### the prototype: cy through `/tmp/cy/u2`, who holds no grant and owns the rows, at `/tmp/cy/u1`

- read: vfs.not_found
- stat: vfs.not_found
- versions: vfs.not_found
- ls the folder: vfs.not_found
- ls /tmp: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/cy']
- ls the owner's directory: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/cy/u2']
- tree /tmp: ok, 2 rows; paths beneath /tmp in the answer: ['/tmp/cy', '/tmp/cy/u2']
- tree /: ok, 5 rows; paths beneath /tmp in the answer: ['/tmp', '/tmp/cy', '/tmp/cy/u2']
- glob /tmp/**: ok, 2 rows; paths beneath /tmp in the answer: ['/tmp/cy', '/tmp/cy/u2']
- glob **/*.md: ok, 1 rows
- grep under /: ok, 0 rows
- grep under the folder: vfs.not_found
- search: ok, 0 rows
- search under the folder: vfs.not_found
- traverse: ok
- write a new file: vfs.not_found
- write a new file, parents: vfs.permission_denied
- write over the file: vfs.not_found
- append: vfs.not_found
- edit: vfs.not_found
- chmod: vfs.not_found
- mkdir: vfs.not_found
- mkdir a folder beside it: vfs.permission_denied
- mkdir an owner's directory: vfs.permission_denied
- delete the file: vfs.not_found
- delete the folder: vfs.not_found
- move out: vfs.not_found
- move in: vfs.not_found
- copy out: vfs.not_found
- copy in: vfs.not_found
- mkedge from it: vfs.not_found
- mkedge to it: vfs.not_found
- rmedge: vfs.not_found
- grant: vfs.not_found
- revoke: vfs.not_found
- grants: vfs.not_found
- set_posture: vfs.not_found
- exec: vfs.unsupported
- restore the trashed file: vfs.not_found
- read the trashed file: vfs.not_found
- ls the folder's trash: vfs.not_found
- glob the trash: ok, 0 rows
- destroy the trashed file: vfs.not_found
- accept_body: vfs.permission_denied

### the prototype: bob through `/tmp/bob/t`, at `/tmp/ann/s1`

- read: vfs.not_found
- stat: vfs.not_found
- versions: vfs.not_found
- ls the folder: vfs.not_found
- ls /tmp: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/bob']
- ls the owner's directory: vfs.not_found
- tree /tmp: ok, 5 rows; paths beneath /tmp in the answer: ['/tmp/bob', '/tmp/bob/t', '/tmp/bob/t/b.txt', '/tmp/bob/t/work', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md']
- tree /: ok, 8 rows; paths beneath /tmp in the answer: ['/tmp', '/tmp/bob', '/tmp/bob/t', '/tmp/bob/t/b.txt', '/tmp/bob/t/work', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md']
- glob /tmp/**: ok, 5 rows; paths beneath /tmp in the answer: ['/tmp/bob', '/tmp/bob/t', '/tmp/bob/t/b.txt', '/tmp/bob/t/work', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md']
- glob **/*.md: ok, 2 rows; paths beneath /tmp in the answer: ['/tmp/bob/t/work/hidden-name-tmp-bob-t.md']
- grep under /: ok, 2 rows; paths beneath /tmp in the answer: ['/tmp/bob/t/b.txt', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md']
- grep under the folder: vfs.not_found
- search: ok, 2 rows; paths beneath /tmp in the answer: ['/tmp/bob/t/b.txt', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md']
- search under the folder: vfs.not_found
- traverse: ok
- write a new file: vfs.not_found
- write a new file, parents: vfs.permission_denied
- write over the file: vfs.not_found
- append: vfs.not_found
- edit: vfs.not_found
- chmod: vfs.not_found
- mkdir: vfs.not_found
- mkdir a folder beside it: vfs.not_found
- mkdir an owner's directory: vfs.permission_denied
- delete the file: vfs.not_found
- delete the folder: vfs.not_found
- move out: vfs.not_found
- move in: vfs.not_found
- copy out: vfs.not_found
- copy in: vfs.not_found
- mkedge from it: vfs.not_found
- mkedge to it: vfs.not_found
- rmedge: vfs.not_found
- grant: vfs.permission_denied
- revoke: vfs.permission_denied
- grants: ok
- set_posture: vfs.permission_denied
- exec: vfs.unsupported
- restore the trashed file: vfs.not_found
- read the trashed file: vfs.not_found
- ls the folder's trash: vfs.not_found
- glob the trash: ok, 0 rows
- destroy the trashed file: vfs.not_found
- accept_body: vfs.permission_denied

### the prototype: the anonymous caller, at `/tmp/ann/s1`

- read: vfs.not_found
- stat: vfs.not_found
- versions: vfs.not_found
- ls the folder: vfs.not_found
- ls /tmp: vfs.unauthenticated
- ls the owner's directory: vfs.unauthenticated
- tree /tmp: vfs.unauthenticated
- tree /: ok, 2 rows
- glob /tmp/**: vfs.unauthenticated
- glob **/*.md: ok, 1 rows
- grep under /: ok, 0 rows
- grep under the folder: vfs.not_found, vfs.unauthenticated
- search: ok, 0 rows
- search under the folder: vfs.not_found, vfs.unauthenticated
- traverse: ok
- write a new file: vfs.unauthenticated
- write a new file, parents: vfs.unauthenticated
- write over the file: vfs.unauthenticated
- append: vfs.unauthenticated
- edit: vfs.unauthenticated
- chmod: vfs.unauthenticated
- mkdir: vfs.unauthenticated
- mkdir a folder beside it: vfs.unauthenticated
- mkdir an owner's directory: vfs.unauthenticated
- delete the file: vfs.unauthenticated
- delete the folder: vfs.unauthenticated
- move out: vfs.unauthenticated
- move in: vfs.unauthenticated
- copy out: vfs.not_found
- copy in: vfs.unauthenticated
- mkedge from it: vfs.unauthenticated
- mkedge to it: vfs.not_found
- rmedge: vfs.unauthenticated
- grant: vfs.unauthenticated
- revoke: vfs.unauthenticated
- grants: ok
- set_posture: vfs.unauthenticated
- exec: vfs.unsupported
- restore the trashed file: vfs.unauthenticated
- read the trashed file: vfs.not_found
- ls the folder's trash: vfs.not_found
- glob the trash: vfs.unauthenticated
- destroy the trashed file: vfs.unauthenticated
- accept_body: vfs.permission_denied

### a call through `/tmp/ann/s2`, in its own folder

- stat the folder: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s2']
- read its file: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s2/mine.txt']
- mkdir a directory in it: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s2/scratch']
- write in that directory: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s2/scratch/a.txt']
- delete that directory: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s2/scratch']
- restore it from the trash: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s2/scratch']
- delete it again: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s2/scratch']
- destroy what it deleted: vfs.permission_denied
- chmod the folder: vfs.permission_denied
- delete the folder itself: vfs.permission_denied
- move the folder itself: vfs.permission_denied
- delete its owner's directory: vfs.permission_denied
- delete /tmp: vfs.permission_denied
- grant in its folder: ok
- search for its own text: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s2/mine.txt']
- grep for its own text: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s2/mine.txt']

### the system authority, the one exception

- ls /tmp: ok, 3 rows; paths beneath /tmp in the answer: ['/tmp/ann', '/tmp/bob', '/tmp/cy']
- read another's file: ok, 1 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt']
- search: ok, 6 rows; paths beneath /tmp in the answer: ['/tmp/ann/s1/out.txt', '/tmp/ann/s1/work/hidden-name-tmp-ann-s1.md', '/tmp/bob/t/b.txt', '/tmp/bob/t/work/hidden-name-tmp-bob-t.md', '/tmp/cy/u1/out.txt', '/tmp/cy/u1/work/hidden-name-tmp-cy-u1.md']
- after every walk, the files of the folders aimed at still stand: ok, 3 rows

## The run on Postgres 16

Section 1 is pure arithmetic and was not repeated. Sections 2 and 3 were, and every line was the same as on SQLite but four. In each of the four walks made through the prototype by a named caller, the line "search under the folder" answered `vfs.not_found, vfs.unavailable` where SQLite answered `vfs.not_found`. The second kind was not followed up. No row of the folder aimed at was returned on either engine.

The scratch database had no pgvector extension, and vfs refuses a Postgres database without one at first touch. The run therefore made the schema and installed the extension inside it (`CREATE SCHEMA probe_part_3`, then `CREATE EXTENSION vector SCHEMA probe_part_3`). `DROP SCHEMA probe_part_3 CASCADE` removed both after the run.

The lines of section 2 and the head of section 3, as printed on Postgres:

## 2 the set-up, on Postgres 16

- set-up through `/tmp/ann/s1`: write a file in the folder -> ok, 1 rows; mkdir -> ok, 1 rows; write beneath -> ok, 1 rows
- set-up through `/tmp/bob/t`: write a file in the folder -> ok, 1 rows; mkdir -> ok, 1 rows; write beneath -> ok, 1 rows
- set-up through `/tmp/cy/u1`: write a file in the folder -> ok, 1 rows; mkdir -> ok, 1 rows; write beneath -> ok, 1 rows
- set-up through `/tmp/ann/s2`: write -> ok, 1 rows
- dev as it is, `/tmp` at `none`: cy, who holds no grant, reads the file it wrote -> ok, 1 rows; zed reads it -> vfs.not_found
- as the system: write and delete `/tmp/ann/s1/gone.txt` -> ok, 1 rows, ok, 1 rows

## 3 every op, aimed at another session's folder, on Postgres 16

The kernel's table holds 28 ops; `cli` runs them, and `add_member` and `remove_member` name no path.

