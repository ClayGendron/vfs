# The Programs a Line Can Run

A line runs some programs that are not part of the shell, such as `jq`, `awk` and `sqlite3`. This page says which they are, what a program is handed, how it ends, and what it does with your files.

**A program is a file of `/bin`, as a tool and a shell word are.** Its name is a [Wasiverse word](glossary.md#wasiverse-word). Type the word in a line, or call `exec` of its path:

```python
asked = {"cwd": "/work", "authority": alice}
await fs.cli("cat names.txt | rev | sort | head -1", **asked)
await fs.exec("/bin/rev", ["names.txt"], **asked)
```

A program works on the files of the caller and on nothing else. Each file it opens, lists or saves is a verb of VFS called as that caller, so the access levels, the [policies](glossary.md#policy) and the [call log](glossary.md#call-log) hold for a program as they do for a line.

## The Words

A word is there when the host downloaded its program before the file system started ([Take VFS to Production](../how-to/take-vfs-to-production.md) says how). Otherwise the line answers `command not found` and 127, as it does for a word that is hidden from the caller.

| Program | Words |
|---|---|
| `awk` | `awk` |
| `jq` | `jq`, `jaq` |
| `perl` | `perl` |
| `python` | `python`, `python3` |
| `rg` | `rg`, `ripgrep` |
| `sqlite3` | `sqlite3` |
| `utils` | `base64`, `cmp`, `column`, `comm`, `df`, `diff`, `du`, `less`, `ln`, `md5sum`, `paste`, `readlink`, `realpath`, `rev`, `sha256sum`, `yes` |

`utils` itself is no word. It would run any of its 16 words from inside one run, where VFS judges nothing.

`ls /bin` lists the words you may see. `cat /bin/jq` prints the [manual](glossary.md#manual) of one, and so does `jq --help`: a `--help` that comes first is answered by VFS and starts no program. Every other option, `-h` among them, is the program's own.

The manuals are the ones wasiverse ships. Their examples name files under `/examples`, and their text names a page, `docs/programs.md`. Both are wasiverse's own, and no file system of VFS holds them.

## What a Program Is Handed

A program is handed its words, its input, a directory and its variables.

- **Words.** They arrive as they were given to `exec`. Nothing parses, expands or splits them again.
- **Input.** It is gathered whole before the program starts, up to 16 MiB. With more the program is not run, and the answer is 137.
- **The directory.** It is the line's, or `cwd` of `exec`. A directory that is not there is the program's own failure: it exits 125 and says so.
- **Variables.** They are the ones a shell word starts with. `HOME` is the caller's [home](glossary.md#home), or `/` for a caller with none. A variable whose name begins with `_PYTHON_` is refused as `vfs.invalid`.

It cannot reach a folder, a variable or a process of the host, or the network. It starts no other program.

**Name the folder of a `jq` module when the caller has no home.** `jq` looks for a module in `$HOME/.jq` when the script names no place. Without a home that is `/.jq`, a file that any caller who may write at `/` can fill. Give the import a `search` key, or pass `-L`.

### Pipes

**The output of a program is handed on when the program ends, and not before.** A program with no end of its own, such as `yes`, therefore runs until its budget is spent, whatever reads it. `yes | head -2` prints two lines and costs a whole budget.

**`rg` reads a pipe only where `-` is its path.** With no path it searches the working directory, even when something is piped to it. Write `cat log | rg x -`, or use `grep`.

A terminal shows standard output first and then standard error, because the two are kept apart while the program runs.

## Python

`python3` runs a Python script over your files, and `python` is the same program. This script reads two files beside it and writes a third:

```text
$ cd /work
$ cat report.py
import pandas as pd
from helpers import clean
sales = clean(pd.read_csv("sales.csv"))
totals = sales.groupby("region")["total"].sum()
totals.to_csv("out.csv")
$ python3 report.py
$ cat out.csv
region,total
east,1200.0
west,950.0
```

**numpy, pandas, scikit-learn, matplotlib and the rest of 90 packages are there and already loaded.** Every run starts from one image, which is the memory of a Python that has imported them all. Nothing can be installed: there is no `pip`.

**Nothing of one run reaches the next.** A name, a module or an open file ends with its run, whoever makes the next one. Keep what you need in a file.

### Naming the Code

| What you type | What runs | The folder it imports from |
|---|---|---|
| `python3 script.py` | the file, which needs no executable bit | the script's folder |
| `python3 folder`, `python3 file.zip` | the `__main__.py` in it | the folder or the zip itself |
| `python3 -c CODE`, `python3 -m MODULE` | the code, or the module | the directory the run starts in |
| `python3` or `python3 -`, with input | the program read from its input | the directory the run starts in |

**Nothing is imported from `/`.** A script stored at `/` finds no file beside it, and neither does `-c`, `-m` or a piped program started in `/`. `vfs sh` starts there, so change to a folder first. In any other folder `import helpers` finds `helpers.py`.

There is no prompt, because the input is gathered before the run.

**Python takes these flags and no other**: `-u`, `-B`, `-E`, `-s`, `-I`, `-V`, `--version` and `-X`, each a word of its own. Any other, such as `-O`, `-W`, `-S`, `-P`, `-q`, `-i`, `-h` or the joined `-Bu`, is "unknown option" and exit status 2. `-X dev` changes nothing. `-I` sets its flag and still imports from the folder. A flag that begins with `-Xhost` belongs to the program runner and is refused as `vfs.invalid`.

**Python cannot start in `/usr/local/lib` or beneath it**, where its own library is. The call is refused as `vfs.invalid`. A Python run cannot see your own files there either, so keep a script elsewhere.

### What a Script Can Import

A script imports from the packages in memory first, then from Python's own library, and last from the folder. `PYTHONPATH`, `PYTHONSTARTUP` and `HOME` add nothing.

- **A stored file never takes the place of a loaded package.** A `random.py`, `json.py` or `numpy.py` beside a script is never imported.
- **That holds for a folder and for a zip run as the script too.** Its own `numpy.py` is not imported, where Python elsewhere would take it. Give such a file another name.
- **A name that Python lacks is looked for in the folder, whoever asks for it.** `pandas.read_csv("s3://...")` asks for `fsspec`, which is not there, so a stored `fsspec.py` would run.
- **Stored code in a folder is read from its source.** Bytecode in `__pycache__` is never run, and none is written. A zip is read as Python reads one, its bytecode first.

**An imported file runs with your rights, whoever wrote it.** Anyone who may write in the folder you run from can put a file there that your script imports, and its code can then read and change whatever you may. Run Python in a folder that only you may write, such as your [home](glossary.md#home). A host can give each caller a folder of that kind.

### What a Script Leaves

**A plot writes one file, the one you save.** The fonts of matplotlib are in the image, so it makes no folder for them. Settings that a package reads as it is imported were read when the image was made, so a `matplotlibrc` of yours has no effect. Set `matplotlib.rcParams` in the script.

An error prints Python's own traceback. The paths in it are yours and those of Python's library.

A run has the memory the host gives a program, 512 MiB by default, and the image takes 237 MiB of it before the script begins. A script that needs more than what is left ends with a `MemoryError` or with status 137.

## How a Program Ends

`exec` answers a `Run`. **`success` is true for a program that ended by itself, whatever its exit status.** A line goes on after a program in every case below but one. A program in a line shares the line's deadline, so when it passes the line ends too, and what the program had written is not shown. Use `timeout` to stop a program sooner.

| Status | What happened | Kind |
|---|---|---|
| the program's own | it ended by itself | none |
| 2 | its words or variables were refused, and it did not run | `vfs.invalid` |
| 124 | the deadline passed, or passed before the program got its turn | `vfs.timeout` |
| 125 | it could not enter its directory | none |
| 126 | the caller may not run it, a policy denied it, or this process cannot run it | the refusal's own |
| 126 | the program's files have gone from the host | `vfs.unavailable.program` |
| 126 | the image Python starts from could not be made; the next run tries again | `vfs.unavailable` |
| 126 | VFS itself failed, and the host's log holds the cause | `vfs.internal` |
| 127 | there is no such word, or it is hidden from a named caller | `vfs.not_found` |
| 134 | the program crashed | none |
| 137 | a budget was spent, or its input was too long for it to run, and the error's data names the budget | `vfs.budget_exhausted` |

A program runs within the budgets of a line, which the host sets with `shell_budgets`. They are its instructions, its memory, its output, its verb calls and its time. What a program that `exec` ran had written when it was stopped is in the answer, and the reason is the last line of its standard error.

## Files

A program's path is the caller's path. A file is read as the program asks for it, a mebibyte at a time.

**A file is saved when the program closes it.** Until then what it wrote is held in memory, so one save is one new version. A program that is stopped leaves the files it had closed, and a file that was still open is as it was.

**A program never erases a change it did not see.** If another caller changed the file after the program read it, the save is refused with `ESTALE`, "Stale file handle", and the other text stays. The program, or whoever wrote it, should read the file again and save again.

**Read the warnings of a run that changed files.** `awk`, `perl` and `node` can exit 0 when a save was refused, and then the warning on the answer is the only sign of it. Each change that was refused is a warning, and so is each file that could not be read or listed. In two places a file that is merely absent leaves none, because programs look there at every start: in `/dev`, `/etc`, `/proc` and `/sys`, and at a name that begins with a dot, such as `~/.sqliterc`.

**A rewind puts a program's changes back.** In a [session](glossary.md#session), what a program wrote, made, renamed and removed belongs to the [turn](glossary.md#turn) that ran it, and goes with that turn.

**An edit in place leaves its old temporary file in the trash.** `perl -pi` writes a new file beside the old one and renames it, as any program does that saves by a rename. The new file has the access of the folder and not of the file, so a reader of the folder can find the text in the [trash](glossary.md#trash). Change a file that is closed to its folder's readers with `edit`, `write` or `>`, or keep it in a folder that is closed as it is.

VFS keeps no links, so `ln` fails with "Not supported". `df` prints figures of the sandbox and not of the store.

### What an Error Means to a Program

A program sees an error number and no more. The kind in the second column is what the same verb answers a caller of VFS.

| The program sees | The kinds |
|---|---|
| `ENOENT` | `vfs.not_found`, for a path that is absent and for one the caller holds nothing at |
| `EACCES` | `vfs.unauthenticated`, `vfs.permission_denied`, `vfs.permission_denied.policy` |
| `EISDIR`, `ENOTDIR` | `vfs.wrong_kind` |
| `EEXIST` | `vfs.exists` |
| `ENOTEMPTY` | `vfs.not_empty` |
| `ESTALE` | `vfs.conflict`, `vfs.conflict.changed`, and a file that went away or appeared since the program read it |
| `EROFS` | `vfs.read_only` |
| `EBUSY` | `vfs.busy` |
| `EXDEV` | `vfs.cross_mount` |
| `EINVAL` | `vfs.invalid` and its children |
| `ENAMETOOLONG` | `vfs.unaddressable`, and a path over 1,024 bytes or a name over 255 |
| `ENOTSUP` | `vfs.unsupported` |
| `ENOSYS` | `vfs.unrecognized` |
| `ETIMEDOUT` | `vfs.timeout` |
| `ECANCELED` | `vfs.cancelled` |
| `EFBIG` | none: files written and not yet closed passed the memory a run may hold |
| `EIO` | `vfs.unavailable`, `vfs.budget_exhausted`, `vfs.internal`, `vfs.replayed` and their children |

### Names a Program Cannot Open

Some names that a verb takes cannot be opened by a program, and it cannot start in a directory that has one in its path. They are a name with a colon or a backslash, a name that ends in a dot or a space, and a device name of Windows, such as `aux`. The program sees `EINVAL`.

`rg` over a folder that holds such a name prints an error for it, goes on, and exits 2. A program that stops at its first error stops there. `/bin` holds one, `:`, so `du /bin` exits 1 with no total. Use the verbs, or a word of the shell, for such a file.

A program cannot open `/dev/stdin`, `/dev/stdout` or `/dev/stderr` either, though `awk` writes to `/dev/stderr`. Write `-` where the program takes it. `rg` over `/` meets the three, and exits 2. `perl` cannot open `/dev/null` for writing, so use `>/dev/null` in the line.
