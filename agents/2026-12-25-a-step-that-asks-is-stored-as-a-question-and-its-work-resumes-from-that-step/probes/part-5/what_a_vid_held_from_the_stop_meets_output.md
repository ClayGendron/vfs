# Output of `what_a_vid_held_from_the_stop_meets.py`

Run on 2026-12-25 at `609f1f52`, whose `src/` is that of `0b0dbfda`, with `uv run python`. The line that warns of a system default authority is left out.

```text
== sqlite
  a write of a file that moved: vfs.conflict: Conflict: the vid required is not the vid of what is stored
  an edit of a file that moved: vfs.conflict: Conflict: the vid required is not the vid of what is stored
  a delete of a file that moved: vfs.conflict: Conflict: the vid required is not the vid of what is stored
  a move of a file that moved: vfs.conflict: Conflict: the vid required is not the vid of what is stored
  a write where nothing was and something is: vfs.exists: Already exists
  an append where nothing was: vfs.invalid: Invalid: write takes append or if_absent, not both: an append to an absent path already creates it
  a batch with a directory's key: vfs.invalid: Invalid: each key of if_vids must be the path of a file in entries
  an edit of two, one never there: vfs.not_found: Not found
  a delete of two, one never there: vfs.not_found: Not found
  -- a folder
  its vid after a file in it changed is the same: True
  after a file two below was made: True
  after a file was made in it: False
  -- moves of one call
  a to b, then b to c, b not there: with the vids vfs.not_found: Not found; with none vfs.not_found: Not found
  a file out of a folder, then the folder: with the vids vfs.invalid: Invalid: inside another source this batch also moves; with none vfs.invalid: Invalid: inside another source this batch also moves
  a file into a folder, then the folder: with the vids vfs.conflict: Conflict: the vid required is not the vid of what is stored; with none done
  two files that share a folder: with the vids done; with none done
== postgres
  a write of a file that moved: vfs.conflict: Conflict: the vid required is not the vid of what is stored
  an edit of a file that moved: vfs.conflict: Conflict: the vid required is not the vid of what is stored
  a delete of a file that moved: vfs.conflict: Conflict: the vid required is not the vid of what is stored
  a move of a file that moved: vfs.conflict: Conflict: the vid required is not the vid of what is stored
  a write where nothing was and something is: vfs.exists: Already exists
  an append where nothing was: vfs.invalid: Invalid: write takes append or if_absent, not both: an append to an absent path already creates it
  a batch with a directory's key: vfs.invalid: Invalid: each key of if_vids must be the path of a file in entries
  an edit of two, one never there: vfs.not_found: Not found
  a delete of two, one never there: vfs.not_found: Not found
  -- a folder
  its vid after a file in it changed is the same: True
  after a file two below was made: True
  after a file was made in it: False
  -- moves of one call
  a to b, then b to c, b not there: with the vids vfs.not_found: Not found; with none vfs.not_found: Not found
  a file out of a folder, then the folder: with the vids vfs.invalid: Invalid: inside another source this batch also moves; with none vfs.invalid: Invalid: inside another source this batch also moves
  a file into a folder, then the folder: with the vids vfs.conflict: Conflict: the vid required is not the vid of what is stored; with none done
  two files that share a folder: with the vids done; with none done
```
