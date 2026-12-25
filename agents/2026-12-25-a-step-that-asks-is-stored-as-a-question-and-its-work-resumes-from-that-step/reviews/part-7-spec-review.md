# Spec review: A line run again on its recorded replies does what it did, and says when it cannot

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 7](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md) whole, as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `ef8a7eb1d6bb`); [the plan](../plan.md) whole; [the line source](../../2026-11-22-an-interrupted-line-replays-its-replies/spec.md) to its decision 22, and decision 7 of [the ask source](../../2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md); the four probes of the part with their saved outputs; and the tree at the places cited. No summary of the spec, account of its writing or expected verdict was given. Probes run, all on SQLite: the part's first probe again, which gave the twelve rows the spec states and the order of the nested line, none of which its saved output holds (M5); one that lists the kind of every reply for nine lines, which showed `grep -c` answered `library`, a script run inside a `feed`, and `/bin/sort` run as a nested line; and one that carries out decision 8's proof as written over nine states of a file, two of them on added mounts. It never proved a wrong entry, and missed one right one, a file read in the trash (M4). The second table of the SQLite and Postgres probe was read and not run again. The time box was 45 minutes, and all thirteen steps were worked inside it. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Does the host's own code rebuild the same state for a stop at every point?** Yes at three of the four points, and in part at the fourth.
   - *Between a start and its first feed, and between two feeds*: yes. All the state is `_running[key]`, a list popped once a feed, and the kept writes rebuild it (READ, `src/vfs/shell/host_components.py:265-321`, `:456-527`).
   - *During gathered input*: yes. The feeds' bytes come from the machine again, and the bound is a constant (READ, `:300-311`, `:490-517`). The run then happens inside the last `feed`, which the part's probe never met. It does nest whole there (EXECUTED, `echo hi | bash /w/in.sh`).
   - *Inside a timeout*: the clock's arithmetic holds, but a call made again can end by its limit with its own entries unread (H1), and the instant the clock is joined is not said (L3).
   - One answer of a `start` has no form in the journal at all: `library` (M1).
2. **Is one list with `opened` enough for nested lines in every shape?** For what is recorded, yes; for what is replayed, not yet.
   - One `exec` runs at most one line, and depth gives one `opened` a level, each cut from its own position (READ, `src/vfs/base.py:4432-4457`; EXECUTED for a script in a pipeline, one fed input, and one under `timeout`).
   - A script whose first line names a shipped word runs that word only where it is a program, by a second `exec` (READ, `src/vfs/base.py:4459-4494`). It leaves `opened` with nothing after it. A shipped word started by its path, `/bin/sort f`, is a nested line (EXECUTED).
   - Waits do not disturb it. They run beside the requests of their step, but take positions after them, and a stop cancels them with no entry (READ, `src/vfs/shell/host.py:855-875`). See L8 for the promise this breaks.
   - What is missing is the call made again that starts no line, or another program, while the first line's entries stand unread: H1.
3. **Can `hold_reads` prove the wrong entry or miss the right one?** It cannot prove a wrong one: a vid is of the mount, the entry and the version.
   - EXECUTED, with the entry checked against the one read: unchanged, moved and moved back, mode changed twice, replaced and then moved back, deleted and restored were each proved and right. Replaced and left so, and deleted, were each not proved. A file of the same path, version and body on another storage put at the same mount path was not proved.
   - A file deleted by a nested script or by a tool is covered, since the ids are found before either runs. A tool left running that deletes later breaks the journal, which is the honest answer.
   - It misses a file read in the trash, which has not changed at all: M4.
   - A mount removed while the line ran leaves its reads unproved, so the journal breaks (INFERRED).
4. **Can a line started by a tool, a program, a connected server, a policy or a background task reach the journal of its caller?** Not by those five.
   - The variable is empty around the first three, and a policy's `consulting` stays in the context that its own tasks copy (READ, `src/vfs/decisions.py:279-285`). A thread and a task copy the context at their making, after the variable was taken away (READ, `src/vfs/catalogue.py:534-537`, `src/vfs/programs/limits.py:364`).
   - `run_word` in `src/vfs/catalogue.py:713` also serves shipped words, which are nested lines. So the variable is taken away around a tool's body there, and not around the whole of `answer_bin_exec`.
   - One path is not named: a mount whose storage answers `exec` itself (L6).
5. **Which places match or copy `HostError` so that `denied` would read otherwise?** In the crate, few.
   - `crates/vfs-shell/src/programs/modes.rs:235` is the only program that treats `PermissionDenied` in a way of its own, and the spec names it. `NotRunnableReason::PermissionDenied` is worked out from a `found` reply and is no reply of the host, so it stays (READ, `machine/exec/lookup.rs:351-376`, `machine/children.rs:69-74`).
   - A `lookup` or an `execute` answered with an error exits 126 with its message, so both read right (READ, `lookup.rs:150-153`, `:255-258`).
   - `message()` and `describe()` return `&'static str` and are what most commands print by; both must return text that can be borrowed from the words. The comparisons with `IsADirectory` in `text/lines.rs:337`, `:405` and `:531` compile unchanged on a type that is not `Copy`.
   - `programs/sed/exec.rs:360-364` compares the *text* with "Is a directory". Only words that read exactly so would exit otherwise. This is a note.
   - The place that would print other words is in Python and not in the crate: `reason()`, by which `edit`, `grant` and every other program of the host prints a refusal. M2.
6. **Does the build fingerprint cover enough, and no more?** Nearly.
   - The package's version is not in the module by another road. The crate's version is embedded (`uname -r` and `--version` print it), but it is a fixed 0.1.0 of its own and not the wheel's (READ, `crates/vfs-core/Cargo.toml:3-4`; EXECUTED).
   - Missing: the module's stack size, and the host's bound on gathered input. And the build script has no way to read three constants it is told to hash. L2.
   - A router's own budgets are not in it, and reach a nested line's digest, where a difference is reported as a changed script. L1.
   - More than is needed: the hints for unknown programs, whose words are in the reply that was kept. It costs a refusal only when a hint is edited, so it is a note.

## Decisions, one line each

- 1, a journal is handed to a line: holds; L9 for what `guarded` does not see.
- 2, a line's start is one value: holds for a typed line; L1 for a nested one.
- 3, by position, with a digest: holds, on two mature systems named by the line source; L4 for "a stop encodes nothing".
- 4, one form a reply: does not hold for `start` answered `library` (M1).
- 5, a program's run kept as its writes: holds, but for the same reply.
- 6, what the host adds: holds; L5 for refusals past the count.
- 7, a reference by id and version: holds on both engines by the saved output, and settles the plan's open item.
- 8, the id found late: holds but for a file in the trash (M4).
- 9, past the bound the line goes on: holds, as the plan rules; the budget's name does not fit the scope (M3).
- 10, nested lines in one journal: does not hold where the call made again does not start the line (H1).
- 11, the build has a fingerprint: holds; L2.
- 12, replay then live by one loop: holds; L3.
- 13, the first difference ends the walk: holds for requests; H1 is the case it does not reach.
- 14, a worded refusal: holds in the crate; one place in the host is missing (M2).

## Acceptance criteria, countable as written

- `tests/shell/test_journal.py`: countable; positions, bytes and the pool's calls.
- `tests/shell/test_replay.py`: countable; requests, verb calls, sleeps and runs. `test_a_script_changed_during_the_wait_is_refused` covers changed text only, which is how H1 would pass. No case reads a file in the trash (M4).
- `tests/shell/test_refusal_words.py`: countable, and cannot pass as designed: `edit` is one of the fifteen commands (M2).
- `tests/test_decisions.py`, `tests/shell/test_host.py` and the law in `laws.rs`: countable.
- Each fails before its code, and none judges by a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one landing, green at its end. `src/vfs/shell/budgets.py` is missing from the list while decision 9 changes it (M3).
- Dependencies: none, as the plan says. Part 8 rests on it, and nothing in the product calls it before that.

## Scale and the production posture

- **Per request of a guarded line**: one hash and one entry, no statement. The journal is bounded at 16 MiB a line, a declared budget.
- **Before a guarded line's own `rm`, `mv` or program**: 2 to 6 statements, cut by the storage's own list budget. A loop that reads and removes a file pays them each turn, in proportion to its own verb calls. This departs from the plan's "no statement until it stops", and decision 8 says so.
- **A replay**: one fetch a file opened, 4 or 5 statements. A line that opened thousands of files spends its new deadline on them; the direction, fetching in lists, is named, so this is no finding.
- **Locks**: none is taken and no row is written. A 10,000-file batch is not touched, since a line has no batch verb of its own.

## Constitution and AGENTS.md checks

The part composes Entry, Mount and Revision, and adds no primitive: a journal has no path. No numpy, no designed cap on scale, no fallback in Python for a hot path, no clock in a test, and no document named in a comment. The standing rule that a read never waits holds.

## Premortem

1. A script stopped half way loses its executable bit during the wait. The resume answers 126 for it, the line's `|| fallback` runs live, and half of the script's work stands beside the whole of the fallback's. H1. This is the most likely cause.
2. The first replay of a line with `grep` in it fails in the encoder, or is answered as something it was not. M1.
3. A host changes a budget between the stop and the answer, and every line stopped inside a script is refused with words that blame the script. L1.

## Findings, most severe first

**H1. A call made again that does not start its nested line leaves that line's entries unread, and the outer line goes on live** ([decision 10](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#10-a-nested-line-writes-in-the-journal-of-the-line-that-runs-it-and-leaves-one-entry-when-it-ends), decision 13). At `opened`, the replay makes the `execute` again, live. Decision 13 finds a changed script by the digest of its `line` entry. That entry is compared only if a nested line starts. It does not start where the script was deleted, lost its executable bit, grew past the source budget, is out of the caller's reach by a revoke, or is denied by a policy now: `exec_streams` then answers a refusal before any line exists (READ, `src/vfs/base.py:4419-4446`, `src/vfs/shell/scripts.py:92-140`). Where the script's first line now names a program, `_exec_first_line` runs that program (READ, `:4459-4494`), with the journal taken away. A time limit that passes during the replay of the script ends it the same way. In each case decision 10's rule, "when the run ends, every entry from `opened` on is replaced by the one entry", then drops the script's record, and the line goes on live. Consequence if built: a script that had made half its changes is reported as never run, `bash f.sh || fallback` runs the fallback, or another program runs live over the half-done work (INFERRED). That is what the outcome forbids: "it is refused there, and nothing live is run after it". Fix text, for decision 10:

> - Where the entry after `opened` is a `line`, the call made again must start that line before it does anything else. The variable that holds the journal says so. A tool, a program, a connected call or a storage's own `exec` that is reached with that entry unread sets `journal.failed`, reason `script`, and is not started. A call that ends with that entry, or any later one, unread sets the same fact, whatever its answer was: a refusal, a denial by a policy, or its time limit. Nothing is replaced and nothing more is run.
> - The time limit of a call made again is counted from the moment the entries have run out, so a replay cannot spend it.

Decision 13's row for a script reads: `a script this line was running has changed, or may no longer run, since the line stopped; nothing more was run`. Tests: `test_a_script_that_may_not_start_again_is_refused_and_no_fallback_runs`, one case each for deleted, bit removed, right revoked, denied by a policy, and a first line that now names a program, each with `|| echo x > /w/fallback` after it, 0 changes and 0 program runs.

**M1. `start` answered `library` has no form in the journal** ([decisions 4 and 5](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#4-each-kind-of-reply-has-one-form-and-only-what-cannot-be-worked-out-again-is-kept)). A program of the host that hands its line back to the shell's library answers `None`, and the reply is `library` (READ, `src/vfs/shell/host_components.py:282-283`). It is the answer to `grep -c a f` (EXECUTED), so it is among the commonest starts. Decision 4 sends `start` to decision 5, whose kinds are `ran`, a refusal, a passed limit, `wants` and `fed`. The line source had `library` in its table. Closes with this text in decision 5, and the kind in `test_an_entry_reads_back_as_it_was_written`:

> - A `start` whose program handed the line back to the shell's library is of the kind `library`, with no payload. The verb calls and refusals it had by then are in `kept`.
> - `opened` at an `execute` that was handed a pipe also answers the question whether the target takes input: it does not, since one that does is opened at a `feed`.

**M2. The host's own programs print a refusal by a fourth place, so `edit` would still print `Permission denied`** ([decision 14](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#14-a-refusal-may-carry-its-own-words-and-its-command-exits-as-it-does-for-permission-denied)). The text reads `WORDED_REFUSALS` "at the three places that turn a refused verb into a reply". `edit`, `grant`, `grep -r`, `find` and the rest print through `reason()`, which takes its words from a table of its own (READ, `src/vfs/shell/invocation.py:395`, `:441-455`). `edit` is one of the fifteen commands of the test (READ, the probe's output), so the test cannot pass, and after part 8 an `edit` that a person denied would say only `Permission denied`. The line source's decision 18 had the host's programs print the words. Closes with this text:

> It is read at four places: `RefusalLog.refusal`, the message of a refused lookup, the message of a refused run, and `reason()`, by which each program of the host prints a refusal. The mapping and the function that cuts and cleans the words stand in `src/vfs/shell/invocation.py`, which the other three already import from.

`src/vfs/shell/invocation.py` joins the Scope.

**M3. `journal_bytes` as a name of `limits` is public, and the part says that nothing public changes** ([decision 9](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#9-a-journal-past-its-bound-or-one-that-is-broken-lets-the-line-go-on-and-says-why-the-line-cannot-be-stopped), Scope, "What the docs must say"). The names of `limits` are `LIMITS`, made from the extension's own `SHELL_BUDGETS`; they are what `fs.cli(limits=)` and `shell_budgets=` accept, and [the shell's page](../../../documentation/reference/shell.md) lists them (READ, `src/vfs/shell/budgets.py:20-28`, `:47`, `:64`). Today `cli` refuses the name (EXECUTED). A test holds the set equal to the extension's (READ, `tests/shell/test_budgets.py:100`). `ShellBudgets` would gain a field, and `budgets.py`, that test and the page are in neither list. A budget whose one effect is that a line cannot be stopped also means nothing to a caller before part 8. Closes with this text for decision 9, in place of its second sentence, and the same said in Out:

> `JOURNAL_BYTES` is the default of the argument `max_bytes` of `Journal`. No budget is named for it in this part. Part 8, which makes the first journal, adds `journal_bytes` to a host's budgets with its row on the shell's page.

**M4. A file read in the trash can never be proved, and the reason given is false** ([decision 8](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#8-the-id-is-found-when-the-line-is-about-to-stop-or-about-to-take-the-file-away)). `cat /trash/w/t` works in a line, and its row carries a version and a vid (EXECUTED). `find_entries` answers the *live* entry at a path (READ, `src/vfs/storage/protocol.py:983`), so nothing is found at the trash's path or at the path the file had (EXECUTED). The journal is then broken with "moved or deleted by another call before the line stopped", though nothing touched the file, and any line that looks in the trash can no longer be stopped. "The probe found this proof right in every case" rests on ids that the probe took *before* each change, so the search by path afterwards was not what it ran. Closes with this text for decision 7, and a trash case in `test_a_file_read_before_the_stop_reads_the_same_after`:

> - A read is also kept as `data` where its path is in the trash, since `find_entries` answers only a live entry by its path.

**M5. The saved output of the first probe holds no row** ("What the code does today", decisions 6 and 10). `a_line_fed_its_recorded_replies_output.md` ends after the head of its table: 300 bytes, with none of the twelve lines and no order of the nested line. The spec cites it for both, and decision 10 rests on "the order listed in the first probe's output". Run again for this review, the probe gave what the spec states: the same requests, statuses and fuel in 12 of 12, 0 verb calls, the bytes the same in 11, the refusals lost in 2, and the inner requests whole between the asking and the answer of `execute` (EXECUTED). So the claims hold and the evidence on file does not show them. It also ran no script inside a `feed`, which decision 10 claims. Closes with: the output captured again in full, with the line `echo hi | bash /w/in.sh` added to the probe; that line does nest inside its `feed` (EXECUTED).

**L1. A nested line's digest holds the router's budgets, so a changed budget is reported as a changed script** ([decision 10](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#10-a-nested-line-writes-in-the-journal-of-the-line-that-runs-it-and-leaves-one-entry-when-it-ends)). A nested line's limits and fuel are the lower of its router's and the outer line's (READ, `src/vfs/shell/host.py:556-565`), and another process may set others. Fix text: "The digest of `line` covers the text, `$0`, the arguments, the directory, the variables and the input. Its payload is the words, the limits and the fuel it started with, and a replay takes all three from it."

**L2. The fingerprint names constants the build script cannot read, and leaves two out** ([decision 11](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#11-the-order-of-requests-is-a-function-of-the-lines-start-its-replies-and-its-build-and-the-build-has-a-fingerprint)). `FUEL`, `FUEL_SLICE` and `MODULE_MEMORY_BYTES` are constants of `src/shell_binding.rs`, which `build.rs` does not compile. `WASM_STACK_BYTES` (`:41`) decides where a deep line ends, and `DEFAULT_STDIN_BYTES` of the host decides when gathered input is refused. The script also reruns only for the files it names, and `Cargo.lock` is not one. Fix text: "The four constants `FUEL`, `FUEL_SLICE`, `MODULE_MEMORY_BYTES` and `WASM_STACK_BYTES` move to `src/shell_constants.rs`, which the binding and the build script both include. The build script names that file and `Cargo.lock` among those it reruns for. `line_fingerprint()` also covers `DEFAULT_STDIN_BYTES`."

**L3. When the clock is joined is not said** ([decision 12](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#12-a-replay-answers-from-the-journal-until-it-runs-out-and-then-the-same-loop-goes-on-live)). Taken at the first live question, the time of a program made again under `timeout` would count as nothing, since the clock is asked before and after it (EXECUTED, the order under `timeout 5`). Fix text: "The difference is taken once for each machine, at the moment the entries run out, and is nothing for a machine that had been given no clock."

**L4. "A stop encodes nothing" is not so** ([decision 3](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#3-an-entry-is-found-by-its-position-and-carries-the-key-and-a-digest-of-its-request)). `hold_reads` writes ids into entries already encoded. Fix text: "So the size of a journal is exact at every moment. A reference is encoded with a blank of an id's 26 characters, which `hold_reads` fills, so its size does not change."

**L5. Refusals past the hundredth, and those seen before, are not decided** ([decision 6](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#6-what-the-host-adds-to-a-line-is-kept-beside-the-reply-that-caused-it)). The log drops one seen before and only counts one past 100 (READ, `src/vfs/shell/host_components.py:108-118`). Keeping each in full would fill the journal in a loop; keeping none past 100 would lose the count. Fix text: "`facts` holds a refusal only where the log took it as new. One that the log only counted adds 1 to `unkept`, a sixth field, and a replay adds it to the count."

**L6. A mount whose storage answers `exec` itself is not among the calls that take the journal away** ([decision 10](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#10-a-nested-line-writes-in-the-journal-of-the-line-that-runs-it-and-leaves-one-entry-when-it-ends)). It is a host's own code (READ, `src/vfs/base.py:4334`, `src/vfs/storage/protocol.py:588`), and a line it runs on another file system would write in this journal paths that mean something else here. Fix text: "Four kinds of call take it away again for their own length: a tool's body, a program's run, a connected server's call, and an `exec` that a mount's own storage answers." `src/vfs/base.py` joins the Scope.

**L7. Two citations point at types and not at the methods** ("Builds on"). `src/vfs/storage/session_changes.py:120` and `:210` are `VersionReadTarget` and `PathNow`. Fix text: "(READ, `src/vfs/storage/protocol.py:975` and `:993`)".

**L8. "No `sleep` is slept twice" promises more than the design gives** ("The outcome wanted"). A wait asked in the same step as the request that stops is cancelled with no entry, and waits its whole time after the resume (READ, `src/vfs/shell/host.py:871-874`). Fix text: "no `sleep` that had ended before the step that stopped is slept again; one that was still running starts again."

**L9. `guarded` sees policies and not tools that ask** ([decision 1](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#1-the-journal-is-an-object-given-to-a-line-and-a-line-given-none-is-as-it-is-today)). By the plan's part 9 a tool may ask on a file system with no policy, and a line that calls it would have no journal and could not be stopped. The line source's decision 4 had the same test cover both. Fix text: "Part 6 extends it to a session's own policies, and part 9 to a file system that holds a tool, since any tool may ask."

## Checked and found clean

- **The facts of the tree.** The 17 requests, the order of answers, the `Copy` enum, the refusal of `chmod`, the words asked of the store at each start, the clock of the process, `sha2` in the lock file and the law on key lists are as stated (READ at the lines cited). `find_entries` and `read_versions` exist as described, but for L7.
- **The reference by id.** The saved output shows both engines agreeing on all 21 rows, the refusal of a destroyed file, and the statement counts of decision 8's table.
- **The plan's rulings.** Nested lines in one journal, tools not journaled one by one, waits kept as done, and a line past the bound going on are each kept. `denied`, `decisions.guarded`, `journal.py` and `SHELL_FINGERPRINT` are the names the plan gives this part.
- **The host's programs started again from their top.** Each of the thirteen makes at most one change, as the last verb of its run (READ, `src/vfs/shell/programs.py:257`, `:268`, `:329`, `:729-737`, `:601-615`), so running one again repeats reads only.
- **Choices to confirm.** The five name both sides, and each takes the side that refuses or adds nothing public.
- **A digest and no argument** is kept, and the conflict's data hold keys and names only, so no content leaves by a refusal.
- **Notes.** `sed` compares a refusal's text with "Is a directory". The hints for unknown programs are in the fingerprint and need not be. The first line a process ran under tonight's load passed its deadline and the next did not; that is the machine's load and no finding.
- **Not reached**: a change to `HostError` was not compiled; the rest of the line source past its decision 22 was not read; the Postgres leg of the third probe was not run again.

## Disposition

2026-12-25, after round 1.

- **H1**: taken in decision 10, under "A script that had begun must begin again, or the walk ends", in decision 13's row and in Tests, and listed as choice 6. The cases were run first (`probes/part-7/what_answers_before_a_script_starts.py`): a script deleted, without its bit, out of reach, denied by a policy, past the source budget or handed to another program starts no line, and the fallback runs. Four additions. A stop that passes through the call made again is not an end, and keeps every unread entry, since a policy may ask something new there. A line's own deadline that passes while entries are unread is told as that deadline and not as a changed script. Where nothing follows `opened`, the call made again is an ordinary live call. The rule is held by one context manager, `outside_a_journal()`.
- **M1**: taken as written in decision 5, with `library` in the entry test. The kinds of every reply over the lines are now printed by the first probe.
- **M2**: taken in decision 14, with one departure: the places are five and not four. `_stat_error_message` in `src/vfs/shell/served.py` words the path that `grep -r` and `find` are given, and does not pass through `reason()` (EXECUTED, `probes/part-7/which_functions_word_a_refusal.py`). `served.py` and `invocation.py` are in the Scope, and the test gains `grep -r`, `find` and `grep --files-from`. The mapping is looked up by the exact kind.
- **M3**: taken as written in decision 9 and in Out.
- **M4**: taken as written in decision 7, with the trash case in its test. The proof was run in the order a stop asks it, on SQLite and on Postgres 16 (`probes/part-7/what_the_proof_finds_when_it_is_asked_late.py`), and decision 8 now cites that run in place of the older one. Added in decision 4: where an open is kept as `data`, each of its slices is.
- **M5**: taken. The output was captured again in full, with `echo hi | bash /w/in.sh` added, so the lines are thirteen. The probe of sizes was also run again with an id of 26 characters in place of 36: a reference is 264 bytes, and 16 MiB holds the reads and states of about 45,000 files.
- **L1**: taken as written in decision 10, with a test.
- **L2**: taken as written in decision 11, and the new file is in the Scope.
- **L3**: taken as written in decision 12.
- **L4**: taken as written in decision 3, with a test that the size does not change.
- **L5**: taken in decision 6 as the field `unkept`, with a test.
- **L6**: taken as written in decision 10, with `src/vfs/base.py` in the Scope and the case in two tests.
- **L7**: taken as written in "Builds on".
- **L8**: taken as written in "The outcome wanted".
- **L9**: taken as written in decision 1 and in Out.
- Beyond the findings, decision 13 now says what a body whose fetch fails for a passing reason sets: the storage's own fact, and not a conflict.

## Round 2

Dated 2026-12-25, the last round. By another fresh reader. The amended text (SHA-256 beginning `0da7aad7505b`) was read whole from the working tree against round 1 and its Disposition, with the plan, the saved outputs of the seven probes of the part, and the tree at the places the amendment touches. Five throwaway probes were run on SQLite, with what each showed: which paths of the root have a live entry that the proof of decision 8 finds (a stored script and a shipped word in `/bin`, and a file in a session's folder, do; one in the trash does not, and a connected server's file has no vid); a slice of an open asked of a fresh host after the file changed (M6); a script whose storage cannot be reached (L10); and a time limit opened with no end and set later from inside, which ended the call as decision 10 needs. The part's own probes were read and not run again. The labels are those of the first paragraph.

**Round 1's findings.**

- **H1: closed.** The rule stands in decision 10, with its row in decision 13, two tests and choice 6. The saved output shows each case starting no line today, and the fallback running (READ). One thing the wide rule now says wrongly is L10.
- **M1: closed.** `library` has its kind in decision 5 and its case in the entry test, and the first probe now prints it among the kinds (READ).
- **M2: closed.** The mapping stands in `invocation.py`, and the fifth place is real (see the departures).
- **M3: closed.** No budget is named in this part, and Out gives it to part 8.
- **M4: closed.** A read in the trash is `data`, and the proof was run in the order a stop asks it, on both engines (READ, the saved output). What `data` leaves out for an open cut in the middle is M6.
- **M5: closed.** The output holds thirteen rows, both orders of a nested line, and the kinds (READ). The table of the spec agrees with it.
- **L1 to L9: closed**, each with its fix text in the place named (READ).

**The departures, judged.**

- **A stop passes through the call made again and keeps every unread entry: sound.** It is what the plan rules for a policy that asks something new about the `exec`. L11 says what happens to the request in hand.
- **A deadline that passes while entries are unread is told as a deadline: sound.** The script did not change, and nothing is run after it.
- **Where nothing follows `opened`, the call made again is an ordinary call: sound.** A tool or a program that changed a file cannot be stopped, by parts 8 and 9, so no half-done work is there.
- **One context manager, `outside_a_journal()`: sound.** It stands at the four places where another body starts, and a shipped word that is no program keeps the variable (READ, `src/vfs/base.py:4235-4281`).
- **The limit's scope opened with no end: sound.** `asyncio.timeout(None)` set again from inside a deeper scope of the same task ended the call by its own scope (EXECUTED).
- **Five places that word a refusal, and not four: right.** A search of `src/vfs` for `host_error_code`, `host_error_message` and `reason` finds no sixth (EXECUTED). The mapping looked up by the exact kind is right, since a missing right and a policy's denial share a parent.

**The questions, on the amended text.**

1. *The host's own code on a replay*: it rebuilds its state at all four points. The time limit is now set when the entries have run out. What it does not rebuild is the version an open saw, where the open is `data`: M6.
2. *One list with one `opened`*: enough, for what is recorded and for what is replayed. Waits take positions after the step's other requests, so a nested line between them moves nothing.
3. *`hold_reads`*: it proves no wrong entry in the ten cases on either engine (READ, the saved output), and the right one it missed is now `data`. A session's folder and `/bin` are proved by their own paths (EXECUTED).
4. *Another line in the journal*: none of the five, and a mount's own `exec` is now the fourth kind that takes the journal away.
5. *Places that treat `HostError` or its words*: five in the host, and in the crate those round 1 named.
6. *The fingerprint*: it covers what moves the order. The hints for unknown programs are more than it needs, which stays a note.

**M6 (new, Medium). An open kept as `data` has no version, so an open cut in the middle goes on in another file's bytes and says nothing** ([decision 4](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#4-each-kind-of-reply-has-one-form-and-only-what-cannot-be-worked-out-again-is-kept), [decision 7](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#7-a-read-is-kept-as-a-reference-to-one-version-of-one-entry-by-its-id)). The amendment keeps each slice of such an open as its bytes and whether they end the file. A file is read in slices of 65,536 bytes (EXECUTED), so `while read l; do rm "$l"; done < f` can stop with some slices given and others not. After the replay the host has no record of that open. Its next slice is then taken for a first read: a fresh `OpenFileCache` asked for the second slice, after the file was written over, gave the new file's bytes and kept no fact. The same cache, told what the open had seen, answered the refusal of today, "the file changed while it was open" (EXECUTED; READ, `src/vfs/shell/host_components.py:189-215`). It is reached by a file in the trash whose path another deleted file has taken, and by any file on a mount whose storage records no session changes (INFERRED). The wait may be days. Consequence: a line acts on a list made of two files, which is what the design refuses everywhere else. The promise that an open sees one body is written for references alone, and no test cuts an open that is `data`. Closes with this text in decision 7, after the two bullets on `data`:

> - The first entry of an open kept as `data` also holds the version and the content hash its row had, and nothing in their place where the row had none. A replay registers the open with them, as a live first read does. So a slice asked for after the entries have run out reads the file again and is refused with "the file changed while it was open" where either differs, by the check that a body which gave way meets today. Where a terminal `cat` read such a file, its body is its slices joined.

In the table of decision 4, the first row's second form becomes "Or `data`: the bytes, whether they end the file, and on the first of an open the row's version and content hash". Test, in `tests/shell/test_replay.py`: `test_an_open_kept_as_bytes_and_cut_in_the_middle_never_goes_on_in_another_file`, with a file of three slices on a storage that records no session changes and one in the trash, each stopped after its first slice: unchanged, the bytes are those of a run that never stopped; changed, the next slice is refused and no byte of the new file is printed.

**L10 (new, Low). A storage that cannot be reached is told as a script that has changed** ([decision 10](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#10-a-nested-line-writes-in-the-journal-of-the-line-that-runs-it-and-leaves-one-entry-when-it-ends), under "A script that had begun must begin again, or the walk ends"). "Whatever its answer was" takes in an outage. A script whose storage could not be read answered a refusal of 126 with `vfs.unavailable.backend`, by its path and by `bash` (EXECUTED). On a replay that would be the conflict "a script this line was running has changed, or may no longer run", which is false and not retryable, while decision 13 gives an outage at a body its own fact. Fix text, after the second bullet of that list:

> - Where the answer's fatal fact is `vfs.unavailable` or beneath it, `journal.failed` is that fact and not a conflict, as for a body that cannot be fetched: the script may be as it was, and a later try may succeed.

`test_a_storage_that_cannot_be_reached_is_told_as_that_and_not_as_a_conflict` gains the case of a script that had begun.

**L11 (new, Low). The request in hand is not said to survive a stop at a call made again** ([decision 13](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md#13-every-request-is-checked-against-its-entry-and-the-first-difference-ends-the-walk)). `journal.in_hand` is "the request in hand at a stop". When a policy asks something new about the `exec` made again, the request in hand is that `execute`, while the unread entries end at a deeper request. If `in_hand` were set to the `execute`, the third walk would read the kept entries to their end, compare the deeper request with it, and refuse a line that did nothing else (INFERRED). Fix text, for the bullet on `in_hand`:

> A stop that comes while entries are unread leaves `in_hand` as it was, since the entries still end at the earlier request. The call made again is checked by its `opened` entry.

`test_a_stop_at_a_call_made_again_keeps_every_unread_entry` then runs the line a third time, to the end of a run that never stopped.

Not reached: a change to `HostError` was not compiled, no journal exists to be run, and nothing was run on Postgres for this round.

Disposition of round 2, on 2026-12-25: **M6** is taken in decisions 4 and 7, Cost and Tests, with one addition: where the row has no content hash, the first entry also holds the SHA-256 of the body, because a storage may name neither a version nor a hash, and the fix text alone then went on in another file's bytes (EXECUTED, `probes/part-7/what_an_open_goes_on_in_when_its_record_is_bytes.py`); **L10** is taken in decision 10 and Tests, widened from `vfs.unavailable` to every kind the tree already takes for a storage's failure (`_storage_failed`, `src/vfs/base.py:7312`), and decision 13 gives exit code 124 to any `vfs.timeout`; **L11** is taken as written in decision 13, with the third run in its test; no third round is held.

## Verdict

Not yet: H1, a nested script that cannot start again lets the line go on live over its half-done work; and M1 to M5. On the uncommitted draft over `0b0dbfda`, SHA-256 beginning `ef8a7eb1d6bb`.

2026-12-25, round 2, re-read on the amended draft over `0b0dbfda`, SHA-256 beginning `0da7aad7505b`: Not yet: M6, an open kept as bytes and cut in the middle goes on in another file's bytes. H1, M1 to M5 and L1 to L9 are closed, and L10 and L11 are write-ins. The fix text of M6 closes it as it stands, with its test.
