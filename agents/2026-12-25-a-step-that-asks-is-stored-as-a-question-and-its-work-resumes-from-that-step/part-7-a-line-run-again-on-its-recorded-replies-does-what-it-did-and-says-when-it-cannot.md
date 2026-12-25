# A line run again on its recorded replies does what it did, and says when it cannot

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding is answered in the text, and nothing is built. It is part 7 of [the plan](plan.md) for spec 3 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), and serves the stories H4 and F3 of [the roadmap](../../context/standards/roadmap.md). Its sources are [the line that replays](../2026-11-22-an-interrupted-line-replays-its-replies/spec.md), "the line source", decisions 3, 5 to 8, 10 to 15 and 18, and [the policy that asks](../2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md), "the ask source", decision 7. It rests on no other part, and part 8 rests on it. It gives a line a journal, which is the record of what the line was told, and a second way to run the line, which reads that journal in place of calling verbs. Nothing in the product turns the journal on until part 8, so nothing public changes.

## The outcome wanted

A line that stopped half way can be run again from its first command. It makes the same requests, in the same order. It prints the same bytes, spends the same fuel and ends with the same statuses. No file is changed twice, and no tool that finished runs twice. No `sleep` that had ended before the step that stopped is slept again; one that was still running starts again. When the journal runs out, the line goes on with live calls from the place it had reached.

A line that would not do what it did is found out at the first request that differs. It is refused there, and nothing live is run after it.

## Builds on

- [Part 3 of the plan](plan.md) stores a journal in `vfs_job_pages`, and [part 8](plan.md) writes and reads it. This part makes the journal and its encoding, and stores nothing.
- `find_entries` and `read_versions`, the two storage methods a rewind uses (READ, `src/vfs/storage/protocol.py:975` and `:993`). No storage method is added.
- The shell's step loop and its one place that answers a request (READ, `src/vfs/shell/host.py:720-827`, `:855-875` and `:996-1025`).

## Terms

- **Machine**: the compiled shell. It does no input or output of its own. It takes a step, and gives back what it printed and what it asks for.
- **Host**: the Python side that answers what a machine asks for, by calling verbs.
- **Request**: one thing a machine asks for: its name, its arguments, and its key. The **key** is the machine's name for the place in the line that asks, such as `0.1#3`.
- **Reply**: the answer the host gives to a request.
- **Journal**: the replies a line was given, in the order they were given.
- **Entry**: one reply in a journal, with what is needed to check it was asked for again.
- **Replay**: to run a line again from its first command with the journal's replies in place of new calls.
- **Walk**: one run of a line, from its first command to its stop or its end.
- **Live**: answered by a verb call, and not from the journal.
- **Stop**: the end of a walk at a request that waits for an answer from outside. Parts 4 and 8 make stops. This part only makes them survivable.
- **Nested line**: a line that another line runs, by `bash f.sh` or by the path of a stored script.
- **Guarded**: said of a file system with at least one policy on it.

## What the code does today

- **One line is one future.** Two runs of a line with the same replies ask equal lists of keys. The crate holds this as a law (READ, `crates/vfs-shell/tests/laws.rs:64`).
- **A machine asks 17 kinds of request.** They are `read`, `stat`, `list`, `value`, `wait`, `start`, `lookup`, `execute`, `feed`, `drop`, `write`, `touch`, `mkdir`, `remove`, `copy`, `move` and `chmod` (READ, `src/vfs/shell/host.py:996-1025`). The line source knew twelve.
- **A step may hold several requests.** Its waits run together. Every other request is answered one after another, in order (READ, `src/vfs/shell/host.py:855-875`).
- **The host adds things that no reply holds.** It keeps the refusals a line met, counts verb calls, prints one sentence about the session folder, keeps the blocks a connected tool saved, and keeps the row a terminal `cat` read.
- **A script that may no longer start is refused before a line begins for it, and the line goes on.** With `/w/x.sh || echo x > /w/fallback`, the fallback ran where the script was deleted, lost its executable bit, went out of the caller's reach, was denied by a policy, had grown past the source budget, or named another program in its first line (EXECUTED, [the probe](probes/part-7/what_answers_before_a_script_starts.py), [its output](probes/part-7/what_answers_before_a_script_starts_output.md)). Live, that is right. On a replay of a script that had half run, it would be wrong.
- **`HostError` is a `Copy` enum of fixed words** (READ, `crates/vfs-shell/src/machine/mod.rs:403`). A refusal cannot carry a sentence.

Thirteen lines were run, and each was run again on a fresh machine fed the first run's replies by position (EXECUTED, [the probe](probes/part-7/a_line_fed_its_recorded_replies.py), [its output](probes/part-7/a_line_fed_its_recorded_replies_output.md)). They covered pipelines, background jobs, substitutions, waits, host programs, nested scripts, refusals, `timeout` and changes to files.

| What was compared | Result over 13 lines |
|---|---|
| The requests: key, name, arguments and order | the same in all 13 |
| Statuses, exit code and fuel | the same in all 13 |
| Verb calls made by the second run through the file system's wrapped verbs | 0 in all 13 |
| Printed bytes | the same in 12; the other lost the sentence about the session folder, which the host prints and no reply holds |
| The refusals kept with the result | lost in the 2 lines that had met one |

## The problem

A stopped line has nowhere to be kept. The machine's state is a compiled stack, and [the plan](plan.md) rules out a snapshot of it. So the line must be run again, and four things in today's tree would make the second run a different one.

1. **A reply kept as bytes is too large, and a reply asked for again may have changed.** A read must be kept as a pointer to one version of one file, and the pointer must still lead there after the file is moved or deleted.
2. **The host's own additions are lost**, as the table shows.
3. **The order of requests depends on the build and on the budgets.** The same two lines asked in another order when only the slice of fuel changed, at 200,000 and at 100,000,000 against the default 10,000,000 (EXECUTED, [the probe](probes/part-7/what_moves_the_order_and_what_the_clock_is_asked.py), [its output](probes/part-7/what_moves_the_order_and_what_the_clock_is_asked_output.md)).
4. **`timeout` asks the host for a clock that starts anew with each process.** A line stopped inside `timeout 5 …` would subtract one process's clock from another's (EXECUTED for the requests, in the same output; READ for the clock, `src/vfs/deadline.py:280`).

## Decisions

### What a journal is

### 1. The journal is an object given to a line, and a line given none is as it is today

`src/vfs/shell/journal.py` holds the class `Journal`. `run_line` and its siblings hand an optional `journal` down to `_line_run`, which hands it to the host. With `None` the host does what it does now: no hash, no copy and no branch past one test for `None`.

- `decisions.guarded(fs) -> bool` says, with no I/O, whether a line on *fs* should have a journal. It is true when the file system has a policy that could be asked in the current context, by the rule `_matching_policies` uses (READ, `src/vfs/base.py:4668-4673`). For a session's guard it answers for the file system beneath. Part 6 extends it to a session's own policies, and part 9 to a file system that holds a tool, or a connected server of the revision of 2026-07-28, since either may ask. The part that lands second of 7 and 9 makes that change.
- Nothing in the product calls `guarded` or makes a `Journal` in this part. Part 8 does both, at the start of a line. The answer is taken once for a line, so a policy added while a line runs finds a line with no journal.

Decided 2026-12-25: part 8 turns it on, because until a line can be stopped a journal costs memory and gives nothing. The tests here pass one in.

Reason: the record is paid for only where it can be used.

### 2. A line's start is one value, and a replay starts from that value alone

`LineStart` is a frozen pydantic model. `_line_run` builds it for every line and makes the machine from it.

| Field | Holds |
|---|---|
| `line` | the text |
| `cwd` | the working directory |
| `env` | the pairs the machine is given, with the host's `HOME`, `TMPDIR` and `PWD` already in |
| `name`, `args` | `$0` and the arguments |
| `limits`, `fuel` | the budgets as the call gave them |
| `words` | the names of the words vfs ships that the caller held when the line started, sorted |
| `stdin_bytes` | the length of standard input |

- Standard input itself is the journal's entry 0, and is there only when it is not empty.
- `words` is kept because the machine's command table is made from it, and today it is asked of the store at each start (READ, `src/vfs/shell/host.py:611-633`). A replay does not ask.
- The process id, the brand, the default path and the lists of refused programs are constants of the build. Decision 11 covers them.
- The deadline is not kept. It belongs to each call.

Reason: a replay that takes any input from the running process can walk another line. This is the line source's decision 3, with the two inputs the shell has gained since: the caller's words and the variables the host sets.

### 3. An entry is found by its position, and carries the key and a digest of its request

An entry is a JSON array: `[position, key, op, digest, kind, payload]`. A seventh item, `kept`, is there only when decision 6 gives it one.

- `position` counts from 1, in the order the replies are given.
- `digest` is the first 16 bytes of a SHA-256, in hexadecimal. It covers a tag naming the format, the key, the name and every argument in the order of its name. Each part is preceded by its length, so no two sets of arguments share an encoding. The arguments themselves are not kept.
- The waits of a step take their positions after the step's other requests, in the order they were asked. They finish out of order today, so the order of finishing cannot be the order of the record.
- Entries are held encoded, as bytes. So the size of a journal is exact at every moment. A reference is encoded with a blank of an id's 26 characters, which `hold_reads` fills, so its size does not change.
- A request whose arguments, or a reply whose payload, come to 1 MiB or more is hashed or encoded on a worker of the shell's thread pool, so that the event loop is not held.

Reason: Restate and Temporal both match by position and compare what must be stable, by the line source's study. Matching by key alone would let a replay run in another order.

### 4. Each kind of reply has one form, and only what cannot be worked out again is kept

| Request | Kept as |
|---|---|
| `read`, first of an open | `ref`: decision 7's reference to a body. Or `data`: the bytes, whether they end the file, and on the first of an open what the open saw: the row's version and content hash, and the body's own digest where the row has no hash |
| `read`, later slice of the same open | `seen`, with no payload: the slice is cut again from the body. Where the open is kept as `data`, each slice is `data` too |
| `stat`, `list`, `lookup` | `stat`, `entries`, `found`: the reply as given |
| `value` | `text`: the text given, whatever its name |
| `wait` | `done`: a replay does not sleep |
| `write`, `touch`, `mkdir`, `remove`, `copy`, `move`, `chmod`, `drop` | `done` |
| `start`, `execute`, `feed` | by decision 5 |
| any of them, refused | `error` with the code, `refused` with the status and the message, or `denied` with the words |

- Bytes are base64, and count at their encoded size.
- A write's data is in no entry. Only its digest is.

Measured sizes (EXECUTED, [the probe](probes/part-7/what_an_entry_of_the_journal_weighs.py), [its output](probes/part-7/what_an_entry_of_the_journal_weighs_output.md)): a read kept as a reference 264 bytes, a later slice 66, a `stat` 108, a write 67, and a page of 1,000 names 48,071. The plan's figure of 180 bytes holds as a mean.

Reason: the machine reads each reply to choose its next step, so each must be given again exactly.

### 5. A program's run is kept as the writes it made, and the host's own code hands them out again

Three requests carry a program: `start` or `execute` begins it, and `feed` gives it input and takes its output. The host has code that gathers the input, runs the program and hands out its writes one at a time (READ, `src/vfs/shell/host_components.py:256` and `:428`). On a replay that code runs as it does live. Only three calls inside it are answered from the journal: the call of a host program, the call that runs an executable or a nested line, and the question whether an executable takes input.

- The entry on which the program ran is of the kind `ran`. Its payload is every write in order, with the stream of each, and the exit status. Or it is the refusal, or that the run passed its time limit.
- A `start` whose program handed the line back to the shell's library is of the kind `library`, with no payload. `grep -c` on a file is one (EXECUTED, the kinds listed in the first probe's output). The verb calls and refusals it had by then are in `kept`.
- An entry on which the program asked for input is of the kind `wants`, with the most bytes it takes.
- Every other `feed` is of the kind `fed`, with no payload: its reply follows from the writes already kept.
- An entry of the kind `opened`, which decision 10 describes, at an `execute` that was handed a pipe also answers the question whether the target takes input. It does not, since one that does is opened at a `feed`.

Reason: a program's output is then kept once, and a stop between a start and its last feed needs no state of its own.

### 6. What the host adds to a line is kept beside the reply that caused it

`kept` is an object. It holds only the fields that are not empty.

| Field | Holds | On a replay |
|---|---|---|
| `calls` | verb calls the host counted for this reply, when not 1 | added to the count, so the live part of the line has the budget it would have had |
| `facts` | the refusals the log took as new, as `ResultError` JSON | kept again, in order |
| `unkept` | how many refusals the log only counted, being past its 100 | added to the count |
| `hint` | the sentence about the session folder that this reply caused | owed again, and printed where it was printed |
| `saved` | the records of blocks a connected tool saved | added again |
| `row` | for a terminal `cat`, the row's columns other than its bytes | the capture is rebuilt from it and the body |

On a replay the evidence takes facts from the entries alone. What the host's own code would keep while it hands out a program's writes is dropped, so no fact is counted twice. A refusal the log had seen before is in neither field, as the log ignores it (READ, `src/vfs/shell/host_components.py:108-118`). So a loop that meets one refusal many times does not fill the journal.

Reason: the probe lost the refusals and the hint, and the other fields are held in the same way. Keeping them on the entry, and not in a second record of the line, means a journal cut anywhere is right for that place.

### What a read refers to

### 7. A read is kept as a reference to one version of one entry, by its id

The reference holds the path, the version, the vid, the content hash and the id of the entry. The probe asked which key leads back to the body a `cat` saw (EXECUTED on SQLite and on Postgres 16.16, [the probe](probes/part-7/what_reads_back_a_body_a_line_saw.py), [its output](probes/part-7/what_reads_back_a_body_a_line_saw_output.md)). Both engines gave the same answers.

| What happened to the file since | Asked by its path | Asked by its id |
|---|---|---|
| nothing, written, appended to, or its mode changed | the body seen | the body seen |
| replaced by `cp` | the body seen | the body seen |
| moved | `vfs.not_found` | the body seen |
| deleted | `vfs.not_found` | the body seen |
| deleted, and another file made there | **another body** | the body seen |
| replaced by `mv` | **another body** | the body seen |
| destroyed from the trash | `vfs.not_found` | `vfs.not_found` |

This settles the plan's open item: `read_versions` does answer a body whose file was moved since, when it is asked by the entry's id, and does not when it is asked by path.

- On a replay the host calls `read_versions` once for each open kept as a reference, with the id and the version, as the system authority. It asks no policy and records nothing as shown.
- The answer's content hash must equal the one kept. The vid is not compared, because after a change of mode alone the body is reported under the vid of the row that holds it (EXECUTED, the rows `chmod_then_read`).
- The body is then held as a live body is, under the same bound of 128 MiB, and each slice is cut from it. A body that gave way is fetched again by the reference, also once the line is live, so an open sees one body from its first slice to its last.
- A read is also kept as `data` where its path is in the trash, by `is_face_trash_path`. Its row has a version and a vid, but `find_entries` answers only a live entry by its path, and found none at the trash's path or at the path the file had (EXECUTED on both engines, [the probe](probes/part-7/what_the_proof_finds_when_it_is_asked_late.py), [its output](probes/part-7/what_the_proof_finds_when_it_is_asked_late_output.md)).
- A read is kept as `data` where its row has no vid, or where its mount's storage does not record session changes. `records_changes(storage)` is the test that exists (READ, `src/vfs/storage/session_changes.py:233`).
- The first entry of an open kept as `data` also holds the version and the content hash its row had, with nothing in the place of one the row had not. Where the row had no content hash, it holds the SHA-256 of the whole body, which the host works out at that read, on a worker for 1 MiB or more. A replay registers the open with these, as a live first read does.
- So a slice of such an open that is asked for after the entries have run out reads the file again, as the caller. It is refused with "the file changed while it was open" where the version, the content hash or that digest differs. This is the check that a body which gave way meets today (READ, `src/vfs/shell/host_components.py:189-215`), with the digest added in a line that has a journal. The command prints the refusal and the line goes on, as it does live.
- Where a terminal `cat` read such a file, its body is its slices joined, or the body read again where the open was cut in the middle.

A file is asked for in slices of 65,536 bytes (READ, `crates/vfs-shell/src/machine/files.rs:21`), so a line may stop between two of them. What a new host answers for the second slice was run (EXECUTED on SQLite, [the probe](probes/part-7/what_an_open_goes_on_in_when_its_record_is_bytes.py), [its output](probes/part-7/what_an_open_goes_on_in_when_its_record_is_bytes_output.md)). Told nothing of the open, it gave the bytes of another body, both for a file written over and for a file in the trash whose path another deleted file had taken. Told the version and the hash, it refused both. A storage may name neither, and then only the digest of the body refused it. A file that had not changed went on in every case.

| Way to keep a read | Verdict |
|---|---|
| The bytes | Rejected as the rule. File content would sit in the kernel's store, outside its mount and outside the mount's rights. |
| The path and the version | Rejected. It answers another file's body in two of the cases above. The hash would catch it, and the line would be refused for no good reason. |
| The id and the version | Chosen. |

Reason: the line source followed the line's own moves by their paths. An id needs no following, and holds for a move or a delete by any caller.

### 8. The id is found when the line is about to stop, or about to take the file away

A row that a read returns carries a vid and no entry id. Asking for the id at each read would put a question on every open. So the id is found later, in one question for all reads that lack one.

`await journal.hold_reads(fs)` does it. For each mount, in lists cut by the storage's own budget, it calls `find_entries` with the paths. An entry whose vid is the vid that was read is the file. Where the vid differs, a second call asks for that entry at the version read, and its vid at that version must be the one read. The rule was run as written, with the search by path made only after the change (EXECUTED on both engines, [the probe](probes/part-7/what_the_proof_finds_when_it_is_asked_late.py), [its output](probes/part-7/what_the_proof_finds_when_it_is_asked_late_output.md)). It proved the right entry in the six cases where the file still stood at its path: unchanged, written, its mode changed, moved and moved back, deleted and restored, and replaced by `cp`. It proved none in the four where the file did not: moved, deleted, made again, and replaced by `mv`. It proved no wrong entry.

It is called at three times:

- by part 8, when a step asks to stop the line;
- before the line's own `remove` or `move`, when some read has no id yet;
- before an executable or a script is run, when some read has no id yet, because it may delete or move a file.

Where a read cannot be proved, because another caller moved or deleted its file in between, the journal is marked **broken** with the reason "a file this line read was moved or deleted by another call before the line stopped". The same is done, with its own reason, where the question itself fails. Decision 9 says what a broken journal means.

| Statements, transaction control left out | SQLite | Postgres 16 |
|---|---|---|
| Find ids by path, 1 file or 1,000 | 3 or 2 | 3 |
| Prove them by vid, only where the file has changed since | 2 | 3 |
| Read the bodies back, 1 file or 1,000 in one call | 4 | 5 |

Decided 2026-12-25: the id is found late, against adding a column to the rows a read returns, because an entry's id is kept from callers today and a new column is hard to take back. It adds a few statements to a line that runs a program or removes a file while a policy is installed, which the plan's cost table says is nothing until the stop. [Choices to confirm](#choices-to-confirm) lists it.

Reason: a reference must lead to the file before anyone is asked, not after an answer has been given.

### 9. A journal past its bound, or one that is broken, lets the line go on, and says why the line cannot be stopped

- `JOURNAL_BYTES` is 16 MiB of encoded entries, standard input among them. It is the default of the argument `max_bytes` of `Journal`. No budget is named for it in this part, since the names of `limits` are public and documented (READ, `src/vfs/shell/budgets.py:20-28`). Part 8, which makes the first journal, adds `journal_bytes` to a host's budgets with its row on the shell's page.
- Past the bound the entries are let go, nothing more is kept, and the line runs on. A broken journal does the same.
- `journal.unusable` is then a sentence, and is `None` while the journal is whole. Part 8 answers it from `refusal()`, so a step that asks is refused and the line's other steps go on.
- The bound is a budget of one line and not a cap on what vfs holds. Reads and states alone do not reach it: 16 MiB holds those of about 45,000 files (EXECUTED, the sizes probe), and a line's default budget is 10,000 verb calls. Standard input, long listings and the output of programs do.

Reason: ruled in [the plan](plan.md), against the line source, which ended the line. A line that never asks must not be ended by a record kept for one that does.

### How a nested line is kept

### 10. A nested line writes in the journal of the line that runs it, and leaves one entry when it ends

Requests are answered one after another, so while a nested line runs, the line that runs it asks nothing. The probe ran a line with a script and a script in a pipeline, and the inner requests stood whole between the asking and the answer of the outer `execute`; for a script fed by a pipe they stood whole inside the last `feed` (EXECUTED, both orders listed in the first probe's output). So one list holds them all, and no entry needs to say how deep it is.

- When a program request is about to run something, the host puts an entry of the kind `opened` at the request's position.
- A nested line first writes an entry named `line`. Its digest covers the text, `$0`, the arguments, the directory, the variables and the input. Its payload is the words, the limits and the fuel it started with, and a replay takes all three from it. So a budget the host has changed since is not taken for a changed script.
- Its requests follow, at the next positions.
- When the run ends with no entry left unread, every entry from `opened` on is replaced by the one entry of decision 5.
- A stop is not an end. One that passes through the call leaves the journal as it was, the unread entries included. So a policy that asks something new about the call made again loses nothing.
- So `opened` is in a journal only for the work that was in progress at the stop. A replay that meets it makes that call again, live, and a nested line inside it reads on from the same journal.
- A tool, a program or a connected call in progress leaves `opened` with nothing after it. It is started again from its top. This is safe because, by parts 8 and 9, neither may be stopped once it has changed a file.
- A nested script whose text was changed during the wait has another digest at its `line` entry. The entry is compared before the nested machine is made. The replay is refused there with its own words, by decision 13.

**A script that had begun must begin again, or the walk ends.** Where the entry after `opened` is a `line`, part of that script's work is done, so the call made again may do nothing but start that line.

- A tool's body, a program's run, a connected server's call, or a storage's own `exec` that is reached with that entry unread is not started. It sets `journal.failed` with the reason `script`.
- A call that ends with that entry, or any later one, unread sets the same fact, whatever its answer was: a refusal, a denial by a policy, or an output. Only a failure of the storage sets another, by the next point. Its answer is not handed to the machine, nothing is replaced and nothing more is run. So no `|| fallback` runs over half-done work.
- Where the first failure of that answer says that a storage failed, `journal.failed` is that failure and not a conflict, as for a body that cannot be fetched: the script may be as it was, and a later try may succeed. The rule that tells such a failure exists: `vfs.unavailable` or beneath it, `vfs.timeout`, `vfs.cancelled` and `vfs.internal` (READ, `_storage_failed`, `src/vfs/base.py:7312`). It moves to `src/vfs/result_errors.py` as `storage_failed`, and both places read it. A script whose read was refused with three of these kinds answered that kind, and the fallback ran, by its path and by `bash` (EXECUTED, the last probe of decision 7).
- The time limit of a call made again is counted from the moment the entries have run out, so a replay cannot spend it. The host opens the limit's scope with no limit, and sets it when the journal says that nothing is left.
- Where a line's deadline passes while entries are unread, that line sets `journal.failed` to the deadline's own fact, and not to a conflict: the script did not change.
- Where nothing follows `opened`, nothing had been changed, and the call made again is a live call like any other. Its refusal, or a script where a tool stood, is an ordinary answer.

The nested line finds the journal by a context variable, set by the host only around the call that runs it. Four kinds of call take it away again for their own length: a tool's body, a program's run, a connected server's call, and an `exec` that a mount's own storage answers. Each does so by one context manager, `outside_a_journal()` in `journal.py`. It yields `None`, or the fact it has just set where a `line` entry stands unread, and the call then answers that fact and starts nothing. A shipped word that is no program runs as a nested line and keeps the variable, so the manager stands around a tool's body and not around the whole of `answer_bin_exec`. The variable also reads as empty for a policy's question, that is while `decisions.current_context().consulting` holds anything. So a line that a tool, a program or a policy starts for itself never writes in the journal of the line that called it.

A second stop may shorten the journal below what the first stop stored, since a nested line may have ended in between. So the encoding carries its own cut: an entry read back at a position already taken drops everything from that position on. `journal.changes()` gives the entries from the first position altered since the last stop, and part 8 appends them as they are.

Reason: ruled in [the plan](plan.md). A finished piece of work is one reply, whatever it did, and is never run again.

### How a replay is kept true

### 11. The order of requests is a function of the line's start, its replies and its build, and the build has a fingerprint

- The extension exports `SHELL_FINGERPRINT`, 64 hexadecimal characters. It is a SHA-256 over the module's bytes, the version of wasmtime, and the binding's `FUEL`, `FUEL_SLICE`, `MODULE_MEMORY_BYTES` and `WASM_STACK_BYTES`. The build script works it out after it has built the module, from the module and the lock file, so an import pays nothing for it. `sha2`, which the lock file already holds (READ, `Cargo.lock:859`), becomes a dependency of the build script only.
- Those four constants move to `crates/vfs-core/src/shell_constants.rs`, which the binding and the build script both include, since a build script cannot read the crate it builds. The build script names that file and `Cargo.lock` among those it reruns for.
- `line_fingerprint()` in `src/vfs/shell/host.py` is a SHA-256 over `JOURNAL_FORMAT`, `SHELL_FINGERPRINT`, the machine's default budgets, and every constant the host starts a machine with: the brand, the process id, the default path, the size of a listing page, `DEFAULT_STDIN_BYTES`, the refused programs, the spellings, the unknown programs' hints, the names of `PROGRAMS`, and the word tables with their manuals.
- The package's version is not in it, so an upgrade that does not touch the shell leaves a stopped line fit to resume.
- `JOURNAL_FORMAT` is 1. It is raised by hand when the encoding changes, or what the host does with an entry.
- Part 8 stores the fingerprint and refuses a resume under another. This part only makes it.

Reason: the slice of fuel alone moved the order. A manual is in it because the machine prints manuals.

### 12. A replay answers from the journal until it runs out, and then the same loop goes on live

`Journal.resumed(entries, stopped)` makes a journal that answers. The line is then run by the same function as any line.

- While entries are left, no verb is called through the line's router, no policy is asked, no clock is read and nothing is slept. The calls that are made are decision 7's fetches and the calls that decision 10 makes again.
- The waits of a step are not started while entries are left. Each takes its entry after the step's other requests, or is waited for if it has none.
- When the entries run out, new entries are added after them, so a second stop holds the whole line.
- The machine's clock goes on from the last clock it was given. The host adds the difference between that and its own clock to every later answer. The difference is taken once for each machine, at the moment the entries run out, and is nothing for a machine that had been given no clock. So the time spent waiting for an answer is not counted by `timeout`, and a line under `timeout 5` has what was left of its five seconds. A `timeout` around a program or script that was in progress gives it the whole limit again, since that call starts again.
- `$SECONDS` and `date` read the wall clock, and so show that time has passed.
- Standard output is made again by the machine, whole. What a policy or a rights change would say of the earlier steps now is not asked: they are done.

Reason: this is Temporal's replay, with the journal as the history. Going through the host's own code rebuilds its state by the road that made it.

### 13. Every request is checked against its entry, and the first difference ends the walk

For each request the host compares the key, the name and the digest with the entry at that position. A difference sets `journal.failed` to one fact, and from then on every host of the walk, the outer and the nested, answers nothing and ends its machine. The first fact set stands. The line's result is that one failure, with an exit code of 2, or 124 where the fact is `vfs.timeout`.

| What differs | The detail of the `vfs.conflict` | `data["vfs.line"]` |
|---|---|---|
| The request | `the line did not ask what it asked before: at step 14 it asked write at 0.1#3, and its record holds read at 0#2; nothing more was run` | `reason: "diverged"`, `position`, `asked`, `journal` |
| The line ended with entries left | `the line ended before it reached step 14 of its record; nothing more was run` | `reason: "short"`, `position` |
| A nested script's start, or a script that had begun and does not start again | `a script this line was running has changed, or may no longer run, since the line stopped; nothing more was run` | `reason: "script"`, `position` |
| A body that is gone or has another hash | `the line read this file at a version that can no longer be read; nothing more was run`, at the file's path | `reason: "version"`, `position` |

- A body whose fetch fails for another reason, such as a storage that cannot be reached, sets the storage's own fact. It is no conflict, and a later try may succeed.
- The request in hand at a stop is checked too. `journal.in_hand` is its key, name and digest, and the first live request must equal it. Where the work in hand was a tool or a program, its `opened` entry is the one checked. A stop that comes while entries are unread leaves `in_hand` as it was, since the entries still end at the earlier request. The call made again is checked by its `opened` entry.
- The conflict is not retryable. `asked` and `journal` hold a key and a name each, never an argument, so no content and no path leaks by them.
- The kind is `vfs.conflict`, which exists. Its standing hint says to read the entry again, which is not useful advice here. The detail says what happened, and part 8 may say more beside it.
- The fact is set on the journal and is not raised as an exception, since a nested line's answer passes through `exec_streams`, where an exception would be turned into another failure.

Reason: past a difference, the journal describes another line, and one more live call could change a file the first walk would not have touched. An honest refusal at step 14 is better than a wrong write at step 15.

### What a denial says inside a line

### 14. A refusal may carry its own words, and its command exits as it does for `Permission denied`

- The machine's `HostError` gains `Denied` with the words, and stops being `Copy`. The words are shared text, so a clone copies no bytes. `HostError::ALL` keeps the thirteen that have no words.
- The wire and the binding gain the reply kind `denied`. The host gives `("denied", words)`, and the machine reads it as a refusal.
- `HostError::message` and `describe`, by which most commands print a refusal and which return fixed text today, return text that may be borrowed from the words (READ, `crates/vfs-shell/src/machine/mod.rs:514` and `src/programs/mod.rs:639`).
- Every place that treats `PermissionDenied` in a way of its own treats `Denied` the same. Every place that prints `Permission denied` prints the words. `chmod` prints `changing permissions of 'f': <words>`, where it prints `Operation not permitted` for a missing right (READ, `crates/vfs-shell/src/programs/modes.rs:230-242`).
- So `rm f` prints `rm: cannot remove 'f': <words>` and exits 1, `ls` exits 2, and a script that may not run exits 126. The probe lists what fifteen commands print and exit with today for a step a policy denied; each keeps its exit status.
- The host has one mapping, `WORDED_REFUSALS`, from an error kind to the function that writes its words. It is looked up by the fact's exact kind, and is empty in this part. A function of it may answer `None`, and the command then prints the words it prints today. It stands in `src/vfs/shell/invocation.py` with `worded(fact)`, which reads it and cuts and cleans the words, and which answers `None` for a kind it does not hold.
- `worded` is asked first at the five places that word a refusal (EXECUTED, [the probe](probes/part-7/which_functions_word_a_refusal.py), [its output](probes/part-7/which_functions_word_a_refusal_output.md)): `RefusalLog.refusal`; `lookup_refusal_message`; `_exec_refusal_message`; `reason()`, by which `edit` and the other programs of the host print a refusal; and `_stat_error_message` in `served.py`, by which `grep -r` and `find` print one of the path they were given.
- Words are cut to 1,024 bytes at a character's edge, and each control character, a line break among them, becomes a space.

Decided 2026-12-25: the mapping starts empty and part 8 fills it, against the line source, which put a policy's plain denial in it. Every command denied by a policy would print another sentence from the day this part lands, and the plan says that nothing public changes with it.

Reason: a line's output must be able to say that an answer was no, and why, and a fixed enum cannot carry that. Cleaning the words keeps one refusal on one line, so that a reason cannot print a line that looks like another command's.

### Security

- **What the journal holds.** Names, sizes, listings and the output of programs, all read as the caller. It holds file content only where decision 7 keeps bytes, in standard input, and in what programs printed. It is stored by part 3 beside the job, under the job's rights and lifetime.
- **Reading as the system authority.** Only the replay does so, only by an id that a read as the caller proved, and only for a body whose hash is in the journal. The bytes go to the machine of the same caller's line.
- **A right taken away during the wait.** The output of a resumed line may hold bytes the caller read before that. It is what the call would have returned had it not stopped. Every live step after the replay is judged as the caller, now.
- **A changed journal.** A journal is trusted as the kernel's store is. A changed reply can change what the line does next, but every live step is still judged as the caller, so it gives nobody a right they lack.

## Cost

| What | Arithmetic | Figure |
|---|---|---|
| A line with no policy installed | one test for `None` a request | no statement, no hash |
| A guarded line, a request | one SHA-256 of its arguments and one encoded entry | about 180 bytes in memory; no statement |
| A read in the trash on a guarded line | its bytes, in base64 | four bytes kept for three read, under the 16 MiB |
| A guarded line before its own `rm`, `mv` or program | at most one `find_entries` for the reads not yet held, and one more for files changed since | 2 to 6 statements, whatever the number of files up to one list's budget; none where nothing new was read |
| A stop | the same, once | 2 to 6 statements, beside the plan's own count for a stop |
| A replay | one `read_versions` for each file the line had opened | 4 statements on SQLite and 5 on Postgres for each |
| An open kept as bytes and cut in the middle | one read of the file as the caller, once the line is live | the statements of one live read; none for an open that had ended |
| Replays in a day | the plan's 1,500 stops a day, if every one were a line that had opened 10 files | 75,000 statements a day, under one a second |
| Memory | 16 MiB for each running guarded line | bounded by the number of lines a router runs at once |

- **Per lock.** This part takes none. It writes no row.
- **A read never waits.** Its statements are plain reads by key.
- **A line that opened 1,000 files** makes 1,000 fetches on each replay, about 5,000 statements on Postgres. The storage answers 1,000 bodies in one call of the same 5 statements, so fetching ahead in lists is the direction when it matters. It is not built here, because bodies fetched ahead need a bound and a rule for giving way.

## Left as it is

- The machine's budgets. A replay spends fuel, output and requests from the start, as one run does, so a line that stopped is not given more than one that did not.
- The deadline of each call.
- What a session records as shown to it. A replayed read records nothing, and part 8 owns what crosses the stop.
- The call log. A replayed request is no verb call and is not logged.
- The bodies a line reads live, their cache and its bound.

## Tests

Each fails before the code, since none of the names exists. No test reads a clock to judge a result. Tests stop a line by a router that raises an exception of the test's own at a chosen verb.

`tests/shell/test_journal.py`, the object alone:

- `test_two_sets_of_arguments_never_share_a_digest`, over pairs that a joined text would confuse.
- `test_an_entry_reads_back_as_it_was_written`, one case for each kind of reply, `library`, `opened` and `line` among them, and the first slice of an open kept as bytes with a content hash and with a digest.
- `test_a_position_taken_again_drops_what_followed_it`.
- `test_past_its_bound_a_journal_lets_go_of_its_entries_and_says_why`, at `max_bytes` and one byte past it, with standard input counted.
- `test_filling_the_ids_of_reads_changes_no_size`.
- `test_a_large_argument_is_hashed_off_the_event_loop`, by the pool's count of calls.

`tests/shell/test_replay.py`, lines on a file system:

- `test_a_line_run_on_its_journal_asks_and_prints_what_it_did`, over the probe's thirteen lines and more: equal requests, output, statuses, fuel, evidence, hints and saved blocks, and 0 verb calls.
- `test_a_line_cut_at_any_request_goes_on_to_the_same_end`: each line is stopped before each of its requests in turn and run again. The output and the files are those of a run that never stopped, and each change was made once.
- `test_a_wait_in_the_journal_is_not_slept`, by a count of sleeps.
- `test_a_file_read_before_the_stop_reads_the_same_after`, for each row of decision 7's table but the last and for a file read in the trash, on SQLite and, marked for the engine leg, on every Postgres.
- `test_an_open_kept_as_bytes_and_cut_in_the_middle_never_goes_on_in_another_file`, with a file of three slices on a storage that records no session changes, on one that also names no version and no hash, and in the trash, each stopped after its first slice. Unchanged, the bytes are those of a run that never stopped. Changed, the next slice is refused and no byte of the new file is printed.
- `test_a_line_that_removes_what_it_read_can_still_be_run_again`, for `rm`, `mv` and a tool that deletes.
- `test_a_file_moved_by_another_before_the_stop_breaks_the_journal`.
- `test_a_body_destroyed_during_the_wait_is_refused_at_its_path`, and one whose stored hash was changed.
- `test_a_finished_script_is_one_entry`, for a script, a script in a pipeline, a host program, a tool and a connected call; the count of runs on the replay is 0.
- `test_a_script_in_progress_is_gone_on_with_from_its_place`, two deep.
- `test_a_script_changed_during_the_wait_is_refused`.
- `test_a_script_that_may_not_start_again_is_refused_and_no_fallback_runs`: one case each for deleted, bit removed, right revoked, denied by a policy, past the source budget, a first line that now names a program, and a mount put over it whose storage answers `exec` itself. Each has `|| echo x > /w/fallback` after it, and counts 0 changes, 0 program runs and 0 calls of that storage.
- `test_a_stop_at_a_call_made_again_keeps_every_unread_entry`, by a policy that asks about the `exec` only on the replay. The line is then run a third time, to the end of a run that never stopped.
- `test_a_time_limit_is_set_when_the_entries_have_run_out`, by a stand-in for the scope that records when its limit is set.
- `test_a_deadline_that_passes_in_a_replay_is_told_as_a_deadline`, with the module's clock replaced; the script is not blamed and no fallback runs.
- `test_a_nested_line_takes_its_budgets_from_the_record`, with the router's budgets changed between the walks.
- `test_a_storage_that_cannot_be_reached_is_told_as_that_and_not_as_a_conflict`, for a body and for a script that had begun, by its path and by `bash`; no fallback runs.
- `test_refusals_past_the_hundredth_are_counted_again`.
- `test_a_line_started_by_a_tool_or_a_policy_writes_in_no_journal_but_its_own`, and one started by a mount's own `exec`.
- `test_the_first_difference_ends_the_walk`: a journal changed at each position in turn, with 0 live verb calls afterwards, and the message naming that position.
- `test_a_timeout_does_not_count_the_wait`, with the module's clock replaced by one that starts again at zero.
- `test_the_verb_budget_counts_the_replayed_calls`.
- `test_a_line_with_no_journal_hashes_nothing`, by a count.

Others:

- `tests/test_decisions.py::test_guarded_says_whether_a_policy_could_be_asked`: none, one, one removed, inside a policy, and by a session's guard; 0 statements.
- `tests/shell/test_refusal_words.py::test_a_worded_refusal_prints_its_words_and_exits_as_permission_denied_does`, with an entry put in `WORDED_REFUSALS`, over the probe's fifteen commands with `grep -r`, `find` and `grep --files-from`. A second case holds a line break and 2,000 characters. A third holds the mapping empty.
- `tests/shell/test_host.py::test_a_changed_input_of_the_build_changes_the_fingerprint`, one for each constant.
- `crates/vfs-shell/tests/laws.rs::a_denied_reply_exits_as_permission_denied_does_and_prints_its_words`.

Tests in the tree that change: `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`, whose list of replies gains `denied`, and `tests/test_native.py`, whose list of exported names gains `SHELL_FINGERPRINT`. The tests that hold `Permission denied` for a policy's denial stay as they are (READ, `tests/shell/test_refusal_words.py:639-652`).

## Scope

One pull request. No table, no storage method and no public name.

**In**: `src/vfs/shell/journal.py`, new; `src/vfs/shell/host.py`; `src/vfs/shell/host_components.py`; `src/vfs/shell/scripts.py`, where a nested line is started; `src/vfs/shell/invocation.py` and `src/vfs/shell/served.py`, for the words of a refusal; `src/vfs/decisions.py`; `src/vfs/session_guard.py`, for `hold_reads` and the fetch through a guard; `src/vfs/catalogue.py`, `src/vfs/programs/words.py`, `src/vfs/mcp_servers/call.py` and `src/vfs/base.py`, each to take the journal away and to answer the fact where it may not; `src/vfs/result_errors.py`, for `storage_failed`, which leaves `src/vfs/base.py`; `src/vfs/_native.pyi`; `crates/vfs-shell`; `crates/vfs-shell-wasm/src/wire.rs`; `crates/vfs-core/src/shell_binding.rs`, `src/shell_constants.rs`, new, `src/python.rs`, `build.rs` and `Cargo.toml`; the tests above.

**Out**: storing a journal, the kind `line`, the refusal of another build, what a stopped line returns, the words of an answer, and the budget `journal_bytes` with its row on the shell's page, all part 8; the exceptions that stop a step, part 4; a session's policies, part 6; `ctx.interrupt`, and `guarded` for a file system that holds a tool, part 9.

## What the docs must say

Nothing on a published page, since nothing public changes. The docstring of `Journal` states what a replay promises and what refuses it, and the docstring of `line_fingerprint` states when `JOURNAL_FORMAT` is raised.

## Earlier decisions this reverses

- Line source, decision 7: the line's own moves are followed by path. Replaced by the entry's id.
- Line source, decision 6: the vid of a write is kept. Dropped. It served the record of what a line outside a session was shown, which is no longer built.
- Line source, decision 10: a line past the bound ends at its next asked step. It goes on, by the plan's ruling.
- Line source, decision 18: a policy's plain denial prints its reason. Left to part 8.
- Line source, decision 3: the host's evidence is in the line's record. It is on each entry.

## Not checked

- No line was cut and gone on with. The first probe replays whole lines. The last one asks a new host for the second slice of an open, with no line around it. A line cut in the middle of an open, of a feed and of a nested script is for the tests.
- No script was made to start again on a record, since no record exists. The probe shows what a live line answers where the script may not start.
- The change to `HostError` was not compiled. Its uses were found by search.
- Whether two builds of one commit on two platforms give the same module bytes. Where they differ, a line stopped on one is refused on the other, which is safe.
- The memory of a full journal beside the machine's own.
- `find_entries` was not run on a mount with rows under grants. It is called as the system authority, which no grant limits.

## Choices to confirm

1. **When the id of a read file is found.** Taken: when the line stops, and before its own `rm`, `mv` or program. The other side puts the id on every row a read returns, which costs no statement and shows storage a new column.
2. **A script edited while its line waited.** Taken: the resume is refused and says so. The other side goes on with the old text, which would have to be kept.
3. **`timeout` and the wait.** Taken: the time spent waiting for an answer does not count. The other side counts it, and nearly every such line would then be killed as it resumes.
4. **A policy's plain denial inside a line.** Taken: it prints `Permission denied` until part 8. The other side prints the policy's reason from this part on.
5. **A file that another caller moves or deletes between a line's read and its stop.** Taken: the step that asks is refused. The other side keeps the bytes of every read until the line ends.
6. **A script that had begun and may no longer run.** Taken: the resume ends there with a conflict, and nothing after it is run. The other side hands the line the refusal, as a live line gets it, and `|| fallback` then runs over the script's half-done work.

## One line

A line keeps what it was told, in order, with each file it read named by its id and version; run again, it asks the same things and prints the same bytes, and the first request that differs ends it before anything live is run.
