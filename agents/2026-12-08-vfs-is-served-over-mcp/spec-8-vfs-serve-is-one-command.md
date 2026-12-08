# `vfs serve` is one command: run in a folder with nothing else given it serves that folder over stdio, and given a database or a module it serves that over stdio or HTTP

A draft, written on 2026-12-08 and amended the same day to answer [its review](reviews/2026-12-08-spec-8-spec-review.md), whose first verdict was "Not yet". Nothing is built. It was checked against `dev` at `c6a16bb4`, in the checkout whose `HEAD` is `ada1fa6e`, which holds `dev` and this work folder. It is spec 8 of [the plan](plan.md), the last of eight: it owns the `vfs` console script, the two forms of `vfs serve` and every option, the order of work at start, what is printed and where, how progress is drawn, the exit codes, and whether the first request is answered before the read of the folder is done. It decides nothing the other seven own. It calls `serve` ([spec 1](spec-1-serve-answers-mcp-over-stdio-and-http-each-call-as-its-caller.md)), the verb tools' names ([spec 2](spec-2-the-verbs-are-served-as-tools-at-a-second-address.md)), the verifier ([spec 3](spec-3-the-token-verifier-takes-a-key-set-by-url-and-a-leeway.md)), `LocalStorage` and its pass ([spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md)), the watcher ([spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md)), the write to the disk through `LocalStorage` ([spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md)) and the config file ([spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md)), and quotes each shape by its owner's decision number. It rests on two probes run for it and kept with their output under [experiments/14-the-command](research/studies/experiments/14-the-command/): `a_parser.py`, the parser and its help, and `b_draw.py`, the progress lines drawn from scripted events. Two more were run for the amendment and are kept there: `c_amended.py`, the help with the amended `--tools` line on Python 3.13 and 3.14 with and without colour, and the check of decision 19 that tells a served folder's database by where it lies; and `d_divert/test_divert.py`, the diversion of decision 24 under `capfd`, with two workers and with none. A bare `a_parser.out`, `b_draw.out`, `c_amended.out` or `d_divert.out` below is a file in that folder.

## The outcome wanted

- A person runs `vfs serve` in a folder. Standard error shows the read of the folder as a bar, then one line that says what is served, as whom, and what everyone holds. A client that starts `vfs serve` itself gets the same work with plain lines in its log, and its first request is answered once every file is a row.
- A client is configured with `vfs serve`, `vfs serve --dir /home/ada/handbook`, the full path of `vfs`, or `uvx --from vfs-py vfs serve --dir /home/ada/handbook`, and each starts the same server.
- A host runs `vfs serve app:fs --transport http --public-url https://files.example.com --issuer https://login.example.com/ --jwks-url https://login.example.com/.well-known/jwks.json`, and the server answers `/mcp` and `/mcp/verbs` under a verifier built from the options, with each address its own audience.
- A setting that cannot work stops the command before it listens or reads its input, with one line that names the setting, and status 2. A second `vfs serve` in a folder already served stops at once, says which process holds the folder, and says what to do.
- Over stdio, standard output carries the protocol and nothing else, from the first byte to the last.

The target behaviour is [The MCP Server](../../documentation/reference/mcp-server.md) from its opening through "The `vfs serve` Command" and "Serving a Folder", including "Indexing Progress"; [the tutorial](../../documentation/tutorials/serve-a-folder-over-mcp.md) with every line of its sample output; [Connect an MCP Client](../../documentation/how-to/connect-an-mcp-client.md); and the command form of [Serve Many People over HTTP](../../documentation/how-to/serve-many-people-over-http.md), lines 112 to 126. Every line a page shows the command printing is decided here word for word, or is named under "What the docs must say" with the line that will be printed.

## Builds on

Every spec it calls is a unit of this plan, written as a draft, not reviewed for 4 to 7, and not built. The shapes relied on, each checked against its owner's text on 2026-12-08:

- **[Spec 1](spec-1-serve-answers-mcp-over-stdio-and-http-each-call-as-its-caller.md).** `serve(fs, *, transport, authority=None, token_verifier=None, allow_anonymous=False, tools=None, host="127.0.0.1", port=8000, public_url=None, authorization_servers=(), allowed_hosts=(), allowed_origins=())` (decision 7). It prints nothing, never closes `fs`, and returns at the end of input or a stop (decisions 7, 37, 39). It checks its arguments before it listens or reads, and each refusal is a `ValueError` whose message begins with the argument's name (decision 8). It binds the socket itself, so a bind that fails raises `OSError` before anything starts (decision 21). It logs on `vfs.mcp`: one start record after the bind, `serving transport=%s addresses=%s tools=%s admitted=%s`, whose four values are also attributes of the record, `transport` a string and `addresses`, `tools` and `admitted` tuples of escaped strings, with `admitted` carried by no other record of `vfs.mcp` (decision 34); and one INFO record a call, `call subjects=%s actor=%s client=%s tool=%s outcome=%s`, whose five values are also attributes of the record (decision 34). `stop_on_signals(stop) -> ContextManager[None]` in `src/vfs/mcp/server.py` installs one handler for SIGINT and SIGTERM on the main thread and puts the earlier ones back (decision 39). The caller over stdio is `local_mcp` unless an authority is given, and an authority whose actor is one of its subjects is served with `local_mcp` as its actor (decision 11). A token is held to the address it names, `<public URL>/mcp` or `<public URL>/mcp/verbs`, where `<public URL>` is `public_url` less one trailing `/`, or `http://` with `host` and `port` and an IPv6 host in brackets (decisions 14 and 22). The string is written by one public function, `served_address(path: str, *, host: str, port: int, public_url: str | None) -> str` in `src/vfs/mcp/http.py`, not in `vfs.mcp.__all__`, which checks nothing and raises nothing (decision 14). Without an authorization server the 401 names no metadata document (decision 23). `VERB_TOOLS` and `verbs_list(fs, names=None) -> ToolList | None` are in `src/vfs/mcp/verbs.py`, empty and `None` until spec 2 (decisions 16 and 18). Its Scope hands this spec the audiences the command's verifier holds.
- **[Spec 2](spec-2-the-verbs-are-served-as-tools-at-a-second-address.md).** `VERB_TOOLS` holds nineteen names (decision 1), and `verbs_list` answers `None` when the file system declares none of them (decision 3, by spec 1's decision 16).
- **[Spec 3](spec-3-the-token-verifier-takes-a-key-set-by-url-and-a-leeway.md).** `PyJWTVerifier(*, issuer, audience, jwks_url=None, jwks=None, public_key=None, leeway=60)`, with exactly one key source, `audience` one string or a collection, `public_key` the PEM as `bytes`, and every refusal a `ValueError` raised in the constructor whose message begins "a token verifier needs" and repeats no value (decisions 2 to 8).
- **[Spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md).** `LocalStorage(*, folder, exclude=(), ..., posture="read_write")`, to which spec 6 adds `write_files`, with no `owner_floor` keyword: a served folder is `LocalStorage(folder=folder, write_files=not read_only)` (decision 2). The constructor resolves the folder, makes `.vfs`, takes the folder's lock and makes `.vfs/tmp`, and raises `ValueError` or `FolderInUseError` with the messages of its table, undoing its own steps; `FolderInUseError` carries `folder: str` and `pid: int | None` (decision 4). `folder` is the resolved folder as `str`, and `close()` releases the lock (decision 5). `async scan(paths=None, *, index=True, progress=None) -> Scan` (decision 20). `ScanProgress(phase, first, files_total, files_done, new, changed, deleted, skipped)` with phases `count`, `compare`, `index`, `done`; the callback is called on the event loop once when each phase begins, once after each stride (at most once for every 10,000 files compared or 5,000 read), and once at the end; an exception it raises ends the pass; the index phase has one event and no count (decisions 32 and 33). `ScanReport(first, files, directories, new, changed, deleted, unchanged, skipped, indexed)` (decision 32). A cancelled pass keeps what landed and the next pass resumes (decision 29).
- **[Spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md).** `FolderWatcher(storage, *, on_config=None, poll=False, source=None, clock=None)`, exported from `vfs.storage.backends.local` (decision 8). `await watcher.start(*, progress=None) -> Scan` places the watches, runs the first whole pass with `index=True` and answers it; an exception out of the first pass, the progress callback's included, is raised after the watcher has stopped itself; "whether the server answers its first request before `start` returns is spec 8's choice: it awaits `start` or runs it as a task" (decision 9). `stop()` is prompt, may be called twice, ends a `start` in flight with `CancelledError`, and must be called before `storage.close()` (decisions 8 and 10). `state` is `polling` for any of four reasons, each logged once on `vfs.storage.backends.local.watch`, three of them at WARNING, each in the fixed words of decision 21's second table (decisions 11, 21, 22 and 27).
- **[Spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md).** Nothing is called; the storage is built with `write_files=not read_only` (decision 33), so a read-only start writes no file and leaves owed writes owed. Its verb overrides are inside `LocalStorage`, and every pass begins by settling the disk writes that are owed, so the start pass is the repair after a crash (decision 28). A write that meets a path being read in is refused at once with "it is being read in, so try again" (decision 23).
- **[Spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md).** The names of its decision 30: `FolderConfig(storage)`; `await config.load()`, which raises `ConfigError` before anything is written; `await config.finish(scan)`, which never raises an `Exception`; `config.reload` as the watcher's `on_config`; `FOLDER_DENY_OPS`; and `AsyncVirtualFileSystem(storage=storage, permissions="read" if read_only else "read_write", deny_ops=FOLDER_DENY_OPS)`. `ConfigError(VFSError, ValueError)` has a text safe to print, such as `.vfs/config.toml: it is not TOML, at line 3, column 14` (decision 10). A broken file at start stops the start, and "spec 8 turns it into the command's failure" (decision 22). `postures() -> Grants` on `DatabaseStorage` answers every everyone row in path order (decision 14). Decision 30 states the order at start this spec follows and allows serving before `finish`, with the floor `load` wrote in force until then; every `LocalStorage` has no owner floor (decision 31).

**Shapes the owners state for this spec.** Each was asked by this spec and is now in its owner's text; none is decided here.

1. **Spec 1, decision 34: the start record carries its four values as attributes**, `transport` a string and `addresses`, `tools` and `admitted` tuples of escaped strings. The command prints its own line in the record's place, at the moment the record is written, which over HTTP is after the bind (decision 27 here); it tells the record by the attribute `admitted`, which no other record of `vfs.mcp` carries.
2. **Spec 1, decision 14: the address string is one public function**, `served_address(path, *, host, port, public_url) -> str` in `src/vfs/mcp/http.py`, the string decision 14 compares an audience with. The command derives its audiences from it (decision 10 here), so the rule is written once.
3. **Spec 4, decision 4: `FolderInUseError` carries `folder: str` and `pid: int | None`** as attributes, beside its message. The command words its own two lines from them (decision 18 here) and reads no message.
4. **Spec 5, decision 21: the polling records have fixed words**, which decision 35 here quotes, so that the reference page can quote them.
5. **Spec 7, decision 30: the order at start**, which serves from the start of the index phase, before `finish` (decisions 15 and 16 here), with the floor `load` wrote in force until `finish` runs.

**Build order.** Specs 3, 1 and 4 land before the first cut of this spec. Spec 2, 5, 6 and 7 each add to it as they land (decision 36).

## Terms

- **The folder form.** `vfs serve` with neither `--db` nor `APP`. It serves a folder on the disk, over stdio.
- **The database form.** `vfs serve --db DATABASE` or `vfs serve APP`. It serves a file system as it stands, over stdio or HTTP.
- **The start pass.** The first whole pass of a folder at start: spec 5's `watcher.start`, or spec 4's `storage.scan` where no watcher is built.
- **A first read.** A start pass whose `first` is true: no record existed when it began (spec 4, decision 32). **A later start** is a start pass whose `first` is false.
- **Admission.** The moment `serve` is called, after which the server reads its input and answers.
- **The live line.** The one line on a terminal that is redrawn in place with a carriage return.
- **A refusal.** The command's answer to a setting that cannot work: argparse's usage and one line `vfs serve: error: ...` on standard error, and status 2.

## What the code does today

1. There is no console script. `pyproject.toml` has no `[project.scripts]` table (`pyproject.toml:13-46`), and no module of `src/vfs/` parses a command line.
2. The version is read from the installed distribution: `__version__ = version("vfs-py")` (`src/vfs/__init__.py:1`, `:67`).
3. Every module of `src/vfs/` has a rung on the layer ladder, or the lint fails with "has no rung: name it in LAYERS" (`tests/lint/test_code_shape.py:64-92`, `:202-205`). `vfs.mcp` is the highest rung below the root (`:90`). An import of the root `vfs` from any module below it points up the ladder (`:219-240`).
4. Only `deadline.py` and five renderers may name the monotonic clock (`tests/lint/test_code_shape.py:104-107`, `:733-737`). spec 5 reads time through the event loop for the same reason (its decision 12).
5. uvicorn imports an application named `module:attribute` with `importlib.import_module`, walks a dotted attribute, and words three refusals (`.venv/lib/python3.13/site-packages/uvicorn/importer.py:9-34`). Its `--app-dir` defaults to the empty string, the current folder, which it puts first on `sys.path` (`.venv/lib/python3.13/site-packages/uvicorn/main.py:387-391`, `:580-581`).
6. While the SDK serves stdio with no stream given, it points descriptor 1 at a copy of descriptor 2 and writes the protocol to a private duplicate, so a stray write by a handler or a child reaches standard error, and it puts descriptor 1 back on exit (`.venv/lib/python3.13/site-packages/mcp/server/stdio.py:162-180`, `:87-91`, `:106-134`). Spec 1's `serve` calls it with no output stream (its decision 37). Before `serve` is called nothing diverts descriptor 1.
7. Coverage is held at 100% and does not measure a child process (`pyproject.toml:183-195`). Spec 1's first review found that a line reached only in a child counts as never run ([its finding H1](reviews/2026-12-08-spec-1-spec-review.md)). The suite runs in parallel workers (`pyproject.toml:163`).
8. A `Principal` refuses an empty name, `*`, a `group:` prefix, and the reserved names `system` and `anon` under another kind (`src/vfs/authority.py:109-133`). A principal's name is at most 255 characters (`src/vfs/authority.py:79`).
9. `fs.grants(path)` answers the grants that decide access at a path, the everyone rows included (`src/vfs/base.py:2047-2056`). `grants` is not among the grant-writing verbs a served folder masks (`src/vfs/ops.py:107-110`).
10. `VirtualFileSystem` is a facade that runs its own event loop on its own thread (`src/vfs/sync.py:96`). An `AsyncVirtualFileSystem` owns its root storage and closes it (`src/vfs/base.py:259`).
11. `click` is installed with uvicorn and loaded by the serving stack ([a_import.out](research/studies/experiments/07-serve-front/a_import.out), the last two lines). No line of `pyproject.toml` names it.
12. `import vfs` loads 709 modules, and the serving stack 1,079, measured at 0.8 seconds and 1.4 to 1.6 seconds on one machine ([a_import.out](research/studies/experiments/07-serve-front/a_import.out)).

## The problem

1. **The pages promise a command and there is none.** The tutorial, the reference and two how-to pages begin with `vfs serve`. Seven specs build its parts and nothing joins them.
2. **A client gives a server it starts 30 seconds.** Claude Code, Codex and opencode each wait 30 seconds for a stdio server to start ([study 05](research/studies/05-how-clients-treat-a-server.md), section 4). A first read of 100,000 files took 102 seconds to write and 392 more to index (spec 4, Cost). A server that answers nothing until the index is built loses every client on a folder of more than a few thousand files.
3. **Over stdio, standard output is the protocol.** One stray byte there, from the command, a host's module or a library, is a broken message for the client. Before `serve` starts, nothing guards it (today 6).
4. **The read reports counts in steps, and the index pass reports none.** Progress arrives once a stride, up to 5,000 files read apart, and the index pass, four fifths of the measured time, sends one event and then nothing (spec 4, decisions 32 and 33). A display that drew a smooth bar or a rate over the index pass would draw figures nothing measured.
5. **One option, `--audience`, cannot serve two addresses.** The reference gives one `--audience NAME` (line 37), and spec 1's decision 14 holds a token to the one address its audience names. A command that serves `/mcp` and `/mcp/verbs` with one audience has no token that passes at the second.
6. **Two sessions of one client in one folder each start `vfs serve`.** Spec 4 refuses the second (its decision 8). The person sees a server that failed to start, and must be told why and what to do.
7. **Seven specs land in their own time.** The command calls all seven, and the plan leaves to this spec whether a first cut lands before the last of them.

## Decisions

### The console script and its module

1. **Decided 2026-12-08: the console script is `vfs`, declared in a new table `[project.scripts]` in `pyproject.toml` as `vfs = "vfs.console:main"`, placed after `dependencies` and before `[project.urls]`.** The name is the ruling "`vfs serve` is the one command". `uvx --from vfs-py vfs serve` runs it, since the script is named `vfs` and the distribution `vfs-py`. No `__main__` module is added to `vfs` or to `vfs.mcp`, so `python -m vfs` and `python -m vfs.mcp` do not run: the ruling says `python -m vfs.mcp` does not ship, and a second spelling of the one command would be a second thing for the pages to name.

2. **Decided 2026-12-08: the command lives in a new package, `src/vfs/console/`.** The name is not `cli`, which is the verb `fs.cli` and the one tool served. It is not `command`, which is the `cli` tool's wire argument (spec 1, decision 25). It is not `__main__`, by decision 1. "Console" is the packaging word for a script entry point. The modules:

   | Module | Holds |
   |---|---|
   | `__init__.py` | the export, `main` |
   | `entry.py` | `main(argv: Sequence[str] \| None = None) -> int`, the run of the event loop, and the table from each failure to its status (decision 34) |
   | `options.py` | the parser and its help (decisions 6 to 9), `ServeOptions`, the frozen dataclass of what was parsed, `check_options(options) -> str \| None`, and `audiences_for(...)` (decision 10) |
   | `folder.py` | `serve_folder(options, output) -> int`, the folder form's start (decisions 13 to 18) |
   | `database.py` | `serve_database(options, output) -> int`, `open_database(target)`, `import_app(target, folder)` and `build_verifier(options, audiences)` (decisions 19 to 23) |
   | `output.py` | `Output`, the one writer of standard error and its live line; `Terminal`, what the stream is; `divert_standard_output()`; and every line's words (decisions 24 to 26 and 29) |
   | `progress.py` | `ProgressView`, which turns progress events and ticks into lines (decisions 30 to 33) |
   | `logs.py` | `ConsoleHandler` and `install_logging(output) -> Callable[[], None]` (decision 28) |

   `tests/lint/test_code_shape.py` gains the rung `("vfs.console",)` between `("vfs.mcp",)` and `("vfs",)`, in the landing that adds the package, as the lint asks (today 3).

3. **Decided 2026-12-08: every module of the package imports at its top, `vfs/__init__.py` does not import the package, and the package imports no name from the root `vfs`.** So `import vfs` still loads no serving module, which is spec 1's decision 5, and the command loads everything it can call at once. The console script loads `vfs.console` by its own name, which runs `vfs/__init__.py` first, as importing any submodule does. The package imports `serve` and `stop_on_signals` from `vfs.mcp` and `vfs.mcp.server`, `served_address` from `vfs.mcp.http`, `VERB_TOOLS` and `verbs_list` from `vfs.mcp.verbs`, `PyJWTVerifier` from `vfs.mcp`, the folder's names from `vfs.storage.backends.local`, `STATE_DIRECTORY` and `LOCK_NAME` from `vfs.storage.backends.local.layout`, `GRANT_WRITE_OPS` from `vfs.ops` in cut A, `make_url` from `sqlalchemy.engine`, and the rest from the submodules that define them: `vfs.base`, `vfs.sync`, `vfs.authority`, `vfs.exceptions`, `vfs.results`, `vfs.storage.backends`. The version is `importlib.metadata.version("vfs-py")`, read as the root reads it (today 2), because the root sits above the package on the ladder. The one import that is not a statement at the top of a file is the host's own module named by `APP`, which no import statement can name (decision 20). What it costs: `vfs --version` and `vfs serve --help` load the serving stack, 1,079 modules, about 1.5 seconds on the machine of today 12. A split that kept the parser in a module of its own and imported the rest later would need a function-local or dynamic import of vfs's own modules, which AGENTS.md forbids. The time is paid once a start, and a start's own work is longer.

4. **Decided 2026-12-08: the parser is the standard library's `argparse`.** It holds both forms, a positional `APP` and `--db` in one mutually exclusive group, repeated options, and its own refusals with status 2. Run: [a_parser.out](research/studies/experiments/14-the-command/a_parser.out), at Python 3.13.18. `click` is installed through uvicorn (today 11) and is not used: vfs would have to declare it to rely on it, and nothing here needs more than `argparse` gives. `argparse` is built with `allow_abbrev=False` on both parsers, so `--pub` is refused and not read as `--public-url`; an abbreviation that worked would be a spelling the pages never name and a later option could break (`a_parser.out`, `$ vfs serve --pub`).

5. **Decided 2026-12-08: `main(argv=None) -> int` is the one entry, and the script calls `sys.exit(main())`.** With `argv=None` it reads `sys.argv[1:]`. It returns the status of decision 34 and never raises: it catches the `SystemExit` that `argparse` raises and returns its code, and it catches every other `Exception`, writes `vfs: internal error: {type name}: {message}` and the traceback to standard error, and returns 1. Tests call `main([...])` in process with an argument list, so every line of the package is reached by a test the coverage gate counts (today 7). A `KeyboardInterrupt` raised before the signal handlers are installed, during the import of the modules, is not caught: it ends the process as Python ends it.

6. **Decided 2026-12-08: the top level has one command, and its texts are these.** Help and the version go to standard output with status 0, since nothing serves while they print. Run: `a_parser.out`, at `COLUMNS=80`.
   - `vfs` alone writes to standard error `usage: vfs [-h] [--version] COMMAND ...` and `vfs: error: the following arguments are required: COMMAND`, and returns 2.
   - `vfs --version` writes `vfs 0.0.22`, the installed version, and returns 0.
   - `vfs --help` writes the usage, the line `Serve files to AI agents over the Model Context Protocol.`, and the one command, `serve     serve a folder, a database or a file system your code builds`.
   - `vfs serve --help` writes the text of decision 7 and the options of decision 9, as printed in `c_amended.out`, section 1, 78 characters at the widest; it is `a_parser.out`'s text under `$ vfs serve --help` but for the `--tools` line. The test holds the text exactly with `COLUMNS=80` and `NO_COLOR=1` in the environment, since `argparse` wraps to the terminal's width and, from Python 3.14, colours its output when the environment asks. Run: on 3.14 with `FORCE_COLOR=1` the help carries 86 escape sequences and another hash; with `NO_COLOR=1` beside it the text is byte for byte that of 3.13 (`c_amended.out`, the second and third runs).

### The options

7. **Decided 2026-12-08: the usage and the description are written out, not generated.** `argparse` would generate one line of every option, which cannot show that the two forms take different options. The usage, every line under 80 columns (`a_parser.out`):

   ```text
   usage: vfs serve [--dir FOLDER] [--read-only] [--poll] [--tools cli|verbs]
                    [--as NAME]
          vfs serve (--db DATABASE | APP) [--transport stdio|http] [--as NAME]
                    [--anonymous] [--tools cli|verbs] [--host HOST] [--port PORT]
                    [--public-url URL] [--issuer URL] [--audience URL]
                    [--jwks-url URL] [--public-key FILE]
                    [--authorization-server URL] [--allow-host HOST]
                    [--allow-origin ORIGIN]
   ```

   The description: "Serve files to an MCP client. With no --db and no APP, serve the folder the command is run in, or the one --dir names, over stdio: the folder is read into .vfs/storage.db beside it and kept in step with the disk. With --db or APP, serve a database or a file system your code builds, over stdio or HTTP." The options stand in four groups, titled `a folder`, `a database or a file system your code builds`, `both forms` and `http`, with the help strings of decision 9.

8. **Decided 2026-12-08: the form is the folder form when neither `--db` nor `APP` is given, and the database form otherwise; an option of one form given in the other is refused.** `--db` and `APP` together are refused by `argparse` itself: `argument APP: not allowed with argument --db` (`a_parser.out`). The checks of decision 9 run after `argparse`, in the order of its table, and the first that fails is the refusal. None of them reads the disk but `--dir`, `--db` and `--public-key`: `--dir` a single `stat`, `--public-key` a single read, and `--db` the `stat` of the file and the check of decision 19, a `realpath` and one `stat` of `lock`.

9. **Decided 2026-12-08: the options are these, with these defaults and these refusals.** Each refusal is the usage and `vfs serve: error: argument {option}: {words}`, and status 2. A single-valued option given twice keeps its last value, as `argparse` does; the four options that take more than one value collect each.

   | Option | Form | Default | Help string | Refused when, with the words after `argument {option}: ` |
   |---|---|---|---|---|
   | `--dir FOLDER` | folder | the current folder | the folder to serve (default: the current folder) | not a directory: `{FOLDER} is not a folder`. With the database form: `it names a folder to serve, and --db or APP was given` |
   | `--read-only` | folder | off | refuse every change, whatever .vfs/config.toml says | with the database form, the same words as `--dir` |
   | `--poll` | folder | off | compare the folder on a timer instead of watching it | with the database form, the same words; before spec 5 lands the option does not exist (decision 36) |
   | `--db DATABASE` | database | none | a SQLite file, or a database URL such as postgresql+asyncpg://... | decision 19 |
   | `APP` | database | none | module:name, an AsyncVirtualFileSystem or a function that returns one | decision 20 |
   | `--transport stdio\|http` | database | `stdio` | (default: stdio) | `http` in the folder form: `a folder is served over stdio; to serve many people over http, serve a database with --db or APP`. `stdio` is admitted in either form |
   | `--anonymous` | database, http | off | over http, admit a request that carries no token | over stdio: `it is for --transport http` |
   | `--tools cli\|verbs` | both, stdio | `cli` over stdio; over HTTP every list the file system offers (decision 10). The parsed default is `None`, so a given value is told from a left-out one (`c_amended.out`, section 2) | over stdio, the tool list served (default: cli); http serves both | `verbs` while `VERB_TOOLS` is empty, which is until spec 2 lands: `this version serves no verb tools`. Over HTTP, any value: `over http both tool lists are served, each at its own address; leave --tools out`, checked before decision 10's checks |
   | `--as NAME` | both, stdio | `local_mcp` | over stdio, the caller every call is made for (default: local_mcp) | over HTTP: `over http each request's token names its caller`. A name a principal cannot carry: `{NAME} cannot name a caller: {reason}`, where `reason` is the `ValueError`'s message from `Principal`, or `it is longer than 255 characters` |
   | `--host HOST` | http | `127.0.0.1` | the address to listen on (default: 127.0.0.1) | over stdio, when given: `it is for --transport http`. Its value is `serve`'s to check (decision 12) |
   | `--port PORT` | http | `8000` | the port to listen on (default: 8000) | not an integer: argparse's `invalid int value`. Over stdio, when given: as `--host`. Its range is `serve`'s to check |
   | `--public-url URL` | http | none, so `http://HOST:PORT` | the URL clients reach the server by (default: http://HOST:PORT) | over stdio: as `--host`. Its form is `serve`'s to check |
   | `--issuer URL` | http | none | the issuer whose tokens are accepted | over stdio, in either form: as `--host`, checked before decision 10's checks. Over HTTP: decision 10 |
   | `--audience URL`, repeatable | http | derived (decision 10) | an address a token may be for; repeat for more (default: the address of each tool list served) | over stdio, in either form: as `--host`, checked before decision 10's checks. Over HTTP: decision 10 |
   | `--jwks-url URL` | http | none | where the issuer publishes its signing keys | over stdio, in either form: as `--host`, checked before decision 10's checks. Over HTTP: decision 10 |
   | `--public-key FILE` | http | none | a file holding the issuer's one signing key as PEM | over stdio, in either form: as `--host`, checked before decision 10's checks. Over HTTP: decision 10 |
   | `--authorization-server URL`, repeatable | http | the issuer, when a verifier is built | where a client signs in; repeat for more (default: the issuer) | over stdio, in either form: as `--host`, checked before decision 10's checks. Over HTTP: decision 10 |
   | `--allow-host HOST`, repeatable | http | none | a further Host header value to accept | over stdio: as `--host` |
   | `--allow-origin ORIGIN`, repeatable | http | none | a further Origin header value to accept | over stdio: as `--host` |

   "Over stdio, when given" is read from the parsed value against the default: `--host 127.0.0.1` and `--port 8000` over stdio cannot be told from the defaults and pass, and serve ignores them over stdio (spec 1, decision 8). Two options are not built: `--schema`, since a URL names a database and a host whose tables live in a schema builds `PostgresStorage(schema=...)` in an `APP`; and `--leeway`, since spec 3's 60 seconds is the ruled default. Each is additive (Choices to confirm, 14).

10. **Decided 2026-12-08: the command builds a verifier when any of `--issuer`, `--audience`, `--jwks-url` and `--public-key` is given, and its audiences are the addresses served unless `--audience` names them.** The checks, in order, each a refusal of decision 9:
    - `--jwks-url` and `--public-key` together: `argument --public-key: give --jwks-url or --public-key, not both`.
    - Any of the four without `--issuer`: `argument {option}: give --issuer beside it`.
    - `--issuer` with neither key option: `argument --issuer: give --jwks-url or --public-key beside it`.
    - Over HTTP with no verifier option and no `--anonymous`: `argument --issuer: over http, give --issuer with --jwks-url or --public-key, or --anonymous to admit callers with no token`.
    - `--authorization-server` with no verifier: `argument --authorization-server: it sends a client to sign in for a token, and no --issuer is given to prove one`.
    - `--public-key` that cannot be read: `argument --public-key: cannot read {FILE}: {strerror}`. One larger than `MAX_PUBLIC_KEY_BYTES = 65_536`: `argument --public-key: {FILE} is larger than 65,536 bytes, and one PEM key is a few thousand`. The file is read once, whole, as bytes, and handed to the verifier as `public_key`.

    **The lists over HTTP.** Over HTTP both lists are served, each at its own address, as the reference's `--tools` row says (line 53): `--tools` chooses the list over stdio alone, and given with `--transport http` it is refused with status 2 (decision 9). The command passes `tools=None` to `serve`, which serves each of the two lists that holds a tool (spec 1, decision 18). So the lists served are `cli`, always, and `verbs` when `verbs_list(fs)` is not `None`: until spec 2 lands, and for a file system that offers no verb tool, `/mcp` alone. A host that wants one list over HTTP calls `serve(fs, transport="http", tools="cli")` from Python. Reason for refusing over honouring: the page says the option does nothing over HTTP, and an option that is accepted and does nothing would let a person believe a list is withheld that is served. Reason for the page's side over narrowing: nothing in this spec needs one list over HTTP, and the narrowing is additive later (Choices to confirm, 18).

    **The audiences.** The address of each list served is `served_address(path, host=..., port=..., public_url=...)` for `/mcp` and `/mcp/verbs` (spec 1, decision 14). With no `--audience`, the verifier's audiences are those addresses, one `served_address` for each list served, in that order: two once spec 2 lands and the file system offers a verb tool, one otherwise. With `--audience` given, each value must be one of those addresses, and each address must be among the values, or it is refused:
    - `argument --audience: {value} is not the address of a tool list served here; the addresses are {a} and {b}` (or `the address is {a}` for one list).
    - `argument --audience: no audience is {b}, the address of the verb tools; give it too, or leave --audience out` (or `the address of the cli tool` for `/mcp`).

    Reason: spec 1's decision 14 refuses at an address every token whose `aud` is not that address, so an audience that is no address admits nothing the server will serve, and an address with no audience admits nothing at all. The command knows both sets at start, which `serve` cannot (spec 1, decision 14, "What the server needs from whoever builds the verifier"), so it refuses either mistake before it listens. The default makes the common start need no `--audience`. With a wildcard `--host` and no `--public-url`, `served_address` writes an address such as `http://0.0.0.0:8000/mcp`, which checks nothing (spec 1, decision 14), and the verifier is built with it; `serve` then refuses the host before it listens (spec 1, decision 8), and decision 12 writes that refusal as `argument --host: ...` with status 2. The order is harmless, since no request is ever answered under that verifier, so the command does not check the host a second time. The how-to's command, which gives one audience and serves both lists once spec 2 lands, is refused by this rule; its corrected form is under "What the docs must say", item 13. The other side, serving only the lists whose addresses an `--audience` names, is under Choices to confirm, 2.

    **The verifier.** `PyJWTVerifier(issuer=..., audience=tuple(audiences), jwks_url=... or None, public_key=... or None)`, with spec 3's default leeway. A `ValueError` from its constructor is a refusal whose words are the verifier's own message, which names the setting and repeats no value (spec 3, decision 8): `vfs serve: error: a token verifier needs an https jwks_url of at most 2048 characters, ...`. `authorization_servers` is the `--authorization-server` values, or `(issuer,)` when none is given, so that a 401 names the metadata document by default (spec 1, decision 23).

11. **Decided 2026-12-08: `--as NAME` becomes `Authority.of(Principal(NAME))`, a subject of kind `user`, and `--as local_mcp` is the same as leaving it out.** `serve` then records `local_mcp` as the actor (spec 1, decision 11). The special case keeps `--as local_mcp` from making a user named `local_mcp` beside the service of that name. No option names another kind: a host that needs one builds the authority in an `APP` and serves it from Python.

12. **Decided 2026-12-08: the command checks what its options alone decide, and `serve` checks its own arguments; a `ValueError` from `serve` before its start record is a refusal that names the option.** Spec 1's messages begin with the argument's name (its decision 8). The command maps the first word to the option and writes `vfs serve: error: argument {option}: {serve's message}`, with status 2: `transport` to `--transport`, `authority` to `--as`, `token_verifier` and `allow_anonymous` to `--issuer`, `tools` to `--tools`, `host` to `--host`, `port` to `--port`, `public_url` to `--public-url`, `authorization_servers` to `--authorization-server`, `allowed_hosts` to `--allow-host`, `allowed_origins` to `--allow-origin`, and `fs` to `APP`, or to `--db` when `--db` was given. A message whose first word is none of these is written without the `argument` part. So a rule of `serve`, such as a wildcard `--host` with no `--public-url`, is written once, in `serve`, and reaches the person in the command's words. A `ValueError` after the start record is not a refusal and is decision 34's internal error.

### The folder form

13. **Decided 2026-12-08: the folder is `--dir`, or the current folder, and the current folder is refused when it is the home folder or the root of the disk.** `--dir` is taken as given, relative to the current folder, and `LocalStorage` resolves it (spec 4, decision 4). With no `--dir`, a current folder that equals `os.path.realpath(os.path.expanduser("~"))` is refused with `vfs serve: error: the current folder is your home folder, {path}; name the folder to serve with --dir, and --dir {path} serves all of it`, and one whose `os.path.dirname` is itself, the root, with `vfs serve: error: the current folder is the root of the disk; name the folder to serve with --dir`. A current folder that no longer exists is refused with `vfs serve: error: the current folder no longer exists; name the folder to serve with --dir`. Reason: a client that starts its servers in a folder of its own, as a desktop application does, starts them in the home folder or the root ([Connect an MCP Client](../../documentation/how-to/connect-an-mcp-client.md), line 17), and the command would then read the whole home folder into a `.vfs` there. `--dir ~` is still served; the refusal only asks that it be said. It is under Choices to confirm, 3.

14. **Decided 2026-12-08: the folder form starts in this order, and each step that fails prints its lines, undoes what was done, and returns its status.** "Undo" is run in the order written, each step at most once, on every path out of `serve_folder`, a stop included.

    | Step | Work | A failure prints | Status | Undone |
    |---|---|---|---|---|
    | 1 | Parse and check the options (decisions 8 to 13) | the refusal | 2 | nothing |
    | 2 | `install_logging(output)` (decision 28) | | | from here: the handler is removed and the levels put back |
    | 3 | Enter the event loop; enter `stop_on_signals(stop.set)` with one `asyncio.Event`, `stop`; divert descriptor 1 (decision 24) | | | from here: the earlier handlers are put back; descriptor 1 is put back |
    | 4 | `storage = LocalStorage(folder=folder, write_files=not options.read_only)` (spec 4, decision 2; spec 6, decision 33) | `FolderInUseError`: decision 18. `ValueError`: `vfs: cannot serve {folder}: {message}` | 1 | nothing: the constructor undoes its own steps (spec 4, decision 4) |
    | 5 | `fs = AsyncVirtualFileSystem(storage=storage, permissions="read" if read_only else "read_write", deny_ops=FOLDER_DENY_OPS)` | an exception: decision 34's internal error | 1 | from here: `await fs.close()`, which closes the storage and releases the lock (spec 4, decision 5); before it, `await storage.close()` |
    | 6 | `config = FolderConfig(storage)`; `await config.load()` | `ConfigError`: decision 35. A `VFSError` from the floor's write: `vfs: .vfs/config.toml could not be applied: {message}` | 2; 1 | |
    | 7 | `watcher = FolderWatcher(storage, on_config=config.reload, poll=options.poll)`; `started = asyncio.create_task(watcher.start(progress=on_progress))`, named `vfs-start-pass`, where `on_progress(progress)` is `view.event(progress, loop.time())`, defined in `folder.py` | | | from here: `await watcher.stop()`, before `fs.close()` (spec 5, decision 8) |
    | 8 | Wait for the first of: admission (decision 15), the end of `started`, and `stop` | an exception out of `started`: `vfs: the folder could not be read: {type name}: {message}` and the line of decision 35 for a stop; a failed `Scan` before admission: `vfs: the folder could not be read: {kind}: {message}`, from its first error, then `vfs: what was read is kept in .vfs/storage.db, and the next start goes on from there`; `stop`: decision 17 | 1; 1; 0 | |
    | 9 | Put descriptor 1 back; `served = asyncio.create_task(serve(fs, transport="stdio", authority=..., tools=...))`, named `vfs-serve` | | | from here: `served` is awaited |
    | 10 | Await `started` if it runs; on its answer, `await config.finish(scan)`, then the summary line (decision 25) | a failed `Scan` after admission: `vfs: the search index was not built ({kind}); a search reads the files until it is`, and serving goes on | | |
    | 11 | Await the start record of `serve`, then write the serving line (decision 27) and, where they apply, the lines of decisions 35 and 36 | | | |
    | 12 | Await `served` | a `ValueError` before the start record: decision 12; after it, or any other exception: decision 34 | 2; 1 | |
    | 13 | Undo, and return | | 0 | |

    Steps 10 and 11 run while the server answers. When `served` ends before `started`, which is the end of input or a stop during the index phase, `started` is ended by `watcher.stop()` and `finish` is not called. A cancelled pass keeps what landed, and the next start's pass builds the index that was not built (spec 4, decisions 29 and 33). Where no watcher is built (decision 36), step 7 is `started = asyncio.create_task(storage.scan(progress=on_progress))` and "undo" has no watcher to stop. `started` is never awaited after `watcher.stop()`: its end is read with `started.cancelled()`, `started.exception()` and `started.result()` once `asyncio.wait` reports it done, so a pass that a stop ended with `CancelledError` never raises in `serve_folder`. Where no config is read, step 6 is skipped and `finish` is not called. The tests count each undo on each path (Tests). At a stop, what is closed and in which order is: the watcher, `await watcher.stop()`; then the file system, `await fs.close()`, which closes the storage and then releases the folder's lock (spec 5, decision 8; spec 4, decision 5).

    The order at start of a served folder is: `storage = LocalStorage(folder=folder, write_files=not read_only)`; `fs = AsyncVirtualFileSystem(storage=storage, permissions="read" if read_only else "read_write", deny_ops=FOLDER_DENY_OPS)`; `config = FolderConfig(storage)`; `await config.load()`; `watcher = FolderWatcher(storage, on_config=config.reload, poll=poll)`; the start pass, `watcher.start(progress=...)`, run as a task; `serve(fs, ...)` called at the first progress event whose `phase` is `index` or `done`; and, when the start pass answers, `await config.finish(scan)`. Until `finish` runs, the floor `load` wrote is in force, which gives no path more than both the stored postures and the file give. It is spec 7's decision 30, and steps 4 to 10 above are it.

15. **Decided 2026-12-08: the first request is answered once every file is a row, which is when the start pass's index phase begins, or when the pass ends if no index pass runs; the search index is built while the server answers.** Admission is the first progress event whose `phase` is `index` or `done`. The evidence:
    - A client gives a stdio server 30 seconds to start (Claude Code, Codex and opencode, [study 05](research/studies/05-how-clients-treat-a-server.md), section 4), and its `initialize` waits unanswered in the pipe until admission.
    - A first read writes 979 to 1,200 files a second and indexes 255 a second (spec 4, Cost). Waiting for the index would make a first read of more than about 6,000 files fail every client's start: 30 × 255 / (1 + 255/1,100) is about 6,200. Waiting for the rows alone moves that to about 30,000: 30 × 1,000.
    - A later start with nothing changed stats 100,000 files in 0.6 to 0.8 seconds warm and 2.3 cold (spec 4, Cost), so it is admitted in seconds below about a million files. A later start that brings in changes writes at the first read's rate and refreshes the index after, so 10,000 changed files are admitted after about 10 seconds where the refresh that follows would take about 40.
    - While the index pass runs, a `grep` or a `search` answers correctly and scans what the index does not cover (spec 4, decision 33, today 9). A call answered at admission sees every file. A call answered before admission would see a part of a first read and answer "not found" for a file that exists, which is why admission is not earlier.

    The other sides are under Choices to confirm, 1: answering after the index is built, as the page says, and answering at once on a later start from the database as it stood at the last stop.

16. **Decided 2026-12-08: a call that arrives after admission and before the start pass ends is answered as any call is, with three things to know.** Every file of the folder is a row, so a read, a listing, a `grep` and a `search` answer from all of them, more slowly where the index does not yet cover them. A write to a file that changed on the disk since the last stop, and that the pass has not yet brought in, is refused once with spec 6's "the file on the disk changed since VFS last read it; it is being read in, so try again" (spec 6, decision 23). A path whose posture the config file widened while the server was stopped holds the floor `load` wrote until `finish` runs at the end of the pass, so it may be refused what the file allows for that time, and never given more (spec 7, decisions 18, 19 and 30). Before admission no call is read. The server reads nothing from its input until `serve` is called.

17. **Decided 2026-12-08: a stop is honoured at every step, and a stop the person asked for returns 0.** A stop is SIGINT, SIGTERM, or the end of input once `serve` runs. Before admission the command's own handler, spec 1's `stop_on_signals`, sets `stop`: `watcher.stop()` ends the start pass at its next await, the undo of decision 14 runs, and one line says where the read stopped. After admission `serve` installs its own handlers over the command's and returns on a stop (spec 1, decision 39), and steps 12 and 13 run. The lines:
    - In the count phase: `vfs: stopped while counting the files; nothing was read`.
    - In the compare phase of a first read: `vfs: stopped while indexing; {files_done:,} of {files_total:,} files were read, and the next start goes on from there`.
    - In the compare phase of a later start: `vfs: stopped while checking the folder; the next start checks it again`.
    - In the index phase, when `serve` returns before the start pass ends: `vfs: stopped while building the search index; the next start builds it`.
    - Before the first progress event: nothing.

    Status 0, because the person or the client asked for the stop and it was carried out; what was read is kept (spec 4, decision 29). It is under Choices to confirm, 6. A client that kills the process with SIGKILL gets no line and no undo, and the operating system releases the folder's lock (spec 4, decision 8).

18. **Decided 2026-12-08: a second server on one folder writes two lines and returns 1.** From the `folder` and `pid` attributes of `FolderInUseError` (spec 4, decision 4):

    ```text
    vfs: /home/ada/handbook is already served by another process (pid 4242)
    vfs: one server serves a folder at a time; stop the other one, or close the agent session that started it, and start again
    ```

    With no `pid`, the first line ends at "process". The case is two sessions of one client in one folder, each starting `vfs serve`: the second is refused at step 4, before any read, in the time of one `flock`. Status 1 and not 2, because the options were right and the machine's state was not.

### The database form

19. **Decided 2026-12-08: `--db` opens a SQLite file that exists, or a database URL, and serves it as it stands, unless it is a served folder's own database.** A value that holds `://` is a URL: it is passed whole to `DatabaseStorage(url=value)`, and a `ValueError` or SQLAlchemy `ArgumentError` from it is refused as `argument --db: {message}`. Any other value is a path: it must name an existing regular file, or it is refused as `argument --db: {value} is not a file; --db opens a database that exists`, and it is passed to `SQLiteStorage(path=value)`.

    **A served folder's database is refused.** Before the storage is built, the command asks where the database lies, and opens nothing. The file is the path, or for a URL whose backend is `sqlite` the URL's `database`, read with `sqlalchemy.engine.make_url`; a URL of any other backend is not checked, since a folder's database is always SQLite (spec 4, decision 6). The file is resolved with `os.path.realpath`, so a relative path and a symbolic link are judged by the file they reach. It is a served folder's database when its directory is named `STATE_DIRECTORY` (`.vfs`) and holds a regular file named `LOCK_NAME` (`lock`), both spec 4's constants of decision 6 in `vfs.storage.backends.local.layout`. Every `.vfs` that `LocalStorage` makes holds `lock` from its constructor on (spec 4, decisions 4 and 6), and nothing else makes one. Such a value is refused with status 2: `argument --db: {value} is the database of the served folder {folder}; serve the folder with vfs serve --dir {folder}, which keeps the folder and its database in step`, where `{folder}` is the directory above `.vfs`. The function is `served_folder_of(value: str) -> str | None` in `database.py`. A `ValueError` or `ArgumentError` from `make_url` inside `served_folder_of` is the same refusal, `argument --db: {message}`, with status 2: the place check runs before the storage is built, and SQLAlchemy raises `ArgumentError` for `not a url://x` and `://x` and `ValueError` for `sqlite://:memory:` from `make_url` itself (the review's second round, `f_pages.out`), so a value that cannot be parsed is a setting that cannot work and never decision 5's internal error with status 1. Reason: spec 4's pass compares the disk with its record and never with the row (spec 4, decision 23), so a row changed through `--db` leaves the file as it was and is never brought back in step; and the database form takes no folder lock, so it would also run beside a folder server on the same file. Reason for the place and not the contents: the harm is a folder beside the database that the database form does not keep in step, and the place says that with no database opened; a copy of a folder's database moved out of its `.vfs` has no folder beside it and is served as any SQLite file. A check by contents, `vfs_local_files` read through a read-only connection, would open the file, which the check refuses to do before the refusal is known. Run: `c_amended.out`, section 3: the folder's database by its full path, by `.vfs/storage.db` from the folder, through a symbolic link, and by two SQLite URLs is each told; another SQLite file, a `.vfs` with no `lock` and a Postgres URL are not; no database is opened; the check makes 0 to 9 `stat` calls, one for each part of the path that `realpath` resolves and one for `lock`. The file system is `AsyncVirtualFileSystem(storage=storage)`, with no permissions and no mask, as a host's would be. Reason for refusing a path that does not exist: a misspelt name would make a new, empty database and serve it to every caller at `read_write`, the default of a fresh mount. A new database is made in Python, once, where its posture is set. Admitting a new path later is additive (Choices to confirm, 10). Nothing in the database form reads a folder, a config file or a `.vfs` directory, but for the `stat` of `lock` above.

20. **Decided 2026-12-08: `APP` is `module:name`, imported with the current folder first on `sys.path`, and the name is an `AsyncVirtualFileSystem` or a plain function of no arguments that returns one, as the reference says (line 47).** The import:
    - The value is split at its one `:`. A value with no `:`, an empty half, or a second `:` is refused as `argument APP: write it module:name, as app:fs`.
    - `os.getcwd()` is put first on `sys.path` unless it is there, for the database form alone and only when `APP` is given, and it stays there for the life of the process, as uvicorn does (today 5), so that the host's module can import its siblings later. The folder form and `--db` never change `sys.path`: the console script's `sys.path[0]` is its own directory, so the served folder is never a place modules are imported from.
    - `importlib.import_module(module)` is run with descriptor 1 diverted (decision 24). A `ModuleNotFoundError` whose `name` is the module itself is refused as `argument APP: there is no module {module} in {cwd} or on the Python path`. Any other exception is the host's code failing: `vfs: importing {module} raised {type name}: {message}`, the traceback, and status 1.
    - The name is walked as dotted attributes, as uvicorn walks them. A missing one is refused as `argument APP: module {module} has no name {name}`.

    The value found:
    - An `AsyncVirtualFileSystem` is served.
    - A `VirtualFileSystem` is refused as `argument APP: {APP} is a VirtualFileSystem, which runs its own loop on its own thread; serve an AsyncVirtualFileSystem, or a function that returns one` (today 10).
    - A function for which `inspect.iscoroutinefunction(value)` is true is refused, before it is called, as `argument APP: {APP} is an async function; name a plain function that returns an AsyncVirtualFileSystem, or the file system itself`.
    - A callable whose signature cannot be bound with no arguments, by `inspect.signature(value).bind()`, is refused as `argument APP: {APP} takes arguments, and the function must take none`. Otherwise it is called with no arguments, with descriptor 1 diverted, and its result is never awaited. A result that is an `AsyncVirtualFileSystem` is served; any other is refused as `argument APP: {APP} returned a {type name}, not an AsyncVirtualFileSystem`, and a result that is a coroutine is closed with `close()` first, so no "never awaited" warning is written. An exception from the call is `vfs: {APP} raised {type name}: {message}`, the traceback, and status 1.
    - Anything else is refused as `argument APP: {APP} is a {type name}, not an AsyncVirtualFileSystem or a function that returns one`.

    An async factory is not admitted. Reason: the reference's `APP` row says "a function that takes no arguments and returns one" (line 47), and an `async def` returns a coroutine. A host that must set a posture before it serves does not need a coroutine at each start: a posture is a stored row (`set_posture` writes everyone's row, `src/vfs/base.py:2058`), so it is set once, from a script or a Python session, and a plain function or a module-level file system then serves it. Admitting an async factory later is additive, since every `APP` that works today still works; refusing it after it was admitted would break a host built on it. It is under Choices to confirm, 11.

21. **Decided 2026-12-08: importing `APP` runs the host's code with the rights of the person who ran the command, and the command imports nothing else of anyone's.** That is the trust of `python app.py` and of `uvicorn app:app`. The command imports a module only when `APP` names it on its own command line. It imports nothing named by a file it reads, by a client or by a request. The folder it serves is never on `sys.path` in the folder form (decision 20). In the database form, the current folder is first on `sys.path`, so `vfs serve app:fs` in a folder whose contents are not trusted runs that folder's `app.py`, as `python app.py` would; and a module the process first imports after that point, a driver loaded lazily by SQLAlchemy among them, would be found in that folder first if a file of its name is there. The reference page says this in one sentence ("What the docs must say", item 9).

22. **Decided 2026-12-08: the database form starts in this order.**

    | Step | Work | A failure prints | Status | Undone |
    |---|---|---|---|---|
    | 1 | Parse and check the options (decisions 8 to 12), the public key read among them | the refusal | 2 | nothing |
    | 2 | `install_logging(output)` | | | the handler removed, the levels put back |
    | 3 | Enter the loop and `stop_on_signals(stop.set)`; over stdio, divert descriptor 1 | | | the earlier handlers; descriptor 1 |
    | 4 | Build the file system: `--db` (decision 19) or `APP` (decision 20) | the refusals and failures of those decisions | 2 or 1 | from here, when the file system was built: `await fs.close()` |
    | 5 | Over HTTP: find the lists served and build the verifier (decision 10) | a refusal | 2 | |
    | 6 | Read what everyone holds (decision 26). This is the database's first touch | a failed answer: `vfs: the file system could not be read: {kind}: {message}` | 1 | |
    | 7 | Put descriptor 1 back; `served = asyncio.create_task(serve(fs, transport=..., ...))` | | | `served` is awaited |
    | 8 | Await the start record and write the serving line (decision 27) | a `ValueError` before the record: decision 12. An `OSError` before the record over HTTP: `vfs: cannot listen on {host}:{port}: {strerror}`, with an IPv6 host in brackets | 2; 1 | |
    | 9 | Await `served` | any exception after the record: decision 34 | 1 | |
    | 10 | Undo, and return | | 0 | |

    A stop before step 7 runs the undo and returns 0 with no line. Step 6 doubles as the check that the database can be reached, before a client is told the server is ready.

23. **Decided 2026-12-08: the command closes the file system it served, on every path, in both forms.** `serve` never closes `fs` (spec 1, decision 7), and the command is the code that made it or obtained it. For an `APP` whose file system lives in the host's module, the process ends after the close and nothing else holds it.

### What is printed, and where

24. **Decided 2026-12-08: standard output carries nothing but help, the version and, over stdio, the protocol; the command writes every other byte to standard error, and diverts descriptor 1 to standard error for all the work it does before `serve`.**
    - The command writes only through `Output`, over `sys.stderr`. No module of the package calls `print` or writes to `sys.stdout`; `sys.stdout` is named only in `output.py`'s `divert_standard_output`, which flushes and replaces it; and a lint test holds both (Tests).
    - Over stdio, `divert_standard_output()` is a context manager entered at step 3 of each form: it saves descriptor 1 with `os.dup(1)`, points it at standard error with `os.dup2(2, 1)` after flushing `sys.stdout`, and replaces `sys.stdout` with `sys.stderr` by `contextlib.redirect_stdout(sys.stderr)` for its length; on exit it puts `sys.stdout` back, flushes, and puts the saved descriptor back. Both are moved because a `print` writes to the object `sys.stdout` and not to descriptor 1: under pytest's `capfd` the object is the capture's own, so a `print` made with descriptor 1 alone moved lands in the captured standard output (the review's probe 3), and with the object moved too it lands in standard error, with two workers and with none (`d_divert.out`, `d_divert/test_divert.py`). So a `print` or a write to descriptor 1 by a host's module at import, by its factory, by a library, or by anything that runs during the read of a folder reaches standard error. It is exited at step 9 of the folder form and step 7 of the database form, just before `serve`, and from there the SDK holds descriptor 1 the same way for the whole run (today 6). The diversion is exited before `serve` is called and never held across it: the SDK serves the protocol on whatever `sys.stdout` is when it starts, so a `serve` entered inside the diversion would write the protocol to standard error (`.venv/lib/python3.13/site-packages/mcp/server/stdio.py:65-69` and `:117-118`; the review's second round, `e_handoff.py`, run both ways: exited first, the protocol is on standard output and the stray lines on standard error; held, standard output is empty and the protocol is on standard error). Where descriptor 1 cannot be duplicated, the diversion moves `sys.stdout` alone and leaves the descriptor, as the SDK leaves it in that case. Between step 9 (step 7 of the database form) and the SDK's claim inside `serve`, descriptor 1 is the protocol and, in the folder form, the index phase is running; nothing of vfs writes to it, and a write there by a library thread in that moment would reach the client. The window is the length of `serve`'s checks and the building of its list.
    - Over HTTP nothing is diverted: standard output is not the protocol.

    Held by four tests: every argument list of the refusal table run in process leaves zero bytes on descriptor 1; an `APP` that prints and writes to descriptor 1 at import and in its factory leaves zero bytes there; the folder form with a folder read leaves zero bytes there; and a child process started as a client starts it reads back from standard output lines each of which parses as one JSON-RPC message, and nothing else. The order, the exit before `serve`, is held in process in each form by `test_the_diversion_is_exited_before_serve_is_called` (Tests).

25. **Decided 2026-12-08: these are every line the command writes on its own, word for word.** Each begins `vfs: ` except the bar and the index line. Numbers are written with a comma every three digits; a duration as decision 32 writes it. `{folder}` is `storage.folder`, the resolved folder.

    | When | Line |
    |---|---|
    | A first read: at its first progress event | `vfs: indexing {folder}` |
    | A later start: when it is drawn (decisions 30 and 31) | `vfs: checking {folder} against .vfs/storage.db` |
    | A first read, at its end | `vfs: indexed {files:,} files into .vfs/storage.db in {duration}` |
    | A later start, at its end | `vfs: checked {files:,} files against .vfs/storage.db: {changed:,} changed, {new:,} new, {deleted:,} deleted` |
    | Either, when the report's skips sum above zero | the same line, followed by `; {n:,} skipped`, and then at most `SKIPPED_SHOWN = 10` lines `vfs: skipped {path}: {reason}` from the warnings of the `Scan`, and `vfs: and {m:,} more` when there are more |
    | Off a terminal, during the compare phase | `vfs: indexing {done:,} of {total:,} files ({share}%)`, or `checking` on a later start |
    | Off a terminal, in the index phase, after `PLAIN_LINE_SECONDS` | `vfs: building the search index` |
    | The serving line, at the start record | decision 27 |
    | The stops | decision 17 |
    | The failures and limits | decisions 14, 18, 22 and 35 |
    | The lacks of a first cut | decision 36 |

    `{files}`, `{changed}`, `{new}` and `{deleted}` are the report's (spec 4, decision 32), so the page's "checked 2,032 files against .vfs/storage.db: 3 changed, 1 new, 0 deleted" is the report of that start, and "indexed 3 files ... in 0.1s" is the tutorial's report and its measured time. `{duration}` is measured from the call of `watcher.start` to the `done` event, on the event loop's clock.

26. **Decided 2026-12-08: what everyone holds is read once at start, through the file system, and written in one of three shapes.** The root's level is the everyone row at `/` in the answer of `await fs.grants("/", authority=Authority.system())`: the `Grant` whose `principal_id` is `*` and whose `path_prefix` is `/`. A call as the system actor is an administrative read and never a client's. Where the served storage is one the command built, `LocalStorage` or the `--db` storage, and spec 7 has landed, `await storage.postures()` gives every everyone row, and the paths below `/` whose level differs from the level of the nearest row above them are counted; a row the config file restated to the inherited level is not a different level (spec 7, decision 12). The shapes:
    - One level: `everyone holds {level}`.
    - More: `everyone holds {level} at /, and another level at 1 path below it`, or `..., and other levels at {n:,} paths below it`.
    - An `APP`, whose storages the command did not build: `everyone holds {level} at /`.

    A root with no everyone row is written `everyone holds none at /`. In the folder form the read is made after `finish`, so it is what the config file gives; under `--read-only` the clause becomes `everyone holds {level}, and every change is refused`. The read is one call of `grants` and at most one paged read of `postures` (spec 7, decision 14, a page of 1,000 rows).

27. **Decided 2026-12-08: the serving line is written when `serve`'s start record is written, and in the folder form not before the start pass and `finish` are done.** The command's log handler sees the start record by its attribute `admitted` (spec 1, decision 34), does not write the record, and tells the run. Over HTTP the record follows the bind (spec 1, decision 21), so the line means a client may connect. In the folder form, the line waits for the end of the start pass, so that the summary comes before it, as the pages show, and so that "what everyone holds" is read after `finish`; the server answers from admission all the same. The words:
    - Over stdio: `vfs: serving the {list} over stdio, as {caller}{read-only}; {everyone}`, where `{list}` is `cli tool` or `verb tools`, `{caller}` is `local_mcp` or the `--as` name, `{read-only}` is `, read-only` under `--read-only` and empty otherwise, and `{everyone}` is decision 26's clause. The tutorial's line, `vfs: serving the cli tool over stdio, as local_mcp; everyone holds read_write`, is this line.
    - Over HTTP: `vfs: serving {first address} ({key}) and {second path} ({key}), {admitted}; {everyone}`, where the first served list's address is written whole, the second's path alone, `{key}` is `cli` or `verbs`, and `{admitted}` is `callers named by tokens from {issuer}`, `callers named by tokens from {issuer}, and anonymous callers`, or `anonymous callers alone`. With one list: `vfs: serving {address} ({key}), {admitted}; {everyone}`. The how-to's line becomes `vfs: serving https://files.example.com/mcp (cli) and /mcp/verbs (verbs), callers named by tokens from https://login.example.com/; everyone holds none at /` ("What the docs must say", item 14).

28. **Decided 2026-12-08: the command shows its log on standard error: warnings and errors from every logger under `vfs`, and the call records and the verifier's INFO records under `vfs.mcp`, one line a record, as `LEVEL logger message`.** `install_logging(output)` adds one `ConsoleHandler` to the logger `vfs`, sets `vfs` to `WARNING` and `vfs.mcp` to `INFO`, and returns the function that removes the handler and puts both levels back, which every path runs (decision 14). The format is `%(levelname)s %(name)s %(message)s`, which is the how-to's sample, `INFO vfs.mcp call subjects=ada@example.com actor=claude-code client=claude-code/2.1 tool=cli outcome=ok` ([the how-to](../../documentation/how-to/serve-many-people-over-http.md), line 173). No time is written: a client's log, a terminal and a service manager each add their own. The handler drops `serve`'s start record, which the serving line replaces (decision 27). It writes through `Output.write_line`, which clears the live line, writes the record, and draws the live line again, so a record never lands inside a bar. Spec 5's INFO records, "watching began" among them, and spec 7's INFO record of an apply, are not shown, so a start of the tutorial's folder writes the four lines the tutorial shows. A person who wants them sets up logging in an `APP`'s module, or runs the parts from Python. An option that raises the level is additive (Choices to confirm, 7).

29. **Decided 2026-12-08: the stream is a terminal when standard error is a TTY and `TERM` is not `dumb`; its width is read at each draw; and the bar is drawn with `█` and `░` where the stream's encoding holds them, else with `#` and `.`.** `Terminal.of(stream)` answers `live: bool`, `width() -> int` and `glyphs: tuple[str, str]`. `live` is `stream.isatty()` and `os.environ.get("TERM") != "dumb"`. `width()` is `os.get_terminal_size(stream.fileno()).columns`, and `DEFAULT_WIDTH = 80` when that raises `OSError` or `ValueError`. Standard error is asked, not standard output, which over stdio is a pipe; `shutil.get_terminal_size` asks standard output and is not used. The glyphs are tested by encoding `"█░"` in `stream.encoding`: UTF-8 holds them, and cp1252 and ASCII do not (`b_draw.out`, section 5). A dumb terminal and every stream that is not live are drawn as plain lines (decision 31). No escape sequence is written: a redraw is a carriage return, the line, and spaces to the length of the line it replaces, so a terminal that knows no escapes draws it right. No dependency is added for drawing.

### Progress

30. **Decided 2026-12-08: on a terminal each phase draws only what spec 4 measures.**
    - **Count**, a first read alone: the header line, then a live line `  counting files  {files_done:,}`, which moves once for every 50,000 files counted (spec 4, decision 32).
    - **Compare**: a live bar line, `  {bar}  {done:,} of {total:,} files  {share}%  {rate:,} files/s`, redrawn at each event. The bar is `BAR_CELLS = 20` cells, of which `floor(20 × done / total)` are full. `{share}` is `floor(100 × done / total)`, so it reads 100 only when every file is done; with a total of 0 it is 100. On a later start the total is an estimate and `done` may pass it, so the total written is `max(total, done)` (spec 4, decision 32). `{rate}` is `done` since the compare began, divided by the seconds since then, written once at least `RATE_AFTER_SECONDS = 1.0` has passed; it is measured over the strides that landed and is no forecast. No time left is written, since nothing measures it.
    - **Index**: the bar is drawn full with no rate and kept, and a live line `  building the search index  {elapsed}` follows, where `{elapsed}` is written from the first tick after a second, once a second, `TICK_SECONDS = 1.0`. No count and no share is written: the index pass reports none (spec 4, decision 33). At `done` the live line is cleared and the summary line is written.
    - **A later start** draws nothing until the pass has run for `LATER_START_BAR_SECONDS = 1.0`. From then it draws the `checking` header and the same bar and index lines. A later start that ends within the second writes its summary line alone, which is the page's "shows the bar only when there is enough to bring in that it takes time".

    The probe drew the tutorial's folder as `vfs: indexing /home/ada/handbook`, `  ████████████████████  3 of 3 files  100%` and `vfs: indexed 3 files into .vfs/storage.db in 0.2s`, the three lines the tutorial shows before its serving line, and a later start of 2,032 files within a second as its one summary line (`b_draw.out`, sections 1 and 3). The bar moves in steps: a stride ends at 5,000 files read, so a folder of 2,032 files goes from empty to full at one event, and a folder of 98,210 files moves twenty times (`b_draw.out`, section 2).

31. **Decided 2026-12-08: off a terminal, nothing is redrawn, and a plain line is written at most every `PLAIN_LINE_SECONDS = 5.0`.** The header comes at the first event of a first read, and on a later start with the first plain line. During the compare phase, at an event at least five seconds after the last line written: `vfs: indexing {done:,} of {total:,} files ({share}%)`, or `checking` on a later start. In the index phase, once, when it has lasted five seconds: `vfs: building the search index`. Then the summary line. A start shorter than five seconds writes the header and the summary alone. The probe's first read of 98,210 files at 1,100 files a second wrote ten progress lines, one about every 10,000 files, then the index line and the summary (`b_draw.out`, section 2).

32. **Decided 2026-12-08: a duration is written in one of four shapes.** Under 10 seconds once rounded to one decimal, with one decimal: `6.4s`; a duration that rounds to 10.0 is written `10s`, so 9.96 seconds is never `10.0s`. Under a minute, in whole seconds: `42s`. Under an hour: `7m 54s`. From an hour: `11h 00m`. Run: `b_draw.out`, "durations".

33. **Decided 2026-12-08: the drawing is a pure object fed events and ticks, and the run owns the clock.** `ProgressView(output, terminal, *, first_read_folder: str)` has `event(progress: ScanProgress, at: float) -> None`, `tick(at: float) -> None` and `admitted: asyncio.Event`. `at` is seconds on the event loop's clock, `loop.time()`, read by the run and never by the view, so no module of the package names the monotonic clock (today 4) and a test passes `at` values with no clock. The run calls `tick` from one task, `vfs-progress-tick`, every `TICK_SECONDS` on a terminal and every `PLAIN_LINE_SECONDS` off one, from the start of the pass to its end, and cancels it at the end. `event` sets `admitted` at the first event whose phase is `index` or `done`. `event` never raises: an `OSError` from the stream, a client that closed standard error among them, marks the `Output` closed and every later write is dropped, since an exception from the callback would end the pass (spec 4, decision 32). The constants are declared in `progress.py`, each with its reason: `BAR_CELLS`, `NARROW_BAR_CELLS = 10`, `RATE_AFTER_SECONDS`, `LATER_START_BAR_SECONDS`, `PLAIN_LINE_SECONDS`, `TICK_SECONDS`, `SKIPPED_SHOWN`.

    **A narrow terminal.** The bar line is fitted to `width() - 1` columns, so that it never wraps: the rate is dropped first, then the bar becomes `NARROW_BAR_CELLS`, then the bar is dropped, and what is left is cut at the width. Run: at 80 columns the line is 66 characters with every part; at 40 it is 29, with no bar and no rate; at 24 and 12 it is cut (`b_draw.out`, section 4). The page's figures, 1,240 of 2,032 files at 318 files a second, draw as the page draws them (`b_draw.out`, section 4b).

### Exit codes

34. **Decided 2026-12-08: the command returns one of three statuses.**

    | Status | When |
    |---|---|
    | 0 | `--help` and `--version`. A server that ran and stopped: at the end of its input, on SIGINT or SIGTERM, or on a stop before it served (decision 17) |
    | 1 | The start or the run failed in a way no option can repair: the folder is served by another process; `.vfs` cannot be made or written; the config file's floor could not be written; the folder could not be read; the file system could not be read at its first touch; the HTTP socket could not be bound; the host's module or factory raised; an exception after the start record; and any exception the command did not expect, written as `vfs: internal error: {type name}: {message}` with its traceback |
    | 2 | A setting that cannot work: every refusal of decisions 8 to 13, 19 and 20; a `ValueError` from `serve` before its start record (decision 12); and a config file that does not parse (decision 35) |

    Status 2 for a broken config file follows the page: "A setting that cannot work is refused ... The command exits with status 2" (the reference, line 75), and the file is a setting the person wrote. The statuses are declared as `EXIT_OK = 0`, `EXIT_FAILED = 1` and `EXIT_SETTING = 2` in `entry.py`. A process ended by SIGKILL, or by a signal before the handlers are installed, ends with the status the operating system gives it.

### The known limits

35. **Decided 2026-12-08: these are the messages for the known limits.**

    | Limit | What is written | Status |
    |---|---|---|
    | The folder does not exist | `vfs serve: error: argument --dir: {FOLDER} is not a folder`, or the current folder's lines of decision 13 | 2 |
    | `.vfs` cannot be made or written | `vfs: cannot serve {folder}: {spec 4's message}`, as `vfs: cannot serve /srv/docs: LocalStorage cannot write '/srv/docs'/.vfs: [Errno 13] Permission denied: '/srv/docs/.vfs'` | 1 |
    | A second server on the folder | the two lines of decision 18 | 1 |
    | A broken config file at start | `vfs: {ConfigError text}` and `vfs: nothing was served; fix the file and start again`, as `vfs: .vfs/config.toml: it is not TOML, at line 3, column 14` | 2 |
    | A broken config file while serving | spec 7's ERROR record, shown by decision 28: `ERROR vfs.storage.backends.local.config .vfs/config.toml: ...; the settings in force are unchanged` (its decision 25) | none |
    | The Linux watch limit | spec 5's WARNING record, in its decision 21's words: `WARNING vfs.storage.backends.local.watch {folder}: the watches reached {limit} with {watched:,} of the {seen:,} folders found so far watched; every watch is given back and the folder is compared on a timer from now on. Raise fs.inotify.max_user_watches and start again to watch every folder.`, where `{limit}` is `the watcher's share, half of the system's limit of {n:,}` or `the system's limit`. Then, after the serving line, the command's line below | none |
    | A file system that sends no events | spec 5's WARNING record: `WARNING vfs.storage.backends.local.watch {folder}: the folder is on a {type} file system, which does not report a change made from another machine; it is compared on a timer instead of watched. Ask for polling (vfs serve --poll) to choose this and quiet this warning.` Then the command's line below | none |
    | No way to watch on this system | spec 5's WARNING record: `WARNING vfs.storage.backends.local.watch {folder}: this system cannot watch the folder ({reason}); it is compared on a timer instead.` Then the command's line below | none |
    | Polled without `--poll` | after the serving line, when `watcher.state == "polling"` and `--poll` was not given: `vfs: this folder is compared on a timer instead of watched, so a change on the disk arrives at the next comparison; the record above says why`. The record above is spec 5's WARNING for three of its reasons and its ERROR for a source that died (spec 5, decisions 11 and 21), so the line names neither level | none |
    | The folder goes away while served | spec 5's ERROR record (its decision 26), shown by decision 28; the server goes on answering from the database (spec 5, choice 4) | none |
    | The HTTP port is taken | `vfs: cannot listen on 0.0.0.0:8000: [Errno 98] Address already in use` | 1 |

    The command writes nothing of its own for a lost event or a failed pass while serving: those are spec 5's records, at WARNING and above, and decision 28 shows them.

### Cuts

36. **Decided 2026-12-08: the command lands in four cuts: the first after specs 1, 3 and 4, and one more as each of specs 5, 6 and 7 lands; spec 2 needs no cut of its own.** Each cut is one pull request, green at its end, and each states in its own output what it lacks. The plan leaves this here.

    | Cut | Lands after | Holds | Writes after the serving line, in the folder form |
    |---|---|---|---|
    | A | specs 1, 3, 4 | The script, the parser and every option but `--poll`; both forms; the folder form with steps 6 and 7 as `storage.scan` and no config; `AsyncVirtualFileSystem(storage=storage, permissions="read" if read_only else "read_write", deny_ops=GRANT_WRITE_OPS)`, with `GRANT_WRITE_OPS` from `vfs.ops` (`src/vfs/ops.py:110`), which cut D replaces with `FOLDER_DENY_OPS`, the same set, so a grant a caller makes itself is masked from the first cut (spec 7, decision 29); the progress, the lines, the log, the codes | `vfs: this version does not watch the folder; a change on the disk is brought in at the next start`; `vfs: this version keeps a change made through vfs in .vfs/storage.db and does not write it to the file`; and, when `.vfs/config.toml` exists, `vfs: this version does not read .vfs/config.toml; everyone holds read_write here` |
    | B | spec 5 | `FolderWatcher` in steps 7 and 13, `--poll`, the polling line of decision 35 | the second and third lines of cut A |
    | C | spec 6 | Step 4 gains `write_files=not options.read_only` (spec 6, decision 33); the write to the disk is inside `LocalStorage`. The second line goes | the third line of cut A |
    | D | spec 7 | `FolderConfig` in steps 6 and 10, `FOLDER_DENY_OPS`, the config lines of decision 35, and `postures()` in decision 26 | nothing |

    `--tools verbs` is refused until spec 2 lands (decision 9) and is served after, with no change here. Cuts B to D may land in any order, each removing its own line, since the three specs do not wait for each other to land in a set order beyond the plan's. Reason for cuts: the serving side and the folder side do not wait for each other (the plan, "Build order"), and a command that runs end to end from the first cut lets the tutorial's steps 1 to 4 and the client guide be run against the build while the rest lands. Its cost: steps 4, 6, 7 and 13 are written more than once. Under cut A a change made through vfs and a change on the disk diverge until the next start, and the line says so. The other side, one landing after all seven, is under Choices to confirm, 13.

## Cost

The command runs once a start. It is not on the path of a verb call, a file write or an index visit: once `serve` runs, every call goes from the SDK to the kernel without passing through any code of the package.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| Import of the package | per start | 1,079 modules, 1.4 to 1.6 s on one machine (today 12) | fixed |
| Parse and check | per start | the `stat` of `--dir` or `--db`, and the read of `--public-key`; for a `--db` path or SQLite URL, decision 19's check, one `lstat` for each part of the path `realpath` resolves and one `stat` of `lock`, 0 to 9 calls in `c_amended.out`, section 3; no database opened | `--public-key` at most 65,536 bytes; the check by the depth of the path |
| The start pass | per start, folder form | spec 4's and spec 5's, unchanged: at the reference shape a first read is about 2.8 hours of writes and 10.9 of index, and a later start 10,000,000 `lstat` (spec 4, Cost) | spec 4's |
| Admission | per start | waits for the rows and not the index: at 100,000 files about 100 s where the whole pass is about 494 s (spec 4, Cost) | none added |
| The progress | per progress event and per tick | one formatted line under 80 characters and one write. Events: at most one for each 5,000 files read and each 10,000 compared, and one for each 50,000 counted: at the reference shape's first read, 2,000 + 200 + a few. Ticks: one a second on a terminal through the index phase, about 39,000 for 10.9 hours | no structure held but the last line drawn |
| Skipped lines | per start | at most 11 lines | `SKIPPED_SHOWN` and spec 4's `SCAN_WARNINGS` of 100 |
| What everyone holds | per start | one `grants("/")`, and one paged `postures()` at 1,000 rows a page: a folder whose config file names 20 paths is one page | the rows are the config file's paths, under spec 7's 65,536-byte file |
| The verb list | per start, HTTP | one `fs.capabilities()` through `verbs_list` | fixed |
| The log | per verb call | the command writes the call record spec 1 already makes: one line of about 100 bytes and at most 1 KiB over HTTP (spec 1, Cost) to standard error. 150,000 calls a day is about 15 MB a day of standard error in the common case | one write a call, no buffer |
| Locks | per lock | the command takes none. The folder's lock is spec 4's, held for the life of the process and waited on by nobody: a second process is refused at once | |

The one cost on the per-call path is the log line, and it is spec 1's record shown, not a record added. A deployment that wants no log on standard error runs the HTTP server from Python, where the host configures logging, and the command form shows only warnings with no other change (Choices to confirm, 7).

## Left as it is

- `serve` and every argument of it. The command builds its arguments and adds no rule of its own to what it serves.
- `LocalStorage`, its pass, the watcher, the write to the disk and the config file. The command calls each through its owner's decision and changes none.
- Logging for a host that calls `serve` from Python. `install_logging` is the command's and is not exported.
- The verifier's leeway and its key-set timings, spec 3's defaults.
- `docs-app/`. The pages it builds are named under "What the docs must say".

## Tests

Each test is written before the code and seen failing. The tests in process call `main([...])` with an argument list, run a real `LocalStorage` on `tmp_path` and a real SQLite database, and replace `serve` with a recording fake only where the test is about the start and not about serving; they reach every line of the package under the coverage gate. The child-process tests are the end-to-end tier: they are marked `slow`, each carries a deadline of 60 seconds after which it kills the child, and no line is relied on for coverage by them. No test reads a clock; the progress tests pass `at` values. The test file of each module mirrors it under `tests/console/`.

`tests/console/test_entry.py`
- `test_vfs_alone_writes_the_usage_to_standard_error_and_returns_2`
- `test_version_writes_the_installed_version_and_returns_0`
- `test_help_of_vfs_and_of_serve_is_the_decided_text`: with `COLUMNS=80` and `NO_COLOR=1`, the text of `a_parser.out` under `$ vfs --help` and of `c_amended.out`, section 1, line for line.
- `test_an_abbreviated_option_is_refused`: `--pub` returns 2.
- `test_the_console_script_vfs_names_main`: the distribution's entry point `vfs` is `vfs.console:main`, read with `importlib.metadata.entry_points`.
- `test_an_unexpected_exception_is_an_internal_error_with_status_1`: a fake `serve` raising `RuntimeError` after its start record.
- `test_each_status_is_one_of_the_three`: every path of the other files ends in 0, 1 or 2 (a parametrized sweep over their cases).

`tests/console/test_options.py`
- `test_each_refusal_writes_its_words_and_returns_2`: parametrized over every row of decisions 9, 10, 13, 19 and 20, each with its argument list and its last line; among them `--tools cli` and `--tools verbs` with `--transport http`, each of the five verifier options over stdio in both forms, an `async def` factory, and `--db` naming a served folder's `.vfs/storage.db` by its path, by a symbolic link and by a `sqlite+aiosqlite:///` URL, each with zero databases opened (a counting double of `SQLiteStorage` and `DatabaseStorage` built zero times); and `--db 'not a url://x'` and `--db 'sqlite://:memory:'`, each refused as `argument --db: {message}` by `served_folder_of` with zero databases opened.
- `test_an_option_of_one_form_in_the_other_is_refused`
- `test_http_options_over_stdio_are_refused_and_their_defaults_pass`
- `test_the_audiences_are_the_addresses_of_the_lists_served`: with `--public-url https://files.example.com/` and both lists, `("https://files.example.com/mcp", "https://files.example.com/mcp/verbs")`; with a file system that offers no verb tool, the first alone; with no public URL, `http://127.0.0.1:8000/mcp`; and the `tools` the fake `serve` receives over HTTP is `None` in each case.
- `test_an_audience_that_is_no_address_is_refused`
- `test_an_address_with_no_audience_is_refused`
- `test_the_authorization_server_defaults_to_the_issuer`
- `test_a_public_key_file_is_read_whole_and_a_large_one_is_refused`
- `test_as_names_a_user_and_as_local_mcp_is_the_default`
- `test_a_value_error_from_serve_before_its_start_record_names_the_option`: parametrized over the twelve first words of decision 12, the twelve argument names of spec 1's decision 8, with `fs` once under `APP` and once under `--db`.

`tests/console/test_folder.py`
- `test_the_folder_form_serves_the_current_folder_over_stdio_as_local_mcp`: the fake `serve` records `transport="stdio"`, no authority, the `cli` list, and a file system on a `LocalStorage` whose `folder` is the folder.
- `test_the_home_folder_and_the_root_are_refused_without_dir_and_served_with_it`
- `test_a_folder_that_does_not_exist_is_refused_with_2`
- `test_a_second_server_on_one_folder_writes_two_lines_and_returns_1`: a `LocalStorage` held by the test on the folder; `main(["serve"])` returns 1 with the two lines of decision 18, and reads no file.
- `test_each_failure_at_start_undoes_what_was_done`: parametrized over each failing step of decision 14 (the constructor's `ValueError`, `ConfigError` from `load`, an exception out of `start`, a failed `Scan` before admission, a `ValueError` from `serve` before its record, an exception after it, a stop before admission, a stop after it). Each case counts the calls of `watcher.stop` and `fs.close`, each 1 where its step was reached and 0 where not; asserts the log handler is gone and the levels are back; asserts the signal handlers are the earlier ones; and asserts that a new `LocalStorage` on the folder can be made afterwards, so the lock was released. It counts the status of each case against decision 34.
- `test_the_first_request_waits_until_every_file_is_a_row`: the fake `serve` records, when it is called, the phase of the last progress event and the number of rows under `/`; the phase is `index` and the rows equal the files on the disk.
- `test_a_start_with_no_index_pass_is_admitted_at_its_end`: a later start with nothing changed; the phase recorded is `done`.
- `test_a_call_after_admission_reads_every_file_while_the_index_is_built`: a real `serve` over an in-process stdio pair is not reachable (spec 1, decision 37), so the fake `serve` itself calls `fs.read` on each file and `fs.grep` once at admission, and every answer succeeds.
- `test_a_failed_index_pass_after_admission_is_a_warning_and_serving_goes_on`
- `test_the_summary_comes_before_the_serving_line_and_the_serving_line_after_finish`: the order of lines written, and `finish` called once before the line.
- `test_the_start_pass_is_handed_a_one_parameter_callback`: the double of `watcher.start` (of `storage.scan` before cut B) calls its `progress` with one `ScanProgress`, and the view receives it with the loop's time.
- `test_a_stop_during_the_start_pass_is_collected_and_never_raised`: a stop while `started` runs; `started.cancelled()` is true, `serve_folder` returns 0, and no `CancelledError` leaves `main`.
- `test_read_only_builds_the_read_map_and_the_mask`: the file system's root permissions and `deny_ops`, and the storage's `write_files` false; without `--read-only`, `write_files` true. `storage.owner_floor` is false in both.
- `test_poll_is_handed_to_the_watcher`
- `test_a_polled_folder_without_poll_writes_the_polling_line`: spec 5's source double reporting the watch limit, and once a source that dies; the line ends `the record above says why` in both.
- `test_a_stop_during_each_phase_writes_its_line_and_returns_0`: parametrized over count, compare of a first read, compare of a later start, index; the stop is a SIGTERM raised in process on the main thread, as spec 1's in-process signal tests raise it.
- `test_a_broken_config_file_writes_two_lines_and_returns_2`
- `test_the_diversion_is_exited_before_serve_is_called`: the fake `serve` records, when it is called, that `sys.stdout` is the object it was before step 3 and that descriptor 1 reaches the file it reached before step 3, by the device and inode of `os.fstat(1)`.

`tests/console/test_database.py`
- `test_db_path_serves_a_sqlite_file_that_exists_and_refuses_one_that_does_not`
- `test_db_serves_a_copy_of_a_folders_database_outside_its_state_directory`: a `.vfs/storage.db` copied to `tmp_path/files.db` is served, and a `.vfs` with no `lock` is served.
- `test_db_url_is_passed_to_database_storage`: a `sqlite+aiosqlite:///` URL to a file under `tmp_path`.
- `test_app_names_a_file_system_or_a_function`: two modules written under `tmp_path`, the current folder set to it.
- `test_app_is_imported_from_the_current_folder_and_the_folder_form_changes_no_path`: `sys.path` before and after each form.
- `test_each_wrong_app_is_refused_or_fails_with_its_status`: parametrized over decision 20's cases, `VirtualFileSystem` and an `async def` factory among them; the async factory is called zero times, and a plain function that returns a coroutine is refused with the coroutine closed and no `RuntimeWarning` recorded.
- `test_http_builds_the_verifier_from_the_options`: the fake `serve` receives a `PyJWTVerifier`; a token signed for `<public URL>/mcp/verbs` with a key of `--public-key` is proved by it, and one for another audience is not.
- `test_the_file_system_is_closed_on_every_path`: `fs.close` counted once on each path of decision 22.
- `test_a_database_that_cannot_be_read_returns_1_before_serve`
- `test_a_bind_failure_writes_the_address_and_returns_1`: a socket held by the test on a port; the real `serve` over HTTP.
- `test_the_diversion_is_exited_before_serve_is_called`: `--db` over stdio; the fake `serve` records, when it is called, that `sys.stdout` is the object it was before step 3 and that descriptor 1 reaches the file it reached before step 3, by the device and inode of `os.fstat(1)`.

`tests/console/test_progress.py`, the view fed scripted `ScanProgress` events with `at` values and a fixed width:
- `test_the_tutorial_folder_draws_three_lines_on_a_terminal`: the lines of `b_draw.out`, section 1, with the measured duration passed in.
- `test_off_a_terminal_a_line_comes_at_most_every_five_seconds`: the 98,210-file script of `b_draw.out`, section 2: ten progress lines, the index line, the summary.
- `test_the_rate_appears_only_after_a_second_of_compare`
- `test_the_index_phase_draws_no_count_and_its_elapsed_time_from_ticks`
- `test_a_later_start_draws_nothing_in_its_first_second`
- `test_the_share_reads_100_only_when_every_file_is_done`
- `test_a_later_start_whose_done_passes_its_total_writes_done_as_the_total`
- `test_the_bar_line_fits_each_width`: 80, 40, 24, 12, as `b_draw.out`, section 4.
- `test_a_stream_that_cannot_encode_the_blocks_draws_ascii`
- `test_a_dumb_terminal_is_drawn_as_plain_lines`
- `test_admission_is_set_by_the_first_index_or_done_event`
- `test_an_error_writing_the_stream_never_reaches_the_pass`: a stream that raises `BrokenPipeError`; `event` returns, and later writes are dropped.
- `test_durations_are_written_in_four_shapes`: 9.96 seconds among them, written `10s`.

`tests/console/test_output.py`
- `test_the_serving_line_in_each_form`: stdio `cli` and `verbs`, `--as ada`, `--read-only`; HTTP with both lists, one list, tokens, tokens and anonymous, anonymous alone.
- `test_everyone_holds_in_each_shape`: one level, one other path, several, an `APP`, a root with no row, and a restated row that is not counted.
- `test_the_summary_lines_and_the_skipped_lines`
- `test_the_terminal_is_detected_from_standard_error_and_term`
- `test_a_log_record_during_a_live_line_clears_it_and_draws_it_again`

`tests/console/test_logs.py`
- `test_warnings_from_every_vfs_logger_and_info_from_vfs_mcp_are_shown`
- `test_spec_5_and_spec_7_info_records_are_not_shown`: named for the two loggers, `vfs.storage.backends.local.watch` and `vfs.storage.backends.local.config`.
- `test_the_start_record_is_not_written_and_tells_the_run`
- `test_the_record_is_written_as_level_logger_message`
- `test_the_handler_is_removed_and_the_levels_put_back`

`tests/console/test_stdout.py`
- `test_no_refusal_and_no_start_writes_to_descriptor_1`: every argument list of `test_options.py` and a folder start, under `capfd`, leave `capfd.readouterr().out` empty but for `--help` and `--version`.
- `test_an_app_that_prints_at_import_and_in_its_factory_reaches_standard_error`: `print` and `os.write(1, ...)` in both, under `capfd` in the parallel suite; the out is empty and the err holds all four lines, as `d_divert/test_divert.py` shows; after the diversion `sys.stdout` is the object it was before.
- `test_the_package_never_prints`: a lint over `src/vfs/console/` that finds no `print(` and no `sys.stdout` but in `output.py`'s `divert_standard_output`, where it is flushed and replaced.

`tests/console/test_end_to_end.py`, child processes, `slow`:
- `test_vfs_serve_in_a_folder_answers_a_real_client_over_stdio`: the SDK's stdio client starts `Path(sys.executable).with_name("vfs")` with `["serve"]` in a folder of three files, lists one tool, `cli`, calls it with `{"command": "ls /"}`, and reads the two folders; standard error holds the header, the bar's last state, the summary and the serving line.
- `test_standard_output_over_stdio_holds_the_protocol_alone`: a raw child; four messages written and input closed; every line read from standard output parses as one JSON-RPC message, and their count is the count of requests.
- `test_vfs_serve_app_answers_a_real_client_over_http`: an `APP` module under `tmp_path`, `--transport http --anonymous` on a free port; the SDK's HTTP client lists and calls `cli`; the serving line names the address.
- `test_a_second_vfs_serve_in_one_folder_returns_1_while_the_first_serves`
- `test_sigterm_during_a_first_read_returns_0_and_frees_the_folder`: a folder of 20,000 files, the signal sent after the header line, then a second start that is not refused.
- `test_import_vfs_loads_no_console_module`: `python -c` in a child prints `"vfs.console" in sys.modules` as `False`.

`tests/lint/test_code_shape.py`: `LAYERS` gains `("vfs.console",)`, and the existing ladder tests hold it.

No storage changes, so there is no Postgres leg of its own. `test_db_url_is_passed_to_database_storage` gains a Postgres row under the `postgres` marker, deselected where `VFS_TEST_POSTGRES_URL` is unset.

## Scope

In:
- `src/vfs/console/`: `__init__.py`, `entry.py`, `options.py`, `folder.py`, `database.py`, `output.py`, `progress.py`, `logs.py`.
- `pyproject.toml`: the `[project.scripts]` table.
- `tests/console/`: the files above. `tests/lint/test_code_shape.py`: the rung.
- The documentation named below, in the cut that makes each sentence true.

Out, and where each stays:
- `serve`, its arguments, its log records and its stop: [spec 1](spec-1-serve-answers-mcp-over-stdio-and-http-each-call-as-its-caller.md), the start record's attributes and `served_address` among them (its decisions 14 and 34).
- The verb tools: [spec 2](spec-2-the-verbs-are-served-as-tools-at-a-second-address.md). The verifier: [spec 3](spec-3-the-token-verifier-takes-a-key-set-by-url-and-a-leeway.md).
- `LocalStorage`, the pass, its progress and its lock: [spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md), the attributes of `FolderInUseError` among them (its decision 4).
- The watcher and its records: [spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md), the words of its polling records among them (its decision 21).
- The write to the disk: [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md). The config file and `--read-only`'s mechanism: [spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md).
- A folder over HTTP, `--schema`, `--leeway`, an option for the log's level, a `--read-only` for a database: not built; each is additive (Choices to confirm).
- A Windows-specific console: the drawing writes no escape and falls back to ASCII; nothing more is built for Windows here.

## What the docs must say

The pages are not edited here. Each item names a sentence or a sample line that differs from what is decided, with the wording or the output that will be true. Line numbers are the pages' today.

1. **[The reference](../../documentation/reference/mcp-server.md), lines 33 to 38, the synopsis.** Add `[--poll]` to the folder form and write `--audience URL` for `--audience NAME`: `vfs serve [--dir FOLDER] [--read-only] [--poll] [--tools cli|verbs] [--as NAME]`, and `[--issuer URL] [--audience URL] [--jwks-url URL] [--public-key FILE]`.
2. **The reference, the options table, lines 50 to 64.** Add a row: "`--poll` | off | Compare the folder on a timer instead of watching it, for a folder on a network drive or where the system's watch limit is too low." Replace the `--issuer`, `--audience` row with two: "`--issuer` | none | The issuer whose tokens are accepted. Give it with `--jwks-url` or `--public-key`." and "`--audience` | the address of each tool list served | The address a token must be for. Left out, it is the public URL followed by `/mcp`, and by `/mcp/verbs` when the verb tools are served. Given, it may be repeated, and it must name every address served and nothing else." This is spec 1's item 21, taken on the side of a derived default. Add to the `--dir` row: "With no `--dir`, the command refuses to serve your home folder or the root of the disk; name either with `--dir` to serve it." Add to the `--authorization-server` row: "It may be repeated." and to `--allow-host` and `--allow-origin` nothing. Add to the `--transport` row: "A folder is served over stdio alone." Add to the `--read-only` and `--poll` rows: "For a folder alone." The `--tools` row, "Over HTTP both are served, each at its own address" (line 53), is built as written (decision 10), with two additions: "Given with `--transport http`, it is refused. A file system that offers no verb tool is served at `/mcp` alone." The `--db` row of the first table (line 45) adds: "A served folder's own `.vfs/storage.db` is refused; serve the folder with `--dir`."
3. **The reference, line 66.** "it writes its log there too" is true and leaves out which records. Add: "It shows warnings and errors, and one line for each tool call."
4. **The reference, line 75.** "A setting that cannot work is refused ... The command exits with status 2." Add: "A start that fails for another reason, such as a folder another server holds, a database that cannot be reached or a port that is taken, exits with status 1. A server that stops on its input's end or on Ctrl+C exits with status 0." And the two lines of a second server, under "Serving a Folder": "One server serves a folder at a time. A second `vfs serve` in the same folder stops at once:" followed by the two lines of decision 18. This also answers spec 4's item 7.
5. **The reference, line 94.** "It counts the files first, so the report can say how many are left." Buildable: "On a first start it counts the files first, so the report can say how many are left. A later start knows the count from the last one."
6. **The reference, lines 98 to 101 and 105 to 109, the two samples.** The bar moves once for every 5,000 files read, so a folder of 2,032 files never shows 1,240 of them. Buildable, for a larger folder, with figures in proportion to spec 4's measured rates:

   ```text
   vfs: indexing /home/ada/handbook
     ████████████░░░░░░░░  60,000 of 98,210 files  61%  1,104 files/s
   ```

   ```text
   vfs: indexing /home/ada/handbook
   vfs: indexing 55,000 of 98,210 files (56%)
   vfs: building the search index
   vfs: indexed 98,210 files into .vfs/storage.db in 7m 55s
   ```

   And after line 96 add: "The bar moves each time a batch of up to 5,000 files is written. When it is full, the command builds the search index, which it shows with the time it has taken and no count; on a first start that step is most of the time." This is spec 4's item 3 in the command's words. The sample at lines 68 to 73 stays as it is: three lines that a folder of 2,032 files prints in a terminal, and the serving line.
7. **The reference, line 103.** "It writes a plain line every few seconds instead." Buildable: "It writes a plain line at most every five seconds instead, and one line when it starts to build the search index."
8. **The reference, line 111.** "shows the bar only when there is enough to bring in that it takes time." Buildable: "shows the bar only when the check takes more than a second."
9. **The reference, line 117.** "**The server answers its first request when indexing is done.**" Buildable: "**The server answers its first request once every file has been read into the database.** It builds the search index after that, while it answers; until the index is built a search reads the files it does not cover, so its answers are the same, only slower. A client gives a server it starts a limited time to become ready, often 30 seconds, and a first read of tens of thousands of files can take longer than that. So for a large folder, run `vfs serve` once in a terminal, watch it finish, and stop it. The client's own start then finds the database in place and is ready in seconds." The `APP` row's "a function that takes no arguments and returns one" (line 47) is built as written: an `async` function is refused (decision 20). And in "The `vfs serve` Command", after the `APP` row's table, the sentence of decision 21: "`APP` is imported with the current folder first on Python's path, so it runs that folder's code as `python app.py` would. Run it only in a folder whose code you trust."
10. **The reference, "The Caller of a Served Folder", line 125.** Add: "Start with `--as NAME` to serve the folder to a person of that name, with `local_mcp` as the program acting for them."
11. **The reference, the polling and watch limit sentences that spec 5's items 4 and 6 ask for.** The words the server writes are decision 35's three WARNING lines and the command's polling line, and `--poll` is the option that asks for polling.
12. **[The tutorial](../../documentation/tutorials/serve-a-folder-over-mcp.md), lines 45 to 50.** Built as written. "in 0.1s" is a sample; the probe's tutorial folder wrote "in 0.2s" from spec 4's measured 0.24 seconds (spec 4's item 8). Line 56, "On a folder of thousands of files it fills as the files are read": buildable as "On a folder of tens of thousands of files it fills in steps of up to 5,000 files as they are read". Line 84, "is ready at once": buildable as "is ready within a second or two".
13. **[Serve Many People over HTTP](../../documentation/how-to/serve-many-people-over-http.md), lines 118 to 126.** The command gives one `--audience`, `https://files.example.com/mcp`, and serves both lists once spec 2 lands, which decision 10 refuses. Buildable: drop the `--audience` line, so the command derives both addresses, and add after it: "The command takes the audiences from `--public-url`: a token for the `cli` tool is for `https://files.example.com/mcp`, and one for the verb tools is for `https://files.example.com/mcp/verbs`. It names the issuer as the server a client signs in at, unless `--authorization-server` names another." The same holds for the Python program of Step 4, whose verifier needs both audiences or `tools="cli"`, which is spec 1's item 4.
14. **The how-to, lines 112 to 114.** The printed line follows the Python program, which prints nothing (spec 1's item 2). Buildable: move it under the command of line 121, as `vfs: serving https://files.example.com/mcp (cli) and /mcp/verbs (verbs), callers named by tokens from https://login.example.com/; everyone holds none at /`, and say of the program that it logs its start on the `vfs.mcp` logger.
15. **The how-to, Step 8, lines 170 to 175.** Built as written for the command, which shows these records on standard error in this format. Add: "`vfs serve` writes them to standard error. A program that calls `serve` shows them once it sets up logging."
16. **[Connect an MCP Client](../../documentation/how-to/connect-an-mcp-client.md), the table of causes, lines 151 to 159.** Add two rows. "The server fails to start, and its log says the folder is already served by another process | Another session of the client, or a server you started, serves the same folder | Stop the other server or close the other session, or serve another folder." And replace "The agent sees the wrong files, or a `.vfs` folder appears somewhere you did not expect" with "The agent sees the wrong files, a `.vfs` folder appears somewhere you did not expect, or the server's log says the current folder is your home folder" and the fix "Name the folder with `--dir`".
17. **Connect an MCP Client, line 33.** "This command fetches VFS and runs it, and works from any folder." Add: "The first run downloads VFS and what it needs, which can take longer than a client waits for a server to start; run the command once in a terminal first."
18. **The reference, the new section that the exit codes need.** Under "The `vfs serve` Command", a table of decision 34's three statuses.
19. **Docstrings.** `main`, `ServeOptions`, `ProgressView`, `Output`, `Terminal` and `install_logging` each say what their decision says, with no reference to this document. `vfs.console` is not exported from `vfs`, so the docs export (`scripts/docs.sh export`) names `main` on no page unless the reference links it; the build runs `scripts/docs.sh check`, and the reference page's command section is the page that names the console script.

## Earlier decisions this reverses

- The reference page's sentence "The server answers its first request when indexing is done" (line 117), read and accepted on 2026-12-08 as the target behaviour: the server answers once every file is a row, and builds the index while it answers (decision 15).
- The research memo's point 15, "the command's first shape", which the plan already marks superseded; nothing of it is carried but the names `--db`, `module:name`, `--as` and `--anonymous`, which the pages chose.

## Not checked

- Python 3.11 and 3.12 for the amended help. The help was run on 3.13.18 (`a_parser.out`, `c_amended.out`) and on 3.14.6 with and without colour (`c_amended.out`); the review ran the first text on 3.11 to 3.14.
- The console script itself. No `[project.scripts]` exists to install, so `which vfs`, `uvx --from vfs-py vfs serve` and the script's `sys.path[0]` were not run; the last is the documented behaviour of a script installed by an installer and was not read in `pip`'s or `uv`'s source.
- How long `uvx --from vfs-py` takes on a first run against a client's 30 seconds. Nothing was downloaded.
- The drawing on a real terminal. `b_draw.py` produced the frames as strings; no TTY, no narrow terminal, no Windows console and no `TERM=dumb` session was drawn on. The column width of `█` and `░` was taken as one.
- Every figure of decision 15 is spec 4's, measured on one machine and scaled. No start of `vfs serve` was timed, since nothing is built.
- Whether a write through vfs during the first `rebuild` waits past SQLite's busy timeout. The index pass's transactions were not read. Spec 5 already runs index passes beside the verbs (its decision 17); the first `rebuild` of a first read is the longest of them.
- That spec 5's watcher, started as a task, delivers its first progress events before `start` returns, as decision 9 of spec 5 says it runs the pass inside its task. Nothing was run.
- The SDK's diversion of descriptor 1 was read (`mcp` 2.3.0, `stdio.py:162-180`), not run beside the command's own diversion; that the two hand descriptor 1 to each other cleanly at step 9 was reasoned, not run.
- Specs 1, 2 and 3 were read at the decisions named under Builds on and their "What the docs must say"; specs 4, 5, 6 and 7 at their decisions, Cost and choices where they name the command, and again after they were brought to this spec: spec 1's decisions 14 and 34, spec 4's decisions 2 and 4, spec 5's decision 21, spec 6's decision 33 and spec 7's decisions 30 and 31. The reviews of specs 2 and 3 were read only where they name the command, and they name it nowhere.
- `pytest-xdist` and `capfd` together were run for the diversion alone (`d_divert.out`, two workers and none), in a probe outside the suite's `conftest.py`; the suite's own configuration was not run with it.
- Whether a client that pipes standard error and does not read it exists among the clients of study 05 was not read; such a client would fill the pipe and block the event loop at the next progress line or call record.
- The check of decision 19 on Windows, where `realpath` and a `.vfs` on another drive were not run; `c_amended.out` is Linux alone.

## Choices to confirm

1. **When the first request is answered** (decision 15). Taken: when every file is a row, the start of the index phase. The others: after the index is built, as the reference says, which fails every client's start on a first read of more than about 6,000 files; and at once on a later start, from the database as it stood at the last stop, which answers before a changed file is brought in and, after a first read that was stopped, answers "not found" for files not yet read. Taken because no answer it gives is wrong and it moves the client's limit five times further; it is the cheaper to reverse toward the page's side, which only waits longer.
2. **`--audience` must name exactly the addresses served** (decision 10). Taken: refuse an audience that is no address and an address with no audience. The other: serve only the lists whose addresses the given audiences name, which keeps the how-to's command working as written and makes `--audience` choose the lists. Taken because refusing can later be relaxed, and a silent narrowing could not later be made strict without breaking a working start.
3. **The home folder and the root are refused without `--dir`** (decision 13). The other: serve them. Lifting the refusal later is additive.
4. **The package is `vfs.console`** (decision 2). The others: `vfs.cli`, `vfs.command`, `vfs.__main__`. A rename before release changes one line of `pyproject.toml`.
5. **`argparse`, not `click`** (decision 4).
6. **A stop returns 0 at every step** (decision 17). The other: 130 or 143 for a stop before the server answered, as an interrupted command often returns.
7. **The log shows warnings, errors and the `vfs.mcp` records, with no option to change it** (decision 28). The other: a `--log-level` option, or the INFO records of every logger. Adding an option later is additive.
8. **A folder is served over stdio alone** (decision 9). The other: a folder over HTTP, which would put one machine's folder and its `local_mcp` posture behind a network address. Admitting it later is additive.
9. **`--read-only` is for a folder alone** (decision 9). The other: `permissions="read"` for `--db` too. Additive later.
10. **`--db` opens a file that exists** (decision 19). The other: make the file, as `SQLiteStorage` would. Additive later.
11. **An async factory is refused** (decision 20). Taken: a plain function alone, as the reference says (line 47). The other: admit an `async def` and await its result. Taken because it is the side cheaper to reverse: admitting it later breaks no `APP`, while refusing it after admitting it would; and a posture is a stored row, set once, so no host needs a coroutine at each start.
12. **The command closes the file system of an `APP`** (decision 23). The other: leave it to the host's module.
13. **Four cuts** (decision 36). The other: one landing after all seven specs. Taken because the two sides of the plan do not wait for each other and the command is the only end-to-end proof of either.
14. **No `--schema` and no `--leeway`** (decision 9). Each is additive.
15. **A failed start pass before admission returns 1** (decision 14). The other: serve the database as it stands and log the failure, which after a failed first read serves a part of the folder as if it were whole.
16. **The serving line waits for the end of the start pass in the folder form** (decision 27). The other: write it at admission, which puts it before the summary line, unlike every page, and before `finish` has set what everyone holds.
17. **A single-valued option given twice keeps its last value** (decision 9). The other: refuse it, which `argparse` does not do by itself.
18. **`--tools` is refused over HTTP, and both lists are served there** (decisions 9 and 10). Taken: the reference's row (line 53). The others: honour it, serving one list over HTTP; or accept and ignore it. Taken because the page is the accepted behaviour and an ignored option misleads; honouring it later is additive.
19. **A served folder's database is told by its place, a `.vfs` holding `lock`** (decision 19). The others: open the file read-only and look for `vfs_local_files`, which opens a database before the refusal is known and refuses a moved copy that harms no folder; or admit it with a stated consequence. Lifting the refusal later is additive.

## One line

`vfs serve` is `vfs.console:main` on the standard library's parser: in a folder it opens `LocalStorage`, loads the config, starts the watcher, draws only what the pass measures on standard error, answers once every file is a row and builds the index while it answers, and in the database form it opens `--db` or imports `module:name` and serves it over stdio or HTTP with a verifier whose audiences are the addresses it serves, keeping standard output for the protocol alone and exiting 0, 1 or 2.
