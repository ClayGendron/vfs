# What a folder made beside a removal leaves under the name

What [the probe](part_3_what_a_folder_made_beside_a_removal_leaves_under_the_name.py) printed on 2026-12-13, run with `uv run --no-sync python <the file>`, after it was amended to the order of decision 12 that answers the review's H1. It ended with exit status 0 in 54 seconds. It is a model: it sends no statement and imports nothing of `src/`. Each step stands for one statement or one transaction of part 3's decisions 12 and 15 and of part 2's decisions 5 and 12, and is atomic. The walk visits every state that five calls on one name reach, with any `fs.session` call able to stop at any step after its `open_session` as a process that dies. The order walked as decided: `open_session` answers the life `L`; the folder's life `F` is read; a folder of another life is ended by `F` only after `life_of`, read again, still answers `L`, and otherwise `open_session` and the steps run again; after a make `life_of` is read once more; the steps run at most twice.

What it showed, in five sentences. With the second read of the life before a folder of another life is ended, a folder that carries its session's life, a folder made only into a path where no row stands, and a read of the name after the make, no state lets a handle of the new life reach a file written into a folder of another life, no folder of the life that stands is ended wrongly (`kept` is 0), and no row of the old life is left in a final state unless a call died. Where a call died after its make and before its read after the make, rows of the old life are left in 1,732 and 1,267 final states, and in none of them had a call of the new life returned a handle. In the order as committed at `c4764840`, which takes the life from `open_session` and ends a folder of another life with no second read, a call that opened the old life ends the folder of the new one: 9,896 and 7,488 states, first by the path the review named. Without the life on the folder, a call of the new life returns a handle while the folder that stands is the old life's. Without the clean make, a call of the new life makes its folder over a file an old handle wrote and deleted, which the new session could restore; without the read after the make, a folder made after the ending stands at the end with no call dead.

## as decided: a folder carries its life, is made only into an empty path, and is read after

### the session of L0 stands with its folder

- states reached: 269285; final states: 22763
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 1732
- of those, where a call of L1 had returned a handle: 0

### the row of L0 was just made and its folder is not yet made, so S makes it

- states reached: 199344; final states: 17017
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 1267
- of those, where a call of L1 had returned a handle: 0

## as committed at c4764840: a folder of another life ended with no second read of the life

### the session of L0 stands with its folder

- states reached: 279961; final states: 24647
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 9896 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 2296
- of those, where a call of L1 had returned a handle: 549
- the first path to a failure, each step named by the call and the step it ran: kept: S.open / R.close / R.delete / R.purge / R.free / N.open / N.folder / N.make / S.folder / S.end_other / N.reread

### the row of L0 was just made and its folder is not yet made, so S makes it

- states reached: 209588; final states: 18617
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 7488 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 1731
- of those, where a call of L1 had returned a handle: 426
- the first path to a failure, each step named by the call and the step it ran: kept: S.open / R.close / R.delete / R.purge / R.free / N.open / N.folder / N.make / S.folder / S.end_other / N.reread

## no life on the folder: a call takes any folder that stands

### the session of L0 stands with its folder

- states reached: 53369; final states: 4778
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 5580 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 346
- of those, where a call of L1 had returned a handle: 192
- the first path to a failure, each step named by the call and the step it ran: kept: S.open / R.close / R.delete / R.purge / R.free / S.folder / S.make / N.open / N.folder

### the row of L0 was just made and its folder is not yet made, so S makes it

- states reached: 55148; final states: 5157
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 5984 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 247
- of those, where a call of L1 had returned a handle: 136
- the first path to a failure, each step named by the call and the step it ran: kept: S.open / R.close / R.delete / R.purge / R.free / S.folder / S.make / N.open / N.folder

## a folder made over the rows of an ended folder

### the session of L0 stands with its folder

- states reached: 201497; final states: 17362
- reach, a file of another life beside a folder of L1: 6744 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 100
- the same, where a call died: 4248
- of those, where a call of L1 had returned a handle: 2180
- the first path to a failure, each step named by the call and the step it ran: reach: S.open / R.close / R.delete / R.purge / R.free / S.folder / S.make / S.reread / N.open / W.write / S.end_mine / N.folder / N.make

### the row of L0 was just made and its folder is not yet made, so S makes it

- states reached: 150572; final states: 13095
- reach, a file of another life beside a folder of L1: 6744 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 80
- the same, where a call died: 3307
- of those, where a call of L1 had returned a handle: 1744
- the first path to a failure, each step named by the call and the step it ran: reach: S.open / R.close / R.delete / R.purge / R.free / S.folder / S.make / S.reread / N.open / W.write / S.end_mine / N.folder / N.make

## no read after the make

### the session of L0 stands with its folder

- states reached: 3407; final states: 493
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 3
- the same, where a call died: 124
- of those, where a call of L1 had returned a handle: 0
- the first path to a failure, each step named by the call and the step it ran: ended: S.open / R.close / R.delete / R.purge / R.free / S.folder / N.open / N.folder / Y.open / Y.folder / W.write / S.make / N.make / Y.make

### the row of L0 was just made and its folder is not yet made, so S makes it

- states reached: 2358; final states: 356
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 2
- the same, where a call died: 87
- of those, where a call of L1 had returned a handle: 0
- the first path to a failure, each step named by the call and the step it ran: ended: S.open / R.close / R.delete / R.purge / R.free / S.folder / N.open / N.folder / Y.open / Y.folder / W.write / S.make / N.make / Y.make
