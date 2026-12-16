# Part 5: what a read and a change report on `dev`

Run on 2026-12-13 against `dev` at `63e83d8d`, by [the probe beside this page](part_5_what_a_read_and_a_change_report_on_dev.py), on a file system built in memory with no mount and no database server. Every call is a public verb of `AsyncVirtualFileSystem`, made as the system authority or as the principal `ann`. The lines of the last section were run by `run_line` through a router that notes each verb it is asked for and hands it on; the four lines "held to a vid" went through a router that adds `if_vid` to a change of one path, as a guard would. The rows put behind were put on a kernel store built in memory, through `put_behind`, `waiting_behind`, `discard_behind` and `drain`. Nothing here is a test.

## Which rows carry a vid

- **a whole read's row:** kind=file version=1 vid is 20 characters: True
- **a read with columns={'content'}:** kind=file version=1 same vid: True
- **a read with range=(0, 3):** version=1 same vid: True
- **a read with version=1 after a second write:** version=1, the live version is 2, same vid as the live row: False
- **stat:** 1 rows, with a vid: 1
- **ls:** 2 rows, with a vid: 2
- **tree:** 2 rows, with a vid: 2
- **glob:** 2 rows, with a vid: 2
- **grep:** 1 rows, with a vid: 1
- **a read of a path that holds nothing:** vfs.not_found at /notes/nothing.md (retryable=False, data keys=[])
- **a read of a file beneath a directory that is not there:** vfs.not_found at /absent (retryable=False, data keys=['vfs.target'])
- **a read of a directory:** vfs.wrong_kind at /notes (retryable=False, data keys=['kind'])
- **a read of two paths, one of which holds nothing:** 1 row, and vfs.not_found at /notes/nothing.md (retryable=False, data keys=[])

## What a precondition that is stale answers

- **a rival's write as ann, with no precondition:** ok, status updated
- **write with the vid shown before the rival's write:** vfs.conflict at /w/a.md (retryable=False, data keys=['version', 'vid'])
- **edit with it:** vfs.conflict at /w/a.md (retryable=False, data keys=['version', 'vid'])
- **delete with it:** vfs.conflict at /w/a.md (retryable=False, data keys=['version', 'vid'])
- **move with it:** vfs.conflict at /w/a.md (retryable=False, data keys=['version', 'vid'])
- **the rival's body afterwards:** 'a2\n'
- **move with replace=True and the vid the destination had before a rival's write:** vfs.conflict at /w/dest.md (retryable=False, data keys=['version', 'vid'])
- **copy with replace=True and the same stale vid:** vfs.conflict at /w/dest.md (retryable=False, data keys=['version', 'vid'])
- **write with the vid of a file a rival has deleted:** vfs.not_found at /w/a.md (retryable=False, data keys=['vfs.deleted_at', 'vfs.trash_path', 'vfs.trashed'])
- **edit with the vid of a file a rival has deleted:** vfs.not_found at /w/a.md (retryable=False, data keys=['vfs.deleted_at', 'vfs.trash_path', 'vfs.trashed'])
- **write with that vid after another file was made at the path:** vfs.conflict at /w/a.md (retryable=False, data keys=['version', 'vid'])
- **a batch write of three entries with if_vids for two, one stale:** vfs.conflict at /w/two.md (retryable=False, data keys=['version', 'vid']); rows written: 0
- **/w/one.md afterwards:** '1\n'
- **/w/three.md afterwards:** vfs.not_found at /w/three.md (retryable=False, data keys=[])

## What a change reports, and what moves a version

- **a write that makes a file:** status=created kind=file version=1 has a vid: True
- **the vid a write reports is the vid a read then shows:** True
- **an append to it:** status=updated version=2 a new vid: True
- **an append held to the vid from before the first append:** vfs.conflict at /c/log.md (retryable=False, data keys=['version', 'vid'])
- **an append to a path that holds nothing:** status=created version=1
- **a write of the body the file holds:** status=unchanged same vid: True
- **chmod that sets the bit:** status=updated version=2 a new vid: True
- **an edit:** status=updated version=3 has a vid: True
- **a directory's version before a child is made, after, and after the child is edited:** 2, 3, 3; the vid moved with the child made: True
- **a move of a file returns:** [('/c/moved.md', 'created', 4, False)]
- **a delete of a file returns:** [('/c/moved.md', 'deleted')]
- **a move of a directory returns:** [('/c/sub2', 'directory', 'created')]
- **a file beneath a moved directory keeps its vid at its new path:** True
- **a delete of a directory returns:** [('/c/sub2', 'directory', 'deleted')]

## A read of 10,000 paths, and 10,000 rows put behind

- **a read of 10,000 paths returns:** 10000 rows, 10000 with a vid, 10000 distinct vids
- **the buffer's bound and the rows of one flush:** 16384 and 1024
- **after one put of 10,000 rows, with no await:** 10000 wait, 0 dropped
- **waiting_behind by two keys, one of them put:** 1 row
- **a second put of one key:** 10000 wait, and the key's row holds the later vid: True
- **discard_behind of that key takes out:** 1 row
- **after drain:** 9999 rows written in 10 flushes, the largest of 1024 rows, 0 dropped
- **two puts of 10,000 rows of two sessions with no await between:** 6384 of the first wait, 10000 of the second, 3616 dropped

## The verbs a line asks of the router it is handed

- **`cat /sh/f.txt`:** exit 0; asked stat, read
- **`sed -i s/a/z/ /sh/f.txt`:** exit 0; asked stat, read, write
- **`echo one > /sh/g.txt; echo two >> /sh/g.txt; echo three > /sh/g.txt`:** exit 0; asked stat, stat, write, stat, write(append), stat, write
- **`[ -f /sh/f.txt ] && rm /sh/f.txt`:** exit 0; asked stat, stat, delete
- **`cp /sh/g.txt /sh/h.txt; mv /sh/h.txt /sh/i.txt`:** exit 0; asked stat, stat, stat, copy, stat, stat, stat, move
- **`ls /sh`:** exit 0; asked stat, ls
- **`grep -r three /sh`:** exit 0; asked stat, grep
- **`echo mine > /sh/k.txt` held to a vid the file has moved on from:** exit 1; success True; stderr 'bash: line 1: /sh/k.txt: Invalid argument\n'; errors kept [('vfs.conflict', 'warning', '/sh/k.txt')]
- **`sed -i s/rival/mine/ /sh/k.txt` held to a vid the file has moved on from:** exit 4; success True; stderr "sed: couldn't open file /sh/k.txt: Invalid argument\n"; errors kept [('vfs.conflict', 'warning', '/sh/k.txt')]
- **`mv /sh/k.txt /sh/l.txt` held to a vid the file has moved on from:** exit 1; success True; stderr "mv: cannot move '/sh/k.txt' to '/sh/l.txt': Invalid argument\n"; errors kept [('vfs.conflict', 'warning', '/sh/k.txt')]
- **`rm /sh/k.txt` held to a vid the file has moved on from:** exit 1; success True; stderr "rm: cannot remove '/sh/k.txt': Invalid argument\n"; errors kept [('vfs.conflict', 'warning', '/sh/k.txt')]
- **the file afterwards:** 'rival\n'
- **the host error a line is handed for vfs.conflict, and for a child of it:** invalid and invalid
