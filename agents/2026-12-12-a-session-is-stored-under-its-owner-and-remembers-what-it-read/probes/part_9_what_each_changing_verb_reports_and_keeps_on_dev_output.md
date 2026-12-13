# Part 9: what each changing verb reports and keeps on `dev`

Run on 2026-12-13 against `dev` at `63e83d8d`, by [the probe beside this page](part_9_what_each_changing_verb_reports_and_keeps_on_dev.py), on a file system in memory, every call as the system authority. Each "answers" line is the rows the verb returned, as path, status and version. Each "afterwards" line is the entry's version as `stat` shows it and the number of version rows `versions` lists.

## A file

- **a first write, with `parents=True`, answers:** 1 rows: `/w/a.md` created v1
- **afterwards:** `/w` directory at v1, no version rows, `versions` answers vfs.wrong_kind; `/w/a.md` file at v1, 1 version rows
- **a write over it answers:** 1 rows: `/w/a.md` updated v2
- **afterwards:** `/w` directory at v1, no version rows, `versions` answers vfs.wrong_kind; `/w/a.md` file at v2, 2 version rows
- **a write of the body it already holds answers:** 1 rows: `/w/a.md` unchanged v2
- **afterwards:** `/w/a.md` file at v2, 2 version rows
- **an edit answers:** 1 rows: `/w/a.md` updated v3
- **afterwards:** `/w/a.md` file at v3, 3 version rows
- **an append answers:** 1 rows: `/w/a.md` updated v4
- **afterwards:** `/w/a.md` file at v4, 4 version rows
- **a chmod that sets the bit answers:** 1 rows: `/w/a.md` updated v5
- **afterwards:** `/w/a.md` file at v5, 4 version rows
- **a chmod to the bit it already has answers:** 1 rows: `/w/a.md` unchanged v5
- **afterwards:** `/w/a.md` file at v5, 4 version rows
- **a move answers:** 1 rows: `/w/b.md` created v6
- **afterwards:** `/w` directory at v3, no version rows, `versions` answers vfs.wrong_kind; `/w/a.md` holds nothing; `/w/b.md` file at v6, 4 version rows
- **a copy answers:** 1 rows: `/w/c.md` created v1
- **afterwards:** `/w/b.md` file at v6, 4 version rows; `/w/c.md` file at v1, 1 version rows
- **after a write over the copy:** `/w/c.md` file at v2, 2 version rows
- **a copy over a file, `replace=True`, answers:** 1 rows: `/w/c.md` updated v3
- **afterwards:** `/w/b.md` file at v6, 4 version rows; `/w/c.md` file at v3, 3 version rows
- **a move over a file, `replace=True`, answers:** 1 rows: `/w/c.md` created v7
- **afterwards:** `/w/b.md` holds nothing; `/w/c.md` file at v7, 4 version rows
- **a delete answers:** 1 rows: `/w/c.md` deleted v7
- **afterwards:** `/w/c.md` holds nothing
- **a write at the path a delete left answers:** 1 rows: `/w/c.md` created v1
- **afterwards:** `/w/c.md` file at v1, 1 version rows
- **a delete of that file, then a restore of the newest deleted row there, answers:** 1 rows: `/w/c.md` deleted v1 | 1 rows: `/w/c.md` created v3
- **afterwards:** `/w/c.md` file at v3, 1 version rows

## A directory

- **a mkdir with `parents=True` answers:** 3 rows: `/d` created v1, `/d/e` created v1, `/d/e/f` created v1
- **afterwards:** `/d` directory at v1, no version rows, `versions` answers vfs.wrong_kind; `/d/e` directory at v1, no version rows, `versions` answers vfs.wrong_kind; `/d/e/f` directory at v1, no version rows, `versions` answers vfs.wrong_kind
- **after three files are written into it:** `/d/e` directory at v1, no version rows, `versions` answers vfs.wrong_kind; `/d/e/f` directory at v4, no version rows, `versions` answers vfs.wrong_kind; `/d/e/f/x.md` file at v1, 1 version rows
- **a move of the directory answers:** 1 rows: `/d/g` created v5
- **afterwards:** `/d` directory at v2, no version rows, `versions` answers vfs.wrong_kind; `/d/e` directory at v2, no version rows, `versions` answers vfs.wrong_kind; `/d/g` directory at v5, no version rows, `versions` answers vfs.wrong_kind; `/d/g/x.md` file at v1, 1 version rows
- **a copy of the directory answers:** 1 rows: `/d/h` created v1
- **afterwards:** `/d/h` directory at v1, no version rows, `versions` answers vfs.wrong_kind; `/d/h/x.md` file at v1, 1 version rows
- **a chmod of the directory answers:** refused: vfs.wrong_kind at /d/h
- **a delete of the directory answers:** 1 rows: `/d/g` deleted v5
- **afterwards:** `/d` directory at v4, no version rows, `versions` answers vfs.wrong_kind; `/d/g` holds nothing; `/d/g/x.md` holds nothing
- **a restore of it answers:** 1 rows: `/d/g` created v7
- **afterwards:** `/d/g` directory at v7, no version rows, `versions` answers vfs.wrong_kind; `/d/g/x.md` file at v1, 1 version rows
- **a destroy at the trash path of a deleted directory answers:** 4 rows: `/.vfs/trash/d/h` destroyed v2, `/.vfs/trash/d/h/x.md` destroyed v1, `/.vfs/trash/d/h/y.md` destroyed v1, `/.vfs/trash/d/h/z.md` destroyed v1

## An edge

- **before:** `/n/from.md` file at v1, 1 version rows; `/n/to.md` file at v1, 1 version rows
- **a mkedge answers:** 1 rows: `/n/from.md` created
- **afterwards:** `/n/from.md` file at v1, 1 version rows; `/n/to.md` file at v1, 1 version rows
- **the same mkedge again answers:** 1 rows: `/n/from.md` updated
- **an rmedge answers:** 1 rows: `/n/from.md` deleted
- **afterwards:** `/n/from.md` file at v1, 1 version rows; `/n/to.md` file at v1, 1 version rows
- **an rmedge of an edge that is not there answers:** 0 rows
