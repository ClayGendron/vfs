# The shell runs the rest of the program table

A draft, written on 2026-12-04 when `agents/2026-11-21-the-shell-runs-the-standing-program-table/spec.md` was cut to its first landing. It is not reviewed, and nothing is built.

## The outcome wanted

The programs of the table in `context/specifications/archive/167-the-shell-pipeline-core/spec.md` that landing 1 left out run in the shell: `date`, `whoami`, `hostname`, `uname`, `sleep`, `timeout`, `env` running a command, `stat`, `file`, `tree`, `rg` and `xargs`; and `ls -l` prints the columns the `ls` verb returns.

## Builds on

- Landing 1: `programs/pure.rs`, its option reader and its misuse convention, and `ls -l` printing the kind column.
- The `value` request (`Request::Value`), which the vfs host answers for `time` and `random` only and refuses as `unsupported` for any other name (`_value` in `src/vfs/shell/host.py`); the reference host does the same.
- `agents/2026-11-22-a-file-carries-its-executable-bit/spec.md`, a draft whose decision 4 puts `ls -l`'s columns where GNU puts them; not reviewed.
- [The spec for a builtin's own manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md), amended to its fourth review on 2026-12-09 and not built, which governs where the two meet. Its part A writes a stub manual for each of this spec's eleven names under its list `PENDING` (its decision 5), and its part B writes their texts from the option list each new program's file states in its docstring. This build adds no stub and no text, and edits no file under `crates/vfs-shell/src/manuals/`; each new program's module docstring states the options it serves.

## The problem

- Each program named above answers 127 at `bd9bc4d1`. `date`, `sleep` and `uname` alone are five of the 28 lines of the weighted sample that do not run.
- `ls -l` prints only each entry's kind, since the `List` reply carries `name` and `kind` and the vfs host drops every other column of the verb's rows.

## Decisions

### 1. Host values come only through the `value` request, from the vfs host, never from the real machine.

A line stays a function of its replies, and nothing may leak the server's host name, user, environment or clock beyond what the vfs host chooses to give. The vfs host gains these names: `user` (the principal the line was admitted as, `anonymous` for none), `hostname` (the constant `vfs`), `uname` (the constants `Linux`, `vfs`, and nothing else of the server); `time` stays. The reference host answers each with a fixed value.

### 2. What each program prints.

- `date`: from `time`, in UTC (`TZ=UTC` is the line's environment), GNU's default form `Thu Dec  4 10:00:00 UTC 2026`; `+FORMAT` with `%Y %m %d %H %M %S %s %F %T %a %b %e %j %Z %%`; `-u`; `-d @N`. When the host refuses `time`: `date: the clock is not available`, status 1.
- `whoami`: `user`. When refused: `whoami: cannot find name for user ID 1000`, GNU's text, status 1.
- `hostname`: `hostname`; refused: `localhost`.
- `uname` with `-s -n -r -m -o -a`: `Linux`, the host name, `vfs`, `x86_64`, `GNU/Linux`; refused values print `unknown`.

### 3. `sleep` ends at once, charging nothing, bounded by the line's deadline.

The tree has no waiting primitive: the machine runs in slices on a shared process pool (`run_line`'s docstring), and a real wait would hold a pool worker for its length. At about 20 verb calls a second at peak in the reference deployment, a worker held for a `sleep 5` stalls about 100 calls behind it, and a read never waits on anything but its own work. So `sleep N` validates its operand as GNU does (`invalid time interval ‘X’`, status 1) and returns 0 at once. The option not taken is a timer the host answers after N seconds without holding a worker; it is worth building only once a line can observe another writer's effect between two of its own calls.

### 4. `timeout DURATION COMMAND` runs the command under the line's own deadline.

The command runs as `env` runs one (decision 5); `timeout` exits 124 only when the line's deadline ends the command, which the line then reports as its own `timeout`.

### 5. `env NAME=VALUE... COMMAND` and `xargs` run a command the way the line runs one.

Each runs a builtin, a function or a library or host program by name, with the assignments exported to it. `xargs` serves `-n`, `-I`, `-0`, `-d`, `-r`, `-t`; each command it runs is bounded by the line's loop budget.

### 6. `stat`, `file` and `tree` print from `stat` and `ls`; `rg` is served as `grep -r` is.

`stat -c` with `%n %s %F`; `file` prints `directory`, `empty` or `ASCII text`/`data` from the first bytes; `tree -L -a -d`. `rg` maps to the host's served `grep -r` and hands back to the library otherwise.

### 7. `ls -l` prints every column the `ls` verb returns.

The `List` reply's `Entry` gains the size, `updated_at`, `owner_id` and `version` the verb's rows already carry, in the machine, the WebAssembly wire, the native binding and the vfs host's `_list`. The columns are placed where the executable-bit draft's decision 4 puts them once that draft is reviewed; until then, the roadmap's order `kind size_bytes updated_at owner_id version name`. `ls -l` still asks one `List` per directory and nothing per row.

## Tests

- A recorded corpus case for each form whose output is a function of the script (`timeout 5 true`, `env X=1 printenv X`, `xargs`, `stat -c %n`, `file`, `tree`, `rg`); `date`, `sleep`, `hostname`, `uname` and `ls -l` are pinned by Rust tests over the reference host's fixed values, since the corpus forbids them.
- A Python test that `whoami` prints the admitted principal and that no value names the server's user, host name or clock beyond `time`.
- A counted test that `ls -l` asks one `List` per directory.

## Scope

The crate's library, the `value` names of both hosts, the `List` wire in four places.

## Not checked

The cost of carrying four more columns per row in a listing of a directory of thousands of entries, against the line's memory budget.

## Choices to confirm

- The constants `hostname` and `uname` print (`vfs`, `Linux`).
- The column order of `ls -l`, with the executable-bit draft.

## One line

The rest of the program table runs from values the vfs host gives, `sleep` never holds a worker, and `ls -l` prints every column the verb returns.
