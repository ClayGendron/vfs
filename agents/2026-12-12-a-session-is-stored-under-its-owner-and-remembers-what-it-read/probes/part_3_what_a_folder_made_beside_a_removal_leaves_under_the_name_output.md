# What a folder made beside a removal leaves under the name

What [the probe](part_3_what_a_folder_made_beside_a_removal_leaves_under_the_name.py) printed on 2026-12-13, run with `uv run --no-sync python <the file>`. It ended with exit status 0. It is a model: it sends no statement and imports nothing of `src/`. Each step stands for one statement or one transaction of part 3's decisions 12 and 15 and of part 2's decision 12, and is atomic. The walk visits every state that five calls on one name reach, with any `fs.session` call able to stop at any step as a process that dies.

What it showed, in four sentences. With a folder that carries its session's life, a folder made only into a path where no row stands, and a read of the name after the make, no state lets a handle of the new life reach a file written into a folder of another life, no handle of the new life is left without its folder, and no row of the old life is left in a final state unless a call died. Where a call died between its make and its read, rows of the old life are left in 610 final states, and in none of them had a call of the new life returned a handle. Without the life on the folder, a call of the new life returns a handle while the folder that stands is the old life's. Without the clean make, a call of the new life makes its folder over a file an old handle wrote and deleted, which the new session could restore; without the read after the make, a folder made after the ending stands at the end with no call dead.

## as decided: a folder carries its life, is made only into an empty path, and is read after

### the session of L0 stands with its folder

- states reached: 17716; final states: 1722
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 0
- of those, where a call of L1 had returned a handle: 0

### the row of L0 was just made and its folder is not yet made, so S makes it

- states reached: 37316; final states: 3496
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 610
- of those, where a call of L1 had returned a handle: 0

## no life on the folder: a call takes any folder that stands

### the session of L0 stands with its folder

- states reached: 10900; final states: 1104
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 168 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 0
- of those, where a call of L1 had returned a handle: 0
- the first path to a failure, each step named by the call and the step it ran: kept: S.open / R.close / S.folder / R.delete / R.purge / R.free / N.open / S.life

### the row of L0 was just made and its folder is not yet made, so S makes it

- states reached: 27576; final states: 2723
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 3568 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 439
- of those, where a call of L1 had returned a handle: 192
- the first path to a failure, each step named by the call and the step it ran: kept: S.open / S.folder / S.life / R.close / R.delete / R.purge / R.free / S.make / N.open / N.folder / N.life

## a folder made over the rows of an ended folder

### the session of L0 stands with its folder

- states reached: 17716; final states: 1722
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 0
- of those, where a call of L1 had returned a handle: 0

### the row of L0 was just made and its folder is not yet made, so S makes it

- states reached: 39140; final states: 3716
- reach, a file of another life beside a folder of L1: 1236 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 28
- the same, where a call died: 1026
- of those, where a call of L1 had returned a handle: 316
- the first path to a failure, each step named by the call and the step it ran: reach: S.open / S.folder / S.life / R.close / R.delete / R.purge / R.free / S.make / S.reread / N.open / W.write / S.end_mine / N.folder / N.life / N.make

## no read after the make

### the session of L0 stands with its folder

- states reached: 7348; final states: 843
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 0
- the same, where a call died: 0
- of those, where a call of L1 had returned a handle: 0

### the row of L0 was just made and its folder is not yet made, so S makes it

- states reached: 4654; final states: 658
- reach, a file of another life beside a folder of L1: 0 states
- kept, a handle of L1 returned and its folder not standing: 0 states
- ended, a row of L0 left in a final state where no call died: 2
- the same, where a call died: 115
- of those, where a call of L1 had returned a handle: 0
- the first path to a failure, each step named by the call and the step it ran: ended: S.open / S.folder / S.life / R.close / R.delete / R.purge / R.free / N.open / N.folder / N.life / Y.open / Y.folder / Y.life / W.write / S.make / N.make / Y.make

