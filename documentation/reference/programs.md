# The Programs a Line Can Run

A line runs some programs that are not part of the shell, such as `jq`, `awk` and `sqlite3`. This page says which they are, what a program is handed, how it ends, and what it does with your files.

**A program is a file of `/bin`, as a tool and a shell word are.** Its name is a [Wasiverse word](glossary.md#wasiverse-word). Type the word in a line, or call `exec` of its path:

```python
asked = {"cwd": "/work", "authority": alice}
await fs.cli("cat names.txt | rev | sort | head -1", **asked)
await fs.exec("/bin/rev", ["names.txt"], **asked)
```

A program works on the files of the caller and on nothing else. Each file it opens, lists or saves is a verb of VFS called as that caller, so the access levels, the [policies](glossary.md#policy) and the [call log](glossary.md#call-log) hold for a program as they do for a line. When its caller asks, a program can also call some verbs by name, through [the door](#the-door).

## The Words

A word is there when the host downloaded its program before the file system started ([Take VFS to Production](../how-to/take-vfs-to-production.md) says how). Otherwise the line answers `command not found` and 127, as it does for a word that is hidden from the caller.

| Program | Words |
|---|---|
| `awk` | `awk` |
| `jq` | `jq`, `jaq` |
| `js` | `js`, `node`, `bun`, `qjs` |
| `perl` | `perl` |
| `python` | `python`, `python3` |
| `rg` | `rg`, `ripgrep` |
| `sqlite3` | `sqlite3` |
| `utils` | `base64`, `cmp`, `column`, `comm`, `df`, `diff`, `du`, `less`, `ln`, `md5sum`, `paste`, `readlink`, `realpath`, `rev`, `sha256sum`, `yes` |

`utils` itself is no word. It would run any of its 16 words from inside one run, where VFS judges nothing.

**A program that writes a stored SQLite database can erase another caller's save**, whether it is `sqlite3` or any other that opens one. After a save is refused, the next program to open the database, even to read it, can put the old bytes back, exit 0 and leave no warning. The bytes that were lost stay in the file's versions. [A Stored Database](#a-stored-database) has the two pragmas that prevent it.

`ls /bin` lists the words you may see. `cat /bin/jq` prints the [manual](glossary.md#manual) of one, and so does `jq --help`: a `--help` that comes first is answered by VFS and starts no program. Every other option, `-h` among them, is the program's own.

The manuals are the ones wasiverse ships. Their examples name files under `/examples`, and their text names a page, `docs/programs.md`. Both are wasiverse's own, and no file system of VFS holds them.

## A Script That Names Its Program

A stored script can name its program in its first line, as on Linux. Set its [executable bit](glossary.md#executable-bit) and run it by its path:

```text
$ cd /work
$ cat count.awk
#!/usr/bin/awk -f
{ n++ } END { print n }
$ chmod +x count.awk
$ ./count.awk three.txt
3
```

This runs `awk -f /work/count.awk three.txt`. The word is handed the option of the line, the full path of the script, and then the words of the caller. From Python it is `exec` of the script's path.

These first lines are the usual ones:

| Program | First line |
|---|---|
| `python` | `#!/usr/bin/env python3` |
| `js` | `#!/usr/bin/env node` |
| `perl` | `#!/usr/bin/perl -w` |
| `awk` | `#!/usr/bin/awk -f` |
| `jq` | `#!/usr/bin/jq -f` |

- **The name is the last part of the path.** `/bin/perl` and `/usr/local/bin/perl` name the same word, and no file at either path is looked for. Any word of the table above can be named. A name that is no such word, or that is hidden from a named caller, is a `bad interpreter`, and the status is 126.
- **One option, taken as one word.** `#!/usr/bin/python3 -u -B` hands Python the one word `-u -B`, which it refuses. Linux does the same.
- **`env` is taken with the name alone.** `#!/usr/bin/env -S awk -f` is refused with 126, and the answer says what to write instead.
- **At most 253 bytes after `#!`.** Linux cuts a longer line without saying so, and here it is refused.
- **Unix line ends.** A first line that ends in a carriage return is refused with 126. So is one that ends in any other blank that is no space or tab, such as the no-break space of a web page.

**The caller needs `read` at the script and at the word.** So to close a word is to close every script that names it. The answer is then a `bad interpreter` for a named caller to whom the word is hidden. It is `Permission denied` for one who may only list it, and for a caller with no name.

**A script runs with your rights, whoever wrote it.** Anyone who may write the file chooses what it does with them, so read a script of another caller before you run it.

**A policy on `ExecStep` is asked twice.** It sees the script first, and then `/bin/awk`, whose `args` are the option, the path of the script and the words of the caller. So write a rule about a program at the program's own entry, and it holds for scripts too. A policy that counts calls counts two.

**A script for `node` must be an ES module.** Name it `.mjs`, or use `import` and not `require`. A CommonJS file with a `#!` line is a `SyntaxError` ([Files and Modules](#files-and-modules)).

**A script over the `source_bytes` budget is run by typing the word.** The budget is 1 MiB by default, and `python3 big.py` has no such bound.

**Save a script without a byte-order mark.** `awk`, `jq` and `node` each fail on one at the start of a script. Perl and Python take it.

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

### Python and a Stored Database

**Warning: a script can erase another caller's save of a stored SQLite database, with status 0 and no warning, unless each script that writes it runs two pragmas first.** Run them on the connection before anything else, and hand that connection to pandas:

```python
db = sqlite3.connect("t.db")
db.execute("pragma journal_mode=memory")
db.execute("pragma cache_spill=off")
frame.to_sql("t", db, if_exists="append", index=False)
```

[A Stored Database](#a-stored-database) says what goes wrong without them, and what to do about a refused save and a journal that was left.

**To read a stored database, open it as one that does not change**: `sqlite3.connect("file:t.db?immutable=1", uri=True)`. That works in a folder you may only read, where a plain `connect` ends in "database is locked", and it writes nothing. It repairs nothing either. Where a `t.db-journal` stands beside the database, do first what [A Stored Database](#a-stored-database) says of it, or the read can show half of a change that was never finished.

**A script stopped in the middle of a transaction leaves a folder, `t.db.lock`, and every later script is told "database is locked".** When no script is using the database, remove it with `rmdir t.db.lock`. The `sqlite3` word does not look at that lock.

## How a Program Ends

`exec` answers a `Run`. **`success` is true for a program that ended by itself, whatever its exit status.** A line goes on after a program in every case below but two. A program in a line shares the line's deadline, so when it passes the line ends too, and what the program had written is not shown. A line ends too where what its programs print fills the line's own output budget. Use `timeout` to stop a program sooner.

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
| 137 | a budget was spent, and the error's data names it; or its words or its input were too long for it to run | `vfs.budget_exhausted` |

A program runs within the budgets of a line, which the host sets with `shell_budgets`. They are its instructions, its memory, its output, its verb calls and its time. What a program that `exec` ran had written when it was stopped is in the answer, and the reason is the last line of its standard error.

## Files

A program's path is the caller's path. A file is read as the program asks for it, a mebibyte at a time.

**A file is saved when the program closes it.** Until then what it wrote is held in memory, so one save is one new version. A program that is stopped leaves the files it had closed, and a file that was still open is as it was.

**A program never erases a change it did not see, but for a SQLite database.** If another caller changed the file after the program read it, the save is refused with `ESTALE`, "Stale file handle", and the other text stays. The program, or whoever wrote it, should read the file again and save again.

**A program that writes a stored SQLite database must run two pragmas first**, whether it is the word `sqlite3`, Python's `sqlite3` module, pandas or `bun:sqlite`. Without them the next program to open the database, even to read it, can erase another caller's save, exit 0 and leave no warning. [A Stored Database](#a-stored-database) has the two and the reason.

**Read the warnings of a run that changed files.** `awk`, `perl` and `node` can exit 0 when a save was refused, and then the warning on the answer is the only sign of it. `vfs sh` does not show that warning yet: it prints an error of the answer only where the line failed and wrote nothing to standard error. Call `cli` or `exec` from Python to read it. Each change that was refused is a warning, but for a file that could not be opened to write, which the program is told of. Each file that could not be read or listed is a warning too. In two places a file that is merely absent leaves none, because programs look there at every start: in `/dev`, `/etc`, `/proc` and `/sys`, and at a name that begins with a dot in the caller's home itself, such as `~/.sqliterc`.

**A rewind puts a program's changes back.** In a [session](glossary.md#session), what a program wrote, made, renamed and removed belongs to the [turn](glossary.md#turn) that ran it, and goes with that turn.

**An edit in place leaves its old temporary file in the trash.** `perl -pi` writes a new file beside the old one and renames it, as any program does that saves by a rename. The new file has the access of the folder and not of the file, so a reader of the folder can find the text in the [trash](glossary.md#trash). Change a file that is closed to its folder's readers with `edit`, `write` or `>`, or keep it in a folder that is closed as it is.

VFS keeps no links, so `ln` fails with "Not supported". `df` prints figures of the sandbox and not of the store.

### A Stored Database

**Warning: a program can erase or corrupt a stored SQLite database, with status 0 and no warning, unless it runs two pragmas first.** They are `pragma journal_mode=memory` and `pragma cache_spill=off`. Run both in every program that writes the database, before anything else:

| Program | How it runs them |
|---|---|
| `sqlite3` | Begin its statements with `pragma journal_mode=memory; pragma cache_spill=off;`. It prints `memory` as its first line of output. |
| `python3`, with pandas or without | Open the connection in the script and run them on it, as [Python and a Stored Database](#python-and-a-stored-database) shows. |
| `bun:sqlite` | Call `db.run("pragma journal_mode=memory")`, and then `db.run("pragma cache_spill=off")`. Make it two calls, since `run` runs the first statement of its text alone. |

The first keeps SQLite's journal off the disk. The second keeps a transaction that has not been committed out of the file. A transaction must then fit in the memory of the run.

Without the first, SQLite keeps a journal file beside the database, such as `t.db-journal`. When a save is refused because another caller saved first, that journal stays. The next program to open the database, even to read it, writes the old pages back over the other caller's save, or leaves a file that is no database. With the first and without the second, a program that ends inside a large transaction can store a database with half of the change in it, and nothing is left to put it right.

**A journal that already stands, such as `t.db-journal`, is one of two things.** After a run that ended with "disk I/O error" because another caller saved first, delete it before anyone opens the database: it would erase that caller's save. After a program that ended in the middle of a transaction, leave it: the next open uses it to repair the database, and without it the database is lost. If you do not know which, look at the versions of the database. Where the newest is another caller's save, delete the journal. Where it is the save of the program that left the journal, leave it. Either way the earlier text is still in the versions. The pragmas bind only the program that runs them, and do not disarm a journal that another program left.

**A refused save is the error "disk I/O error".** Repeat the change in a new run. A program that opens the database again inside the same run is told "attempt to write a readonly database" at its first try, and without the two pragmas a later try can erase the other caller's save. Each transaction saves a new version of the whole database, so use `:memory:` for scratch work.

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

## The Door

A program can call eight verbs of VFS by name, such as `search`, when its caller asks for it. This is the [door](glossary.md#door). Ask with `VFS_DOOR=1` in the variables of the run:

```text
$ cd /work
$ cat find.py
from host import tools
found = tools.search("quarterly budget", ext=["md"])
for row in found["rows"]:
    print(row["path"])
plan = tools.read(path="plan.md")["rows"][0]
text = plan["content"] + "done\n"
tools.write(path="plan.md", content=text, if_vid=plan["vid"])
$ VFS_DOOR=1 python3 find.py
/work/plan.md
/work/notes.md
```

From Python of your own, pass it to `exec` as `env={"VFS_DOOR": "1"}`. Only the value `1` opens the door. Without it a program that imports the tools fails, and says that the run has none.

**Every call is one verb, called as the caller of the run.** Your access levels, the [policies](glossary.md#policy) and the [session](glossary.md#session) hold for it as for a verb you call, and it has its own row in the [call log](glossary.md#call-log). A program cannot name another caller. `VFS_DOOR=1` is no permission: it adds no right, and guards only against accident.

`python3`, `node`, `bun` and `perl` can use the door, each under all its words. Any other program ignores the variable.

| Program | How it names the tools |
|---|---|
| `python` | `from host import tools` |
| `js` | `const { tools } = require("wasiverse:host")` |
| `perl` | `use Host::Tools` |

In Python an argument is given by place or by name. In JavaScript the arguments are one object, and in Perl they are pairs:

```text
$ cat find.js
const { tools } = require("wasiverse:host");
const found = tools.search({ query: "budget", limit: 2 });
for (const row of found.rows) console.log(row.path);
$ cat find.pl
use Host::Tools;
my $found = Host::Tools->search(query => "budget");
print "$_->{path}\n" for @{ $found->{rows} };
```

In Perl, send true as `!!1` and false as `!!0`, and add 0 to a number that was read from text.

### The Eight Tools

An argument in bold is required.

| Tool | Arguments |
|---|---|
| `search` | **`query`**, `limit`, `paths`, `globs`, `globs_not`, `ext`, `ext_not` |
| `glob` | **`pattern`**, `paths`, `kind`, `globs_not`, `ext`, `ext_not`, `case_mode`, `after`, `limit` |
| `grep` | **`pattern`**, `paths`, `globs`, `globs_not`, `ext`, `ext_not`, `case_mode`, `fixed_strings`, `word_regexp`, `invert_match`, `max_count`, `output_mode` |
| `stat` | `path`, `paths` |
| `read` | `path`, `paths`, `start`, `length` |
| `write` | `path`, `content`, `entries`, `if_vid`, `if_absent`, `append`, `parents` |
| `edit` | **`path`**, **`old`**, **`new`**, `replace_all` |
| `delete` | `path`, `paths`, `cascade`, `if_vid` |

Each argument means what it means to the verb of the same name. These are the differences:

- **A relative path is read from the directory the program runs in.** `search`, `glob` and `grep` look beneath that directory when `paths` is left out. Give `paths=["/"]` to look everywhere. An empty path is refused.
- **`write` takes `entries`**, an object from each path to its text, to write many files in one call.
- **`delete` leaves a folder that is not empty**, unless you give `cascade`.
- **`grep` names files, or counts their matches with `output_mode="count"`.** It answers no line. Read the files it names. **Its pattern must hold three plain characters in a row**, such as `TODO`, and in each alternative where it has them, as `TODO|FIXME` does. A pattern without them, such as `\d+`, is refused even on one file, and `allow_scan`, which the refusal names, is not offered here. Open the files and search them in the program.
- **Bytes and large writes go through files.** One request holds at most 1 MiB, so open a file and write it when the text is longer, or is not text.

### The Answer

**An answer is an object with `success`, `errors` and `rows`.** A call that was refused is such an answer too, with `success` false, and nothing is raised. So look at `success` after a `write`. A call of ten paths can answer nine rows beside one refusal. A change that was refused is also a warning on the answer of the run, and so is a refused read.

**A wrong argument is an exception.** So is an answer too large to hand over, and a fault inside VFS. Python raises `ToolError`, JavaScript throws `ToolError`, and Perl dies with an object. Each has a `kind`, such as `invalid_arguments`, `too_large` or `tool_error`.

**`read` hands over at most 4 MiB a call.** The row of a whole file has its `vid`, the version you read. Pass it to `write` as `if_vid`, and the write is refused if someone else changed the file since.

- **A longer file is read in parts, and is refused without `start` or `length`.** Each next `start` is the last row's `range_start` plus its `range_length`, because a part ends on a whole character.
- **Never write a part back as the file.** The rest of the file would be lost. The row of a part has no `vid`, to stop you.
- **Compare the rows with the paths you sent.** A call of many files stops at the first that does not fit in what is left of the 4 MiB. It and every later one have no row, and `success` can still be true. Ask again from the first that is missing.
- **A file of bytes has a row and no `content`.** Open it as a file.

**A program in Perl or JavaScript spends many instructions on a long answer.** By default a run has 20,000,000,000. Perl spends half of them on 1 MiB of ASCII text and all of them on 1 MiB of Cyrillic. `node` spends a quarter and 70%. Python spends 1% or less. In Perl, read a long file by opening it. In JavaScript, open it and keep it a `Buffer`, since making text of it costs as much as the door does. Reading in parts by `length` costs the same in all, so name one only where a part is enough.

### Bounds

| What | At most |
|---|---|
| the bodies of one `read`, and the file one `edit` leaves | 4 MiB |
| rows of one `glob`, which answers 1,000 when you name no `limit` | 10,000 |
| rows of one `search`, which answers 10 when you name no `limit` | 1,000 |
| `paths` or `entries` of one call | 10,000 |
| one request | 1 MiB |
| all requests of a run | 16 MiB |
| one answer, as JSON | 16 MiB |

**A call counts as one of the verb calls of the run, whatever its rows.** The call past the budget ends the run with 137, as a file call does.

**A call that answers `timeout` may have changed the file.** The run was at its deadline while the verb was at work. `stat` the file before you try again. Once `exec` has answered, no change of the run lands any more.

**The door does not see what a program has written to an open file.** Close the file first. If the door changes a file that the program holds open to write, the close is refused with `ESTALE` and the door's change stays.

## JavaScript

`node`, `bun`, `js` and `qjs` run one program, wasiverse's JavaScript program, on the engine QuickJS-ng. **It is not Node.js and it is not Bun.** It offers a part of what each offers, the same part under all four words, and `qjs` is not QuickJS's own command.

```text
$ cd /work
$ cat count.js
const fs = require("fs");
const rows = JSON.parse(fs.readFileSync(0, "utf8"));
console.log(rows.length);
$ echo '[1, 2]' | node count.js
2
```

`node --help` and `cat /bin/bun` print wasiverse's manuals. To close the program to a caller, close all four words ([Take VFS to Production](../how-to/take-vfs-to-production.md) has the table).

**No package can be installed.** There is no `npm` and no `bun install`, and `node_modules` is never searched. To use a library, store its files and import them by path. That works only for a library that needs nothing but the modules below.

### Modules and Names

- **Modules it has**: `assert`, `assert/strict`, `buffer`, `crypto`, `events`, `fs`, `fs/promises`, `os`, `path`, `process`, `querystring`, `url`, `util`, `zlib`, `bun:sqlite`, `bun:test`, `wasiverse:host`.
- **Modules it refuses**: `child_process`, `cluster`, `dgram`, `dns`, `http`, `https`, `net`, `tls`, `worker_threads`.
- **Names it lacks**: `setInterval`, `process.nextTick`, `process.stdin.on`, `fs.readFile`, `fs.createReadStream`, `fs.openSync`, `console.table`, `Intl`, `AbortController`, `import.meta.url`, `global`, `Buffer.prototype.readUInt32LE`.
- **Calls it refuses**: `fetch`, `Bun.serve`, `Bun.spawn`, `Bun.spawnSync`, `Bun.$`.
- **Two more differences**: `console.log` replaces no `%s`, and `crypto` has no SHA-1.
- **Options a write ignores**: `writeFileSync` and `writeFile` read no third argument, and `copyFileSync` reads none either. `{ flag: "a" }`, `{ flag: "wx" }` and `COPYFILE_EXCL` replace the file, with status 0 and no warning, and an encoding is not applied. Add to a file with `appendFileSync`, ask `existsSync` before you make one, and hand over `Buffer.from(text, "base64")` for encoded text.

A module that exists can lack some of Node's functions. The third list has the ones a Node user misses first, and it is not complete. `node:` before one of Node's names is optional. Any other name ends the run with "Cannot find module". The `Bun` object is a global under all four words, and there is no module named `bun`. `wasiverse:host` holds the tools of [the door](#the-door), and answers that the session has none when the caller did not ask for it.

### Files and Modules

**Write the whole name of a file you import, with its extension.** An import by its exact name makes 2 verb calls. An import with no extension makes 8, or 10 for a folder, and each is a row of the call log.

- **The order of names.** `./x` is the file named exactly `x`, then the one match among `x.ts`, `x.tsx`, `x.js`, `x.mjs`, `x.cjs` and `x.json`, then `index.ts` or `index.js` in the folder `x`. Two matches are refused. A `.jsx` file is found only by its whole name.
- **Where a name starts.** A path is read from the folder of the file that imports it. In `-e` code, and in a program read from standard input, it is read from the working directory.
- **The two module forms do not cross.** `import` reads any file but JSON as an ES module, and `require` reads any as CommonJS, whatever its extension. So an `import` of a file that sets `module.exports` fails, and so does a `require` of a file that uses `export`.
- **The form of the first file.** A name that ends `.mjs` is an ES module, and one that ends `.cjs` is CommonJS. Any other file is CommonJS where its text holds `require(`, `module.exports` or `exports.`, even in a comment, and no line that begins with `import` or `export`. `package.json` is not read.
- **Types.** They are read in a file that ends `.ts`, `.tsx` or `.jsx`, under all four words, and in `bun -e`, `bun -p` and a program that `bun` reads from standard input. A `.js` or `.mjs` file that holds types is a `SyntaxError`, under `bun` too, although its manual says otherwise.
- **A first line that begins with `#!`** runs in an ES module and is a `SyntaxError` in a CommonJS file. So [a script run by its first line](#a-script-that-names-its-program) must be an ES module.

**A save can be refused without an error in the program.** The program saves a file when it closes it, and it drops a refusal that comes then: `writeFileSync` returns, the run can exit 0, and the file is not saved. The warning on the answer is the only sign, so read the warnings. A file that changed before the program opened it to write is refused at the open, with the code `EIO`.

**A program that writes a stored database with `bun:sqlite` must run two pragmas first**, or it can erase another caller's save. [A Stored Database](#a-stored-database) has them.

An error's `code` is Node's for the common refusals, such as `ENOENT` and `EACCES`, and `EIO` for any it has no name for, `ESTALE` among them. The error for a package, or for a module that does not exist, has no `code`, so test its message.

### Input, Words and Ends

- **Standard input** is read whole, by `fs.readFileSync(0, "utf8")`.
- **Standard output** is written by `console.log` or `process.stdout.write`. No descriptor but 0 is known: `writeFileSync(1, text)` stores a file named `1`.
- **`process.argv`** holds the word and then its words as they were typed. The caller's own words begin at index 2 after a script, as in Node, and at index 3 after `-e CODE` and after `bun run FILE`.
- **The status** is 0, the number given to `process.exit` or set in `process.exitCode`, or 1 for an error nothing caught. The error's text goes to standard error. One thrown in an ES module file names no line.
- **`await` outside a function** works in an ES module, and in `-e` code only where a line begins with `import` or `export`. An `await` that nothing settles ends the run quietly with 0, and the code after it never runs. Node answers 13.
- **An allocation past the memory** ends the run with 1 and `InternalError: out of memory`, and the program cannot catch it.

### Sizes

**A run can read about 4 MiB of text within the default budget of instructions**, all its files and its input together. Turning bytes into text is slow in this program, and a run that reads more is stopped at its `fuel` budget. For a larger file there are two ways:

- Read the bytes, with no encoding named, and turn them into text in pieces of 8 KiB with `String.fromCharCode.apply`. This is right for ASCII text alone.
- Use another program, such as `python3`, `jq` or `awk`.

### Whose Code Runs

**An imported file runs with the rights of the caller who started the run, whoever wrote it.** Run code only in a folder where no one else holds `add` or more.

Write the exact name of each file you import. A caller who holds `add` on the folder cannot change your `x.js`, but can store a file named `x`, and `require("./x")` then runs theirs. `require("./x.js")` runs yours.

**`bun test` with no file named runs every test file below the working directory**, hidden folders and `node_modules` among them, whoever wrote it. A test file is one that ends `.test` or `.spec` before `.ts`, `.tsx`, `.js`, `.jsx` or `.mjs`. One that you can list and not read ends the run with 1 before any test runs. Name the files, or run it in a folder where no one else holds `add` or more.
