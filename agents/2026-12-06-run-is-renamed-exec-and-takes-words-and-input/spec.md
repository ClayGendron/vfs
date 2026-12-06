# The verb `run` is renamed `exec`, takes words, input, a directory and an environment, and answers with two streams and an exit status

Written on 2026-12-06, reviewed "Fit to build" in [the spec review](reviews/2026-12-06-spec-review.md), and amended before the build with that review's nine Low findings (L1 to L9), each now said in the decision, the test or the page it names. It was checked against the branch `run-is-renamed-exec-and-takes-words-and-input` at `a8861e6e`, whose tree is the tree of `origin/dev` at `57c61c88`; every `path:line` below is read there. It is the first cut of [the `exec` spec](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), and builds only that spec's decisions 1, 2, 3 (its third row), 7 and 9 with its rulings 3, 4, 5, 9, 10 and 11, for a path that a mounted storage serves. Roadmap decision D63 (`context/standards/roadmap.md:1274`) kept one verb that runs a tool; that spec renames it and widens it, and this cut is the rename and the new shape. The other cuts each have a spec of their own, named under Scope.

## The outcome wanted

A caller runs the thing at a path with words, and reads what it printed and how it exited.

```python
answer = fs.exec("/tools/geocode", ["--q", "Paris"])
answer.stdout, answer.stderr, answer.exit_code      # ("48.85 2.35\n", "", 0)
fs.exec("/tools/upper", stdin=b"hi")                # input connected
fs.exec("/tools/geocode", arguments={"q": "Paris"}) # the same call as ["--json", '{"q": "Paris"}']
```

`fs.run` no longer exists on any face. A storage that declares the capability `exec` is asked, as a storage that declares `run` is asked today; it is handed the words, the object, the input, the directory and the environment. A path that nothing serves answers what `run` answers today, `vfs.unsupported`, now with exit status 126. Every answer of `exec` is an `ExecResult`, refusals included, so a caller reads `exit_code` without asking what kind of result came back.

## Builds on

- **The routed verb `run`, built on `dev`.** `run(path, *, arguments=None, authority=None)` checks its arguments (`src/vfs/base.py:1826`), routes to the one mount that holds the path (`src/vfs/base.py:1829`, `:1959`), and calls the storage's method when the storage is a `SupportsRun` (`src/vfs/base.py:3088`). The mount's declared capabilities decide whether it is asked (`src/vfs/base.py:2891`). The storage judges the caller itself; the gate asks no permission map for it (`src/vfs/base.py:1821`).
- **The result of a line, built on `dev`.** `LineResult` is a `Result` with `stdout: str`, `stderr: str` and `exit_code: int`, whose `success` says the line ran to its end and whose `exit_code` says how its commands fared (`src/vfs/shell/host.py:156`). Its refusals carry exit status 2 (`src/vfs/shell/host.py:205`), and its other statuses are 124, 130 and 137 (`src/vfs/shell/host.py:176`). `ExecResult` follows its shape.
- **The parameter table, built on `dev`.** One row per parameter of every verb, read by the ingress gate and pinned to each signature (`src/vfs/params.py:180`, `tests/test_params.py:33`).
- **The rulings of 2026-12-06**, tabled as rulings 47 to 60 in [the write-up of the rulings](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md). This cut carries rulings 50 (the name), 51 (words, with an object as sugar), 55 (a storage may serve `exec`; the protocol stays, renamed), 56 (a call sent twice runs twice) and 57 (`exec` is listed with the verbs served over MCP).
- **Nothing unbuilt.** This cut waits for no other work. The later cuts build on it.

## Terms

- **Words**: the argument strings handed to the thing, as a shell hands `argv` to a program, without the program's own name.
- **Connected input**: `stdin` given as bytes, an empty `b""` included. `stdin=None` leaves the input unconnected.
- **Exit status**: an integer from 0 to 255 that says how the thing fared, as a shell's `$?` does.
- **Lift**: turning a plain `Result`, such as a refusal made before anything ran, into an `ExecResult` with empty streams and an exit status.

## What the code does today

- `run` is one of the 25 names of `Op` (`src/vfs/ops.py:57`), alone in `EXEC_OPS` (`src/vfs/ops.py:100`), at the rung `read` (`src/vfs/ops.py:184`), whose docstring says it "waits for its own axis" (`src/vfs/ops.py:197`). Its default projection is `("path",)` (`src/vfs/results/projection.py:61`).
- Its parameter rows are `path`, `arguments` (a `dict`) and `authority` (`src/vfs/params.py:417`). There is no row for words, input, a directory or an environment, and no parameter kind for a mapping of strings (`src/vfs/params.py:37`).
- `SupportsRun.run(*, path, arguments=None, authority=None) -> Result` is the storage protocol (`src/vfs/storage/protocol.py:469`), in the family table that derives a storage's capabilities (`src/vfs/storage/protocol.py:790`), and exported from `vfs.storage` (`src/vfs/storage/__init__.py:25`, `:51`). No storage under `src/` implements it: the database storage does not declare it, so the default file system answers `vfs.unsupported` at every path (`tests/base/test_gates.py:177`).
- The four faces are `AsyncVirtualFileSystem.run` (`src/vfs/base.py:1812`), `VirtualFileSystem.run` (`src/vfs/sync.py:634`), `AsyncSession.run` (`src/vfs/session.py:420`) and `Session.run` (`src/vfs/sync_session.py:360`). Each returns a plain `Result`.
- **The rebase drops a result's own type.** `Result.with_mount` builds a new plain `Result` from the four envelope fields and the extras (`src/vfs/results/envelope.py:519`, `:541`), and so does `without_mount` (`src/vfs/results/envelope.py:551`). Run on 2026-12-06 ([the probe](probes/what-the-routed-run-keeps-of-a-storage-answer.py), [its output](probes/what-the-routed-run-keeps-of-a-storage-answer.out.txt)), EXECUTED: a storage mounted at `/tools` answered `run` with a `Result` subclass carrying `stdout`, `stderr` and `exit_code`, and the caller received a plain `Result` with no `stdout`; `with_mount("/m")` and `with_mount("/")` each returned a plain `Result`, and `model_copy` kept the subclass.
- Run in the same probe, EXECUTED: on a default file system `run("/tool")`, `run("tool")` and `run("/.vfs/bin/x")` each answered one `vfs.unsupported` naming the root mount's path `/`; with the storage mounted, `run("tools/x")` was routed as `/tools/x`, since every verb makes a path absolute from the root (`src/vfs/paths.py:530`).
- No policy step, action log or tool list exists under `src/` to carry the verb's name: `RunStep` is named only in the planned-API pages (`documentation/reference/planned-api/policies-and-steps.md:93`, `:95`; `documentation/reference/planned-api/index.md:31`), and `src/vfs/mcp/` holds only `auth.py`.

## The problem

The verb that runs the thing at a path has the wrong name, takes only a typed object, takes no input, no directory and no environment, and answers with no streams and no status. Ruling 50 names it `exec`; ruling 51 makes words its native shape; the parent spec's decision 1 gives it input, a directory, an environment, two streams and an exit status. Every later cut (a stored script, a stored WebAssembly program, the shell's `PATH` search, a host tool, a tool of a connected MCP server) is written against that shape, so it is built first and alone. And today a storage that did answer with streams would have them dropped on the way back, because the rebase makes every answer a plain `Result`. At the reference deployment's 150,000 verb calls a day, the share that are `exec` is not known; each is one gated call to one storage, and the kernel adds no statement to it.

## Decisions

1. **The verb is `exec` on the four faces, and `run` is removed with no alias.** The signatures are `AsyncVirtualFileSystem.exec(path: str, args: tuple[str, ...] | list[str] = (), *, arguments: dict[str, Any] | None = None, stdin: bytes | None = None, cwd: str = "/", env: Mapping[str, str] | None = None, authority: Authority | None = None) -> ExecResult` and the same on `VirtualFileSystem`, synchronous; `AsyncSession.exec` and `Session.exec` take the same parameters without `authority`. `args` is the one positional parameter after `path`, as the parent spec's decision 1 writes `exec(path, args=(), ...)`; it is typed as a tuple or a list so that a type checker refuses a bare string, which the gate refuses too. The reason for no alias: the design is pre-release (`AGENTS.md`, "Project stage"), and an alias would be a second name for the gate, the log and the policy to know.
2. **`exec` takes `run`'s place in the vocabulary.** `Op` holds `"exec"` where it held `"run"`, between `traverse` and `grant`, so the verb order is unchanged and `ALL_OPS` keeps 25 members. `EXEC_OPS` keeps its name and holds `{"exec"}`: the parent spec's decision 2 renames "`EXEC_OPS`, as named", and the class's name already says what it holds. `VERB_RUNGS["exec"]` is `Needs("read")`, and its docstring says that `read` is the floor every kind shares, that a storage that serves `exec` judges its caller itself, and that the rung of a tool is its server's (the parent spec's ruling 6, built by a later cut). The default projection `"exec": ("path",)` replaces `"run"`'s. `exec` stays out of `DEVELOPER_OPS`, so any tool list built from `ALL_OPS - DEVELOPER_OPS` carries it (ruling 57).
3. **The parameter table holds seven rows for `exec`.** `path` (kind `path`, required, "the thing to run, a full path that is never searched for"); `args` (kind `str_seq`, not nullable, default `()`, "the words handed to it, without its own name"); `arguments` (kind `dict`, "an object for a thing with a schema; the same call as the words --json and the object as JSON"); `stdin` (kind `bytes`, "the input; None leaves it unconnected and b'' connects it empty"); `cwd` (kind `path`, not nullable, default `"/"`, "the directory it runs in, a path of the whole file system"); `env` (a new kind `str_map`, "its environment, names to values; None hands none"); and `authority`. The reason: the table is the one ingress contract every verb has, and the signature drift test pins it (`tests/test_params.py:33`).
4. **The gate refuses five shapes with `vfs.invalid`, before any storage is called.** Each message is decided, so a caller and a test read the same words.

| Sent | Message |
|---|---|
| `args` and `arguments` both, with `args` not empty | `exec takes words in args or an object in arguments, not both` |
| an item of `args` that holds `\x00` | `exec args items must not hold a NUL character` |
| `env` that is no mapping, or has a key or value that is no string | `exec env must be a mapping of strings to strings, got <type>` |
| an `env` name that is empty or holds `=` or `\x00` | `exec env names must be non-empty and hold no '=' or NUL character, got <the name, first 32 characters>` |
| an `env` value that holds `\x00` | `exec env values must not hold a NUL character` |

`<type>` is the type name of `env` when it is no mapping, and otherwise of the first key or value that is no string. The name is shown as the existing `_shown` helper shows text, its first 32 characters in `repr`. A wrong type of `args`, `arguments`, `stdin` or `cwd` is refused by the existing kind checks with their existing messages (`src/vfs/params.py:638`). The NUL and `=` rules are POSIX's: no word and no environment entry of any process can hold them, so a storage that hands them to a real program would fail or cut them, and one answer at the gate is better than one per storage. Refusing them now and admitting them later is additive. An `arguments={}` beside empty `args` is admitted: an empty object is an object.
5. **No bound is put on the words, the input or the environment at the gate.** They are in the caller's memory before the call, the kernel stores none of them and adds no statement for them, and `AGENTS.md` forbids a designed cap no external system imposes. A storage that holds them, or the tools directory with its own declared ceilings (the host-tool spec's decision 14), bounds what it holds.
6. **`path` resolves as every verb's path does, and `cwd` never joins it.** `path` passes `resolve_path` (`src/vfs/paths.py:400`) and is made absolute from the root, so `exec("tool")` runs `/tool`, as `run("tool")` routes today. The parent spec's decision 1 makes `path` a full path that is never searched for; joining it to `cwd` would give `exec` a rule no other verb has, and the search for a name belongs to the shell's later cut. `cwd` passes `resolve_path` too; a `cwd` it refuses answers `vfs.invalid` with the message `exec cwd: <the reason resolve_path gives>`, and nothing is dispatched. The `cwd` check runs in `AsyncVirtualFileSystem.exec` directly after `_gate_params` and before `_route_single`, so a refused `cwd` is `vfs.invalid` on a closed kernel and at a path no storage serves, as every argument refusal is; the storage is handed `cwd` as the resolved `Path`. Whether `cwd` exists, or is a directory, is not checked: only a storage knows, and the gate does not ask whether a path exists (`src/vfs/base.py:2888`).
7. **The storage protocol is renamed `SupportsExec`, and is handed everything as decided here.**

```python
@runtime_checkable
class SupportsExec(Protocol):
    async def exec(
        self,
        *,
        path: Path,
        args: tuple[str, ...] = (),
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: Path,
        env: dict[str, str] | None = None,
        authority: Authority | None = None,
    ) -> ExecResult: ...
```

The kernel passes every keyword on every call. `path` is rebased to the storage's own coordinates, as every routed path is. `args` is a new tuple of the caller's words, so the storage cannot change the caller's list. `arguments` is the caller's object as given, and is not turned into words, nor words into an object: the kernel holds no schema to bind them by, and the binding is behind the verb (ruling 51; the host-tool spec's decisions 6 to 8). It is not copied: a shallow copy would leave every nested value shared, so it would protect the caller's object only in part, and a deep copy of an object the kernel never reads is a cost with no rule behind it; the protocol's docstring says instead that a storage reads `arguments` and does not change it. `args` and `env` are copied because the gate reads them, and the copy is what it reads (As built, L1). `stdin` is passed as given, so `None` and `b""` stay apart. `cwd` is the kernel's full path and is not rebased: it names the directory a relative word means in the caller's namespace, which a `cwd` outside the mount could not be rebased into, and a host tool's context resolves its paths in that same namespace (the host-tool spec's ruling 1). `env` is a new `dict` of the caller's mapping, or `None`. The family table maps `SupportsExec` to `{"exec"}`, and `vfs.storage` exports `SupportsExec` in `SupportsRun`'s place.
8. **The protocol's docstring states four obligations of a storage that declares `exec`.** (a) `arguments` is the same call as the words `("--json", <the object as JSON>)`: a storage that binds words to a schema answers both alike, and one that has no schema for the thing answers `vfs.invalid` and runs nothing (the parent spec's decision 7). (b) A storage, or a thing it serves, that takes no input answers connected input with `vfs.invalid` and exit status 2 and runs nothing; unconnected input is never refused. (c) It judges the caller's rights at the path itself, as a storage that serves `run` does today. (d) It runs the thing once for each call it is sent: `exec` takes no request key in 0.1.0 (ruling 56).
9. **A storage that takes no input refuses connected input; it does not drop it.** Dropping input silently, as a Unix program that never reads its standard input does, loses data the caller sent on purpose; refusing it is what the host-tool spec's decision 8 does for a tool with no property to bind input to, so both kinds of thing answer alike; and a refusal can be relaxed later without breaking a caller, where a silent drop cannot be made a refusal without breaking one. The kernel cannot tell which storage takes input, so this is the storage's obligation (decision 8 b), and the kernel's part is to pass `stdin` through unchanged.
10. **`ExecResult` is a `Result` with two streams and an exit status.** It lives in a new module, `src/vfs/results/execution.py`, beside the envelope it extends, and is exported from `vfs.results` and from `vfs`. Its fields: `ops: tuple[str, ...] = ("exec",)`; `stdout: str = ""`, what the thing wrote to standard output; `stderr: str = ""`, what it wrote to standard error; `exit_code: int = Field(0, ge=0, le=255)`, its exit status. `success` keeps the envelope's meaning: no fatal error, which here means the thing was run; a thing that ran and exited 1 is `success=True, exit_code=1`, as `subprocess.run` and `LineResult` keep a program's exit apart from the call's failure. `to_str` prints `stdout`, then `stderr`, then, when there are any, a newline and the facts, exactly as `LineResult.to_str` does (`src/vfs/shell/host.py:186`). A storage that builds an `ExecResult` with a status outside 0 to 255 raises `ValidationError`, a fault in the storage, as any malformed result is. It keeps the type through `to_payload` and `ExecResult.from_payload`.
11. **The streams are text, decoded as UTF-8 with invalid bytes replaced, as a line's are.** The parent spec's decision 1 says the result holds the two streams "as a line's result does", and a line's are `str` (`src/vfs/shell/host.py:171`). A model, a renderer and the MCP wire read text, and a caller handles `cli` and `exec` alike. Bytes would keep binary output whole, but on the wire they are base64 (`src/vfs/models/entry.py:457`), which a model reads as noise. Adding a bytes form beside the text later is additive; changing the type of `stdout` later is not. This is choice 1 below.
12. **Every answer of `exec`, on every face, is an `ExecResult`, through one lift.** `exec_result(result: Result) -> ExecResult` in `src/vfs/results/execution.py` returns an `ExecResult` unchanged, except that one with a fatal error and `exit_code` 0 has its `exit_code` set from the first fatal error's kind, so a failed call never reports status 0. A plain `Result` becomes an `ExecResult` with the same `ops`, `observations`, `errors`, `next_after` and extras, empty streams, and `exit_code` 0 when it succeeded or the status of its first fatal error's kind when it did not. The lift drops a plain result's extras named `stdout`, `stderr` and `exit_code`; the streams are empty and the status is read from its errors as decided. A result of any other subclass whose own type declares fields named `stdout`, `stderr` or `exit_code`, a `LineResult` among them, keeps those three, since a storage that answered with streams meant them to reach the caller; its other own fields are not carried, a status of 0 on a failed call is still read from its first fatal error, and a status outside 0 to 255 raises `ValidationError`, a fault in the storage as decision 10 says. The router lifts its own refusals and the storage's answer. Each face's `exec` returns `exec_result(...)` of its whole answer, so the synchronous facade lifts what its shared `_result` returns, its own two refusals included (`src/vfs/sync.py:750`, `:752`); the async session lifts its closed refusal (`src/vfs/session.py:467`) and the router's answer; and the synchronous session lifts what its own `_result` returns, its closed refusal (`src/vfs/sync_session.py:396`) and the facade's two refusals included. A storage that still returns a plain `Result` is therefore read as a thing that ran and printed nothing, or as the refusal its error names. One function and no second copy of the rule.
13. **The exit status of a refusal is read from its error kind, and its dotted parents.**

| Kind | Status | Why |
|---|---|---|
| `vfs.invalid` and its children | 2 | words or a shape the call refuses, bash's status for a usage error, as a refused line answers |
| `vfs.not_found` | 127 | nothing found at the path, bash's "command not found" |
| `vfs.timeout` | 124 | the deadline passed, as a line answers |
| `vfs.cancelled` | 130 | cancelled, as a line answers |
| `vfs.budget_exhausted.authority` and its children | 126 | the caller's rights could not be resolved, so nothing ran |
| `vfs.budget_exhausted` and its other children | 137 | a budget ended the run, as a line answers for a budget spent while it runs |
| every other kind | 126 | found and not run: refused for rights, unsupported, closed, unavailable |

The function is `exit_status(kind: ErrorKind | str) -> int` in the same module. In this cut the kernel itself makes three of these: 2 for a refused argument, 126 for `vfs.unsupported` where nothing serves the path and for a closed kernel or facade, and 2 for a closed session, whose refusal is `vfs.invalid` (`tests/test_sync.py:868`). The rest arrive only from a storage. A status a storage sets on its own `ExecResult` is kept, 1 to 255 included.
14. **Where nothing serves the path, the answer is unchanged but for its type and status.** `vfs.unsupported`, naming the mount's path, from the capability gate, with the storage never called, now as an `ExecResult` with exit status 126. This holds beneath the meta root: `exec("/.vfs/bin/paint")` on a default file system is `vfs.unsupported` and not judged by the path grammar, as `run`'s is today (`tests/base/test_gates.py:515`). The kernel did not look for anything at the path, so it cannot say that nothing is there (127); it knows that nothing it holds can run there (126). When a later cut has the kernel run a stored file, a missing file answers 127 from that cut.
15. **The rebase keeps a result's own type and fields.** `Result.with_mount` and `Result.without_mount` return `Self`, built by `self.model_copy(update={...})` with a new list of observations, the rebased errors and the rebased `next_after`, where today they build a plain `Result` (`src/vfs/results/envelope.py:519`, `:541`, `:551`). The rows, errors, extras and listing key are exactly those of today; only the type and the subclass's own fields now survive, which the probe shows they do not. Without this, a storage's streams are lost on the way to the caller whatever the verb does, so it is part of this cut, and `LineResult` gains the same property.
16. **A call is sent to the storage once.** The kernel never retries `exec`, has no request key and does not merge two equal calls; two calls run twice (ruling 56). The verb's docstring says so.
17. **A mount masks the verb as `deny_ops={"exec"}`.** After the rename, `"run"` is a name the kernel does not know; `validate_deny_ops` accepts such names by design (`src/vfs/mounts.py:185`), so `deny_ops={"run"}` masks nothing. Pre-release, nothing is migrated.
18. **`base.py`'s entry in `MODULE_LINE_BASELINE` is raised by the exact lines `exec` adds, in the same commit** (ruling 74; `tests/lint/allowlist.py:31`). The result type and the lift get a module of their own because four faces and the protocol share them, not to meet a count. Every other module touched stays under the ceiling of 1,000 lines.

## Cost

- **Per verb call.** The gate checks each word and each environment entry once, in Python: O(number of words + number of entries + their characters). The kernel makes one capability check and one call on one storage, and issues no statement. At the reference deployment's 150,000 verb calls a day, even if every call were `exec`, this is 150,000 bounded in-memory checks; the share is not known.
- **The rebase, on every routed verb.** `model_copy` with an update replaces a constructor call that copied the same fields; the rows rebased and the list built are the same, O(rows) as today. No verb's statement count changes.
- **No lock, no index work, no batch path.** `exec` reads and writes nothing in the kernel's tables; what a storage does is that storage's cost.

## Left as it is

- **`LineResult`** keeps its own three fields and is not made a subclass of `ExecResult`: `isinstance(line, ExecResult)` would then say a line is a run of one thing. Whether the two share a base is an ownership question for the shell's `PATH` cut, which is the first place a line calls `exec`.
- **The specs under `agents/` that name `run`, `SupportsRun` or `RunStep`** (the policy spec, the action-log spec, the host-tool spec, the MCP directory spec, the conformance-battery spec, the spec that orders the verbs on every face, and others) keep their text. The parent spec lists what it reverses; each is read against this rename when it is next opened.
- **`context/standards/roadmap.md:130` and `:1274`** keep their text: `context/` takes no new work (`AGENTS.md`, "Development process and project knowledge").
- **The OAuth scope `"run"`** in `tests/test_authority.py:389` and `tests/mcp/test_auth.py:72` is a token scope string, not the verb, and is not renamed.
- **The ranking corpus** under `tests/fixtures/ranking/` names `SupportsRun` and `EXEC_OPS` in its documents; it is fixed text that the ranking tests score, and is not renamed.
- **`RunnerStorage`**, the test double that serves the verb (`tests/support/base_doubles.py:373`), keeps its name: a runner is still a thing that runs, and the parent spec's probes import it.

## Tests

Written before the code, each seen failing first. Each counts or compares a state, never a clock.

New, in a new file `tests/base/test_exec.py` (the routing and the lift):
- `test_exec_hands_the_storage_every_keyword_as_decided`: a `RunnerStorage` at `/tools` records exactly one call, `("exec", {"path": "/x", "args": ("a", "b"), "arguments": None, "stdin": b"", "cwd": "/work", "env": {"K": "v"}})` for `exec("/tools/x", ["a", "b"], stdin=b"", cwd="/work", env={"K": "v"})`; `args` is a `tuple` and is not the caller's list; `env` is not the caller's mapping.
- `test_unconnected_and_empty_input_reach_the_storage_apart`: two calls record `stdin` as `None` and as `b""`.
- `test_arguments_reach_the_storage_as_given_and_no_words_are_made`: one call records `args == ()` and `arguments == {"q": "Paris"}`.
- `test_the_storage_streams_and_status_reach_the_caller_through_a_mount`: a storage answering `ExecResult(stdout="out\n", stderr="err\n", exit_code=3)` at `/tools` gives the caller an `ExecResult` with those three values, `success is True`, and paths rebased to `/tools/...`.
- `test_a_plain_result_from_a_storage_is_lifted`: a storage answering a plain successful `Result` gives `ExecResult` with exit 0 and its rows kept; one answering a plain `vfs.not_found` gives exit 127.
- `test_a_failed_storage_answer_never_reports_status_zero`: an `ExecResult` with a fatal `vfs.permission_denied` and exit 0 reaches the caller with exit 126.
- `test_exec_where_nothing_serves_the_path_is_unsupported_with_status_126`: on a default file system, for `/tool`, `tool` and `/.vfs/bin/paint`, one `vfs.unsupported` each, exit 126, empty streams, an `ExecResult`.
- `test_a_call_sent_twice_runs_twice`: two equal calls record two storage calls.
- `test_every_face_answers_exec_with_an_exec_result`: the async router, the sync facade, the async session and the sync session each answer `ExecResult` for a served path, for an unsupported path (126), and closed (126 for the router and the facade, 2 for each session); the synchronous facade's own-loop refusal is exit 2; and the sync session over a closed facade answers an `ExecResult` with exit 126.

New, in `tests/test_params.py`:
- `test_exec_refuses_words_beside_an_object`, `test_exec_refuses_a_nul_in_a_word`, `test_exec_refuses_a_bad_environment`: `param_violation("exec", ...)` returns each message of decision 4 word for word, five messages in all, and `None` for `arguments={}` with no words.
- Five entries added to `GARBAGE` (`tests/test_params.py:260`), one per row of decision 4, plus `args="abc"`, `stdin="x"` and `cwd="/a\x00b"`: each is `vfs.invalid` with zero storage calls, through `test_garbage_classifies_invalid_with_zero_dispatch`.
- `test_exec_refusals_carry_exit_status_2`: three of those calls answer an `ExecResult` with exit 2.

New, in a new file `tests/results/test_execution.py`:
- `test_exit_status_reads_the_kind_and_its_parents`: every member of `ErrorKind` maps to the table of decision 13; `vfs.invalid.unindexable_pattern` to 2, `vfs.budget_exhausted.truncated` to 137, `vfs.budget_exhausted.authority` to 126, an unknown `vfs.unavailable.dns` to 126; every member checked, 26 on `dev`.
- `test_the_rebase_keeps_a_subclass_and_its_fields`: an `ExecResult` with streams, through `with_mount("/m")`, `with_mount("/")` and `without_mount("/m")`, keeps its type and its three fields; rows and errors equal those a plain `Result` gets today.
- `test_an_exec_result_prints_its_streams_then_its_facts`: `to_str()` equals `"out\nerr\n"` with no error, and equals `LineResult(stdout="out\n", stderr="err\n", errors=[...]).to_str()` with one.
- `test_an_exec_result_survives_the_payload`: `ExecResult.from_payload(r.to_payload()) == r`.
- `test_an_exit_status_outside_a_byte_is_a_fault`: `ExecResult(exit_code=256)` and `exit_code=-1` raise `ValidationError`.

New, in `tests/test_ops.py`:
- `test_run_is_gone_from_every_face_and_table`: no attribute `run` on the four faces, `DatabaseStorage` or `SupportsExec`; `"run"` not in `get_args(Op)`, `PARAMS`, `VERB_RUNGS` or `KNOWN_FUNCTIONS`; `vfs.storage` has no `SupportsRun`. Eleven absences counted: `run` on the four faces, `DatabaseStorage` and `SupportsExec`; `"run"` in `get_args(Op)`, `PARAMS`, `VERB_RUNGS` and `KNOWN_FUNCTIONS`; `SupportsRun` in `vfs.storage`.
- `test_exec_sits_at_read_and_is_no_developer_verb`: `VERB_RUNGS["exec"] == Needs("read")`, `EXEC_OPS == {"exec"}`, `"exec" not in DEVELOPER_OPS`.
- `test_every_face_offers_exec_with_the_same_defaults`: the four signatures carry `args=()`, `arguments=None`, `stdin=None`, `cwd="/"`, `env=None`, and agree with `PARAMS["exec"]`'s defaults.

Renamed, with the verb, the call and the recorded keywords changed and the assertion otherwise kept:
- `tests/test_ops.py`: the name list at `:103`; `test_search_and_run_have_default_projections` becomes `test_search_and_exec_have_default_projections` (`:208`); the `"run"` entry of `test_no_agent_surface_op_ever_dispatches_destroy` (`:269`).
- `tests/test_params.py`: the message at `:102`; the `GARBAGE` entry at `:276`, renamed `exec-non-dict-arguments`; `test_run_arguments_dict_passes_through` becomes `test_exec_arguments_dict_passes_through` (`:322`).
- `tests/base/test_authority.py:55`: `CALLS["exec"]`.
- `tests/base/test_dispatch.py`: `test_run_dispatches_through_the_funnel_to_the_backend` becomes `test_exec_dispatches_through_the_funnel_to_the_backend` (`:1629`), its recorded keywords now the six of decision 7 other than `authority`; the `"run"` row at `:1956`.
- `tests/base/test_gates.py`: `test_run_on_default_root_is_unsupported`, `test_run_routes_to_child_and_rebases` and `test_run_beneath_the_meta_root_is_not_judged_by_the_grammar` become `test_exec_...` (`:177`, `:187`, `:515`); the capability-gate tests at `:197` and `:207` call `exec`.
- `tests/base/test_mount_admin.py` (`:56` to `:543`) and `tests/base/test_mounts.py` (`:1015` to `:1025`): `"run"` becomes `"exec"` in capabilities and masks, and `fs.run` becomes `fs.exec`.
- `tests/results/test_render.py:511`, `:514`, `:600`; `tests/storage/test_protocol.py:113`; the comment at `tests/storage/test_memory.py:24` and the docstring at `tests/storage/database/test_reads.py:807`.
- `tests/support/base_doubles.py`: `RecorderStorage.run` becomes `exec` (`:125`); `RunnerStorage`'s method becomes `exec`, records the six keywords of decision 7 other than `authority` and answers an `ExecResult` (`:389`), and its default capabilities name `"exec"` (`:381`).
- `tests/test_sync.py`'s three tests over `ALL_OPS` (`:447`, `:841`, `:858`) pick up `exec` through `CALLS` with no edit beyond that table.

The gate for this cut is the test files above, `uv run pytest tests/lint -q`, and `ruff check`, `ruff format --check` and `ty check` over the files changed. No database engine is touched: no storage under `src/` serves `exec`, and no Postgres leg changes.

## Scope

One pull request, green at its end.

In:
- `src/vfs/ops.py`: `Op`, `EXEC_OPS`, `VERB_RUNGS` and its docstring.
- `src/vfs/params.py`: the kind `str_map`, the seven rows, the shape rule and the value rules of decision 4.
- `src/vfs/results/execution.py` (new): `ExecResult`, `exit_status`, `exec_result`. `src/vfs/results/__init__.py` and `src/vfs/__init__.py` export `ExecResult`.
- `src/vfs/results/envelope.py`: decision 15.
- `src/vfs/results/projection.py`: the default projection.
- `src/vfs/storage/protocol.py` and `src/vfs/storage/__init__.py`: `SupportsExec` and the family table.
- `src/vfs/base.py`: `exec`, its dispatch case, and its import; `src/vfs/sync.py`, `src/vfs/session.py`, `src/vfs/sync_session.py`: `exec`.
- `tests/lint/allowlist.py`: `base.py`'s entry.
- The tests under Tests, and the pages under "What the docs must say".

Out, each with its own spec:
- The kernel running a stored script with the executable bit, and the bit itself: [the executable-bit spec](../2026-11-22-a-file-carries-its-executable-bit/spec.md), whose decision 5 the parent spec reverses to a call of `exec`.
- A stored WebAssembly program: [the generic WebAssembly host spec](../2026-11-25-a-generic-wasm-host-runs-stored-programs-with-the-callers-verbs/spec.md).
- `PATH` search in the shell, and `/.vfs/bin`: [the program-directory spec](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md), as the parent spec's ruling 7 changes it, with [the builtin-manual spec](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/spec.md).
- Host tools: [the host-tool spec](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md); their rung `contribute` (ruling 52) with [the catalogue-posture spec](../2026-11-25-a-catalogue-posture-decides-who-may-see-and-who-may-call-a-tool/spec.md).
- Tools of a connected MCP server: [the MCP directory spec](../2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts/spec.md).
- The policy step `ExecStep` and the action log's row: [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) and [the action-log spec](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), neither built.
- The list at `/mcp/verbs`: the serve work, not built; `exec` is in the set it is drawn from (decision 2).

## What the docs must say

- **Docstrings.** `AsyncVirtualFileSystem.exec` holds the whole contract: what each parameter means, that `path` is never searched for and `cwd` never joins it, that a storage that declares `exec` runs it and judges the caller, that nothing else runs anything in this release and the answer is then `unsupported` with status 126, that a call sent twice runs twice, and the table of decision 13. The three other faces say they are that call. `ExecResult`, `exit_status` and `exec_result` each say what they are. `SupportsExec` states decision 8's four obligations. `VERB_RUNGS` per decision 2.
- **`documentation/reference/python-api/results.md`**: a section "What a Program Returns" after "What a Line Returns", with `::: vfs.ExecResult` and two sentences on `success` against `exit_code`. **`documentation/reference/python-api/index.md`**: one entry for `ExecResult` beside `LineResult` (`:41`).
- **`README.md`**: the verb table's row (`:73`) reads `exec`, "run the thing at a path with words and input", and the families sentence (`:113`) says `exec` for `run`.
- **`documentation/how-to/interrupt-a-job-and-ask-a-person.md`**: `"run"` becomes `"exec"` at `:43`; `RunStep` becomes `ExecStep` at `:446`, `:449` and `:452`, and "a run of a tool" at `:446` becomes "a call of `exec`"; and "run directly with `run`" becomes "run directly with `exec`" at `:495`.
- **`documentation/reference/planned-api/policies-and-steps.md`** (`:93`, `:95`) and **`documentation/reference/planned-api/index.md`** (`:31`): `RunStep` becomes `ExecStep`, "a run of a tool" becomes "a call of `exec`".
- No glossary term is added: "exit status" is used as bash uses it and is defined in `ExecResult`'s docstring. `scripts/docs.sh check` is the pull request's `Docs site` workflow's to run.

## Earlier decisions this reverses

- `run` as the name of the verb, in roadmap decision D63 (`context/standards/roadmap.md:1274`) and in the host-tool spec's decision 4: ruling 50.
- `arguments` as the verb's one shape, in the host-tool spec's decision 4: ruling 51.
- "A connected stdin there is `vfs.unsupported` at the capability gate: the existing storage protocol has no stdin slot", in the host-tool spec's decision 4: the protocol now has the slot, and a storage that cannot take input answers `vfs.invalid` with status 2 (decision 9).
- The host-tool spec's decision 12, a `RunResult` subclass whose observations are the output: the result is `ExecResult`, whose streams are the output.

## Not checked

- Nothing of this was built or prototyped; the probe ran only today's `run`.
- That `model_copy` keeps every rebased field that the constructor kept today was read, not run, beyond the probe's three cases; the test of decision 15 pins it.
- `scripts/docs.sh check` was not run on the pages as they will be edited.
- What share of the reference deployment's verb calls `exec` will be.

## As built

Built on the branch in `bfb7f54d` and `1a0691a3`; the code review (`reviews/2026-12-06-code-review.md`, "Lands") left five Lows, each fixed after it as follows.

- **L1, the gate judges what the storage is handed.** `AsyncVirtualFileSystem.exec` takes `tuple(args)` and `dict(env)` once, when each is a tuple or list and a mapping, and gates those copies, so a caller's mapping read a second time cannot hand a storage a value the gate refused. Pinned by `tests/base/test_exec.py::test_the_storage_is_handed_exactly_the_environment_the_gate_judged`, whose mapping answers differently after its first read and is read once; it was red before the fix, refused at the gate's second walk.
- **L2, a refused `cwd` beats a closed kernel and an unserved path.** Pinned by `tests/test_params.py::test_a_refused_cwd_is_invalid_on_a_closed_kernel_and_where_nothing_serves`: both answer `vfs.invalid` with status 2. The code already held it, so the test passed when written.
- **L3, a subclass's streams survive the lift.** Decision 12 now says it; `exec_result` keeps the declared `stdout`, `stderr` and `exit_code` of any `Result` subclass, its docstring says so, and `tests/results/test_execution.py::test_the_lift_keeps_the_streams_and_status_of_a_subclass_that_holds_them` pins it with a `LineResult`, red before the fix.
- **L4, `arguments` is not copied.** `SupportsExec`'s docstring says a storage reads it and does not change it; decision 7 gives the reason it is not copied.
- **L5, the older `docs/` tree.** `run` becomes `exec` in the verb lists at `docs/reference/session.md:36` and `docs/reference/sync.md:53`, and nothing else there is changed.
- `base.py`'s entry in `MODULE_LINE_BASELINE` is 3,260 after these fixes (3,222 on `dev`).
- One test the spec did not name changed: `tests/base/test_authority.py::test_a_session_cannot_reach_a_mount` lists the return types a session's members may have, and `ExecResult` joins them.

## Choices to confirm

1. **The streams as text or as bytes.** Taken: text, decoded as UTF-8 with invalid bytes replaced, as a line's (decision 11). The other side: bytes, which keep a binary program's output whole and would feed a later pipeline in the shell byte for byte, at the price of base64 on the wire. A bytes form can be added beside the text later; the shell's `PATH` cut is where a binary pipeline first needs one.
2. **The status where nothing serves the path.** Taken: 126, found and not run, since the kernel did not look (decision 14). The other side: 127, as a name the shell cannot find answers. One line of the table changes either way.
3. **Connected input to a storage that takes none.** Taken: refused with `vfs.invalid` and status 2 (decision 9). The other side: ignored, as a Unix program that never reads its input. Refusing first is the side a later ruling can relax.
4. **`path` and `cwd`.** Taken: `path` is made absolute from the root and never joined to `cwd` (decision 6). The other side: a relative `path` resolved against `cwd`, as `execve` resolves one against the process's directory. Joining can be added later for relative paths without changing an absolute one.
5. **The rung of `exec` in the table.** Taken: `read`, the floor every kind shares, with the storage judging (decision 2). The other side: `contribute`, a tool's rung under ruling 52, which no code reads for `exec` today.

## One line

`run` becomes `exec(path, args, *, arguments, stdin, cwd, env)` on every face and in the storage protocol, every answer is an `ExecResult` with two text streams and an exit status, and a storage's streams now survive the trip back through its mount.
