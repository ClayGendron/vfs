# Spec review: `exec` of a wasiverse word runs it as the caller, and a line can type the word

Reviewed on 2026-12-22, round 1: [the spec](../part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md) as an uncommitted draft over `14eed554` and what followed it, by a fresh reader that did not write it. It replaces the review of the text of 2026-12-17, which git holds and which was not read before the findings below were formed. Read with the spec: [the plan](../plan.md); parts [2](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md), [3](../part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md), [4](../part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md) and [5](../part-5-a-run-is-bounded-by-the-lines-budgets.md) as they stood at 04:53 UTC; the spec's own probe and its output; `AGENTS.md`; [the constitution](../../../context/standards/constitution.md); [the spec template](../../templates/spec.md); wasiverse 0.1.0 at tag `wasiverse-v0.1.0`. Not given: any summary of the spec, any account of how it was written, any expected verdict. Box: 45 minutes, kept, about 15 used.

Probes run, all from a scratch folder and none kept, on the spec's own probe with other lines: a word closed by a posture and by a policy, then reached by another name; `rg` with piped input; six working directories whose names wasiverse refuses; a root that masks `exec`, one that masks `write` and one whose permission is `read`; a module in `/.jq`; a line that waits behind a program at `lines` of 1; a Perl and a jq file beside the script; a posture set before the entry exists; the ladder of `tests/lint/test_code_shape.py` over the imports this part needs. The probe's provider answers by path, as the spec says of its own.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **Does the text fit spec 5's code as it is?** Yes at every place cited, but for its imports. READ: the closure is `src/vfs/base.py:4175-4201` and the three refusals stand before `with exec_depth()`; schema arguments, the policies and `--help` come first (`src/vfs/catalogue.py:672-696`); a word with no entry in the catalogue answers "the tool is not available in this process" (`src/vfs/base.py:4293-4294`); `_tools_ready` holds no `await` before it reads the catalogue (`:6578-6595`), so `_programs_ready` cannot run twice on one loop. A second start writes only what differs. `add_tool` before the start is kept, since `with_programs` works on the catalogue as it then is. The imports are M2, and the call of wasiverse is H1.
2. **Can a caller run or learn of a program that is closed to it?** Yes: 16 of the 24 words run again through `utils`, and `rg` and `jq` through `ripgrep` and `jaq` (H2, EXECUTED). Nothing else was found: a closed word answers 127 and is in no listing, a posture set at `/bin/perl` before the entry existed held once it did (EXECUTED), and the hint table no longer names a hidden word. The reverse holds in three states of the root, where a shell word typed in a line runs and a program does not (L1, EXECUTED).
3. **Is what a run is handed, and what `exec` answers, decided and true?** Nearly. `rg` does not read a pipe (M1, EXECUTED). A directory that exists can answer 125 (L3, EXECUTED). What the refusals of decisions 8 and 10 print is not said (L4). The keywords of decision 9 are parameters of `run_async`, and none it leaves out opens anything: `grants`, `tools`, `gate`, `on_host_call`, `import_path`, `local_imports`, `results` and `determinism` are off by default (EXECUTED, by its signature).
4. **Is the count right, and are collisions decided?** 112, 136 and 142 are right: 31 words, of which 7 are withheld and `sed` is one name in both sets (EXECUTED). Not in the table: a root that cannot be written holds 0 entries (L1). Collisions are decided in both orders and for a stored entry.
5. **Does anything hold the loop, a lock or a transaction, or grow with the corpus?** No lock or transaction, and nothing that grows. A run does hold its line's turn, so the sentence that no read waits is too strong (L5, EXECUTED).

## Decisions, one line each

- 1, `ShippedWord.program`: holds. READ: no face of `/bin` reads the entry's type but `with_removed`, `answer_bin_exec` and `answer_bin_takes_stdin`, and each does right by a word that names a program.
- 2, `with_programs`: holds; `words_held` reads `shipped_catalogue()` and so does not see the added words (READ, `src/vfs/catalogue.py:638-651`).
- 3, `UNSERVED_PROGRAMS`: holds; the seven words are counted right.
- 4, the manual as shipped: holds at 45,739 bytes (EXECUTED); its call is H1.
- 5, added at the start: holds; it repeats a state part 2 already keeps (L8).
- 6, the counts: right, one state missing (L1).
- 7, the branch: holds.
- 8, `run_program`: its type for the router does not fit part 4 (M3).
- 9, the one call: contradicts part 2 (H1).
- 10, the two refusals: hold; what is printed is not said (L4).
- 11, the directory: true for an absent one, silent on a refused name (L3).
- 12, the environment: true of the tree (READ, `src/vfs/shell/host.py:391`, `:603`, `:813-824`); the reason about `HOME` is wrong for a caller with no home (L2).
- 13 and 14, a program that exited: hold.
- 15, every other end: agrees with part 5's table row by row.
- 16, refusals and faults: holds; its cost to a reader is not said (L6).
- 17, whole input and output: holds. `rg` is M1.
- 18, the 17 hints: the list is exact (READ, `src/vfs/shell/unavailable.py`).
- 19, `--help`: holds.
- 20 to 22, names an application uses: hold.
- 23, the suite: holds, and the parts' tests in a fresh interpreter are not touched by it.

## Acceptance criteria, countable as written

- `tests/test_catalogue_programs.py`: five, each a set, an order or a hash. Countable.
- `tests/programs/test_words.py`: countable. `test_the_call_is_handed_…` is the one that would catch H1, and today it pins the wrong object. No case covers another name of a closed word (H2) or a root that is not written (L1).
- `tests/programs/test_word_runs.py`: countable. No case covers `rg` with a pipe (M1) or a file imported from beside a Perl or jq script (L9).
- `tests/test_tools.py`, `tests/shell/`, `tests/test_suite_guards.py`: countable. The test the hints touch is named by its file and is at `tests/shell/test_refusal_words.py:445-458`.
- No criterion names a clock.

## The diagram and the scope

- The diagram: none. The template for `agents/` asks for none, and no part of this directory has one, so this is a note.
- The scope: one landing, green at its end, since every count a test of spec 5 pins is kept by decision 23. Two files are missing from it (M2, L7).
- The dependencies: spec 5 is built on its branch; parts 2 to 5 are named and not built, and part 2 is reviewed "Fit to build". The order is right. Parts 2 and 4 disagree with this text at two names (H1, M3).

## Scale and the production posture

- Added at a start: 24 texts of 45,739 bytes and at most 24 rows, in the one `write_tools` a start makes already. Nothing rides on the corpus.
- Added to a verb call: nothing where no program is typed. The rights question of a line still asks 112 paths (READ).
- Held by a run: its bytes, bounded by part 5; its line's turn (L5).
- No statement grows, no cap is designed, and no engine is treated apart.

## Constitution and AGENTS.md checks

- Article 1: the part composes Entry and Namespace and adds no primitive. Article 2: a refusal is a classified `Run`. Article 3: a program is a process whose files are the caller's names. Article 4: only verbs and `SupportsToolEntries` are asked. Article 5: bounds are declared, and part 5 holds them.
- No numpy, no fallback in Python, no `assert` that validates, no name of a document in a comment, and tests count.
- `tests/lint` would fail on the imports (M2).

## Premortem

- A host closes `/bin/sha256sum` or denies it by a policy, reads in the production page that this closes the word, and finds it run through `utils`. This is H2.
- A container sets `VFS_TRUST_COPIED_PROGRAMS=1`, and every run compiles its program all the same, because the run did not go through the object that holds the setting. This is H1.
- A caller pipes a log into `rg`, gets matches from other files with status 0, and believes them. This is M1.

## Findings, most severe first

1. **H1. The run and the manual go round part 2's one `Wasiverse`** (decisions 4 and 9, Tests). Part 2 decision 7 says every use of wasiverse goes through `shared_wasiverse()`, names `run_async` and `manual` among its methods, and holds it by `test_every_call_of_wasiverse_goes_through_the_one_object`. Decision 9's code calls `wasiverse.run_async(` and decision 4 calls `wasiverse.manual(word)`. Built as written, part 2's test is red; with that test loosened, a host that set `VFS_TRUST_COPIED_PROGRAMS=1` gets no trust on any run, so Python compiles for 38 s in each container. Fix text. Decision 9's code begins `await shared_wasiverse().run_async(`, and its first sentence reads: "**`words.py` holds the one call of `run_async` in vfs, a method of part 2's `shared_wasiverse()`**, inside `start`, whose argument `limits` is the budget's keywords". Decision 4 begins: "**A word's manual is `shared_wasiverse().manual(word)`, served as it ships.**" Tests: "A double stands for the object `shared_wasiverse()` answers unless a program is named." Builds on, part 2: add "`shared_wasiverse()`".
2. **H2. Closing a word does not close its program, and the text says it does** (The outcome wanted, third bullet; Security, third bullet; the production page). With a posture of `none` at `/bin/rev`, `rev f` answered 127 and `utils rev f` ran. With `/bin/rg` and `/bin/jq` closed, `ripgrep` and `jaq` ran. A policy that denied `/bin/sha256sum` refused `sha256sum` and let `utils sha256sum` print the sum (EXECUTED). So a rule at any of 16 entries is passed by typing one word more, and the page would tell a host the opposite. Each run still reaches only its caller's files, so what fails is the statement and not the gate. The cheaper side keeps the plan's counts and says what is true. Fix text, in place of "and says how to close one word: a posture of `none` at its path": "and says how to close one program: a posture of `none` at the path of each of its words. `utils NAME` runs each of the other 16 words of `utils`, `ripgrep` is `rg` and `jaq` is `jq`, so a posture, a grant or a policy at one name does not hold for another (EXECUTED). To close `rev`, close `/bin/rev` and `/bin/utils`." Add to Tests, in `test_word_runs.py`: "`test_a_closed_word_still_runs_by_its_programs_other_names`, marked `programs("utils")`: `/bin/rev` closed, `rev` 127 and `utils rev` 0; `/bin/utils` closed too, both 127." Add to Choices to confirm: "Whether `utils` is a word. The side taken: yes, as wasiverse ships it, and the page says that it runs the other 16. The other side leaves out that one name, so that each entry decides its own word, and `/bin` holds one entry fewer in each count."
3. **M1. `rg` does not read a pipe, and answers from the tree with status 0** (The outcome wanted, "a shell word on either side"; decision 17; the reference page). In a folder with a file `log`, `echo zzz-from-pipe | ripgrep zz` printed `log:zzz` and not the piped line, and `ripgrep zz < /w/log` searched the folder too. With `-` as its path it read the pipe (EXECUTED). ripgrep reads its input unasked where it can tell that a pipe is there, so a caller expects the first form to work, and it gives a wrong answer with no sign. `awk`, `jq`, `perl`, `diff -`, `less` and `sqlite3` read theirs (EXECUTED). Nothing in vfs can put it right, since decision 9 changes no word. Closes with this text in decision 17: "**`rg` reads its input only where `-` is its path.** With no path it searches the working directory, even with a pipe connected (EXECUTED), so `cat log | rg x` answers from the folder's files. The reference page and the shell page say to write `cat log | rg x -`, or `grep`. It is an ask of wasiverse: `rg` should see that input is connected, as ripgrep does on a host." Add to `test_word_runs.py`: "`rg` with input and `-`, which reads it, and without `-`, which does not." Add the ask to the plan's list.
4. **M2. The new module has no place in the ladder of imports, and `tests/lint` refuses it** (Scope). `words.py` needs `ShippedWord` and `LeftToolTasks` from `vfs.catalogue` and `RouterLines` from `vfs.shell`, while `vfs.catalogue` and `vfs.tools` need `PROGRAM_WORDS` from `vfs.programs.store`. Part 2 puts `vfs.programs` on the rung of `vfs.results`, below all of them, and the ladder judges a package as one unit unless a module is named. With part 2's rung in place, `ladder_faults` refused `vfs.programs.words -> vfs.catalogue`, `vfs.programs.words -> vfs.shell.host`, `vfs.programs.limits -> vfs.catalogue` and `vfs.programs.caller_files -> vfs.shell.host_components` (EXECUTED). Parts 3 and 5 have the same gap. Closes with this text in Scope: "`tests/lint/test_code_shape.py`, where `vfs.programs.words` is named in `LAYERS` on a rung of its own between `vfs.catalogue` and `vfs.base`, above `vfs.programs.limits` and `vfs.programs.caller_files`, which parts 5 and 3 name: `limits` directly above `vfs.catalogue`, and `caller_files` directly above `vfs.shell`. `vfs.programs` itself, with `store.py`, stays where part 2 puts it, and its `__init__.py` imports none of the three."
5. **M3. The router's type fits neither of the two things done with it** (decisions 8 and 12). Decision 8 types it `Router` and hands it to `CallerFiles`. Part 4 decision 25 takes a `ProgramRouter`, because `Router.write` names no `if_vid`, so `ty` refuses the call. Decision 12's `start_environment` in turn needs `keeps_homes()`, which `Router` has (`src/vfs/shell/invocation.py:284`) and `ProgramRouter` does not name. Decision 12 gives no signature. Closes with this text. Decision 8: `router: ProgramRouter`, `env: Sequence[tuple[str, str]]`, and "The closure makes `env` by `start_environment`, so `run_program` never asks the router for more than its verbs. A session's guard is handed as it is, by part 4 decision 25." Decision 12: "`start_environment(fs: Router, authority: Authority, env: Mapping[str, str] | None) -> list[tuple[str, str]]`, in `src/vfs/shell/host.py`, drops `PWD`, sets `HOME`, and adds `TMPDIR`. `run_script_streams` and the closure of `_exec_core` call it."
6. **L1. Three states of the root in which a line's shell words run and no program does** (decision 6, the reference page). With `permissions="read"`, and with `write` masked, `/bin` held 0 entries, `tr` ran in a line and `rev` answered 127. With `exec` masked, `/bin` held 136, `tr` ran in a line and `rev` answered 126 (EXECUTED). A root storage that keeps no tool entries is the same (READ, `src/vfs/base.py:4261-4263`). This is spec 5's rule for a tool, and with the hints gone nothing tells a caller why. Fix text, after the table of decision 6: "The table is for a root that vfs may write at `/bin`. Where the root's permission is `read`, where `write` is masked on it, or where its storage keeps no tool entries, no entry is written and every program answers 127 or 126, though a line still runs the shell's words. Where `exec` is masked, the entries stand and a program answers 126. The production page says that a file system that serves programs needs a root the system may write." Add a case for the read-only root to `test_bin_holds_112_entries_with_no_program`.
7. **L2. A caller with no home shares `HOME` with everyone** (decision 12, Security). `HOME` is `/` for a caller with no name, for a set of subjects and in a file system without homes. One caller wrote `/.jq/h.jq`, and another with no name ran `import "h"` and got it (EXECUTED). The reason in decision 12 says nobody else writes there. Fix text, in place of "and a caller's home is the folder nobody else writes unless it is shared": "and a caller's home is its own. A caller without one has `HOME=/`, so a jq script of its own that imports a module with no `search` key and no `-L` reads `/.jq`, which any caller who may write at `/` can fill (EXECUTED). It is read as the caller, and the reference page says to name the folder."
8. **L3. A directory that exists can answer 125** (decision 11, the reference page). `/work/d:1`, `/work/back\s`, `/work/end.` and `/work/aux` each answered `wasiverse: cannot enter working directory /work/d:1: Invalid argument`, 125, where `cat` in the same directory worked (EXECUTED). `rg` over a tree that holds such a name, or over `/`, which holds `/bin/:`, prints an error for it and exits 2 (EXECUTED). Fix text, added to decision 11: "A directory whose path holds a name wasiverse refuses, with a colon or a backslash, ending in a dot or a space, or a device name of Windows, answers the same status with `Invalid argument`: every program fails there, and a shell word does not (EXECUTED)."
9. **L4. What a refusal made before the run prints is not said** (decisions 8 and 10). The closure's refusals carry no streams, and a line then prints the reason itself (`src/vfs/shell/host_components.py:575-585`); the shell's own refusal of a surrogate prints its line. Fix text, added to decision 8: "Each refusal made before `within` is `ExecStreams((), run_of(refused("exec", error)))`, with empty streams, as the closure's other refusals are, and a line prints its reason."
10. **L5. A read typed in a line can wait on a run** (Cost). A program holds its line's turn for as long as it runs and while it waits for a place. At `lines` of 1, another caller's `cat` in a line finished after a program did, and a `read` called directly finished before (EXECUTED). It is so of any long line today. Fix text, in place of "A read never waits on a run": "A verb called directly never waits on a run. A line does wait where every turn is taken, and a line that runs a program holds its turn until the program ends, its wait for a place included: 4 lines a core by default against 4 places. Its deadline bounds that wait."
11. **L6. Every run of two words carries a warning its caller did not cause** (decision 16, choice 3). Part 3 decision 21 keeps what `rg` meets at `/etc/gitconfig` and `sqlite3` at `/dev/urandom` (READ), so each run of either is a success with a refusal beside it. Fix text, added to choice 3: "Its price: every run of `rg` and of `sqlite3` holds one warning for a file the program looks for at its start. The page names the two, so that a caller does not read them as a failure."
12. **L7. What the docs owe** (Scope, The docs). Part 4 gives this page four things and the list names only the table; the docs build refuses a page `documentation/navigation.json` does not list (READ, `docs-app/src/lib/docs/content.server.ts:58`). Fix text: "`documentation/navigation.json` lists `/reference/programs` beside `/reference/shell`." And to the page's line add: "that a program told `ESTALE` should read the file again; that `awk` and `node` can exit 0 when a save was refused, so the warnings must be read; and that a rewind of the turn puts a program's changes back".
13. **L8. Two records of one read** (decision 5). Part 2 decisions 10 and 11 have `_tools_ready` call `downloaded_programs()` and keep the answer in `self._downloaded_programs`, `None` until then. Decision 5 gives `_programs_ready` a note of its own. Fix text: "`_programs_ready()` is where part 2's call now stands. It returns at once where `self._downloaded_programs` is not `None`. Otherwise it keeps the answer there and, under `_tool_lock`, sets `self._catalogue`."
14. **L9. The plan's import of a file beside the script has no test for Perl and jq** (Tests; the plan, The outcome wanted). Both work: `use FindBin; use lib $FindBin::Bin; use M;` ran from two directories, and `import "h" as h {search:"./"};` did under `-f` (EXECUTED). Parts 9 and 11 test their own two languages alone. Fix text, added to `test_word_runs.py`: "`perl`: a script that loads the module beside it. `jq`: a `-f` file that imports the one beside it by `search`."

## Checked and found clean

- A tool's entry written over, and an entry left by a store that shrank, answer as decisions 21 and 22 say (READ, the probe's saved output and `src/vfs/catalogue.py:219-254`).
- A posture set at `/bin/perl` before any start held once the entry was written (EXECUTED), so a host can close a word before it downloads it.
- The 24 words, their six programs and the alias pairs match `catalog()` (EXECUTED).
- Schema arguments, a path beneath a word, a hidden word, a denied word, `--help` in a pipe, `timeout`, `xargs`, `find -exec`, a stored script and a command substitution (READ in the saved output, which the code read explains).
- An empty input and none are one thing to a program (EXECUTED with `jq .`).
- A variable's name with a space and a value of 1 MiB, a word of 30 MiB and 200,000 words were each taken by wasiverse with no exception (EXECUTED), so decision 10's two cases are all that `exec`'s gate lets by.
- `sqlite3` made and read a database file over part 4's prototype (READ, `a_prototype_write_half_over_vfs_verbs.txt`), which answers one line of the spec's Not checked.
- `answer_of`, `stdin_refusal`, `budget_for`, `RunMeter`, `within`, `run_places` and `files_gone` are used with the names and the order part 5 and part 2 give them (READ).
- Not reached: Postgres, macOS and Windows; a run through a session with part 4's guard; any effect of 24 more manuals on what `search` ranks first.

## Disposition

Answered on 2026-12-22 in the amended text. Decision numbers are the amended text's.

- H1: taken. Decisions 5 and 9 call `manual` and `run_async` as methods of `shared_wasiverse()`, and the tests' double stands for that object.
- H2: taken on the other side. `utils` is withheld for good by a constant of its own, `WITHHELD_WORDS` (decision 4). So 23 words are served, and `/bin` holds 112, 135 and 141. The text and the page say that a program is closed by closing each of its words, with a table, and `test_a_program_with_every_word_closed_runs_by_no_word` holds it. Choices 4 and 5 give the other sides.
- M1: taken in decision 17, in the tests and in both pages. The ask of wasiverse is named there; the plan's list is still to gain it.
- M2: taken in Scope, with a rung for `vfs.programs.words` above `vfs.programs.limits` and below `vfs.base`. Parts 5 and 3 name those of `limits` and `caller_files`.
- M3: taken in decisions 8 and 12. `run_program` also takes `windows`, for part 3's later windows through a session.
- L1: taken after the table of decision 6, with `test_a_root_that_is_not_written_lists_no_program`.
- L2: taken in decision 12 and in the page.
- L3: taken in decision 11, in the page and in one test.
- L4: taken in decision 8, with a test of the empty streams.
- L5: taken in Cost.
- L6: taken further than the fix text. Decision 16 does not show an absent file at or beneath `/dev`, `/etc`, `/proc` or `/sys`, so `rg` and `sqlite3` leave no warning; `test_an_absent_host_folder_is_no_warning` holds the line, and choice 3 gives both other sides.
- L7: taken in the docs of Scope.
- L8: taken in decision 5; `self._downloaded_programs` is the one record.
- L9: taken in `test_word_runs.py`; both imports were run again and are in the saved probe.

## Round 2

Read on 2026-12-22, the last round: the whole amended spec as an uncommitted draft over `d1594fb9`, each line of the Disposition against it, the two new probes and the rerun with their saved output, and parts 2, 3, 4 and 5 as they stood at 05:08 UTC. The withholding of `utils` is settled and was judged only for whether the text carries it. Box: 20 minutes, kept. Run for this round: the refusals of reads and writes beneath `/etc` and `/dev`, for a named caller and one with no name; the ladder of imports with the rungs parts 2, 3, 5 and 6 now name; the count and the bytes of the 23 manuals.

1. H1: closed. Decisions 5 and 9 go through `shared_wasiverse()`, and so do the tests.
2. H2: closed, on the ruling's side. `WITHHELD_WORDS` takes `utils` out in `served_words`; the counts 23, 30, 112, 135 and 141 agree in every place of the text and with the plan and parts 9 and 11; the 23 manuals are 44,031 bytes (EXECUTED); `add_tool` still refuses 31. The saved probe shows `utils rev` at 127 and both names of `jq` and `rg` closed one by one (READ).
3. M1: closed in decision 17, the tests and both pages. A note for the plan: its asks of wasiverse do not yet hold this one. Its text there: "**Let `rg` see that its standard input is connected**, so that `cat log | rg x` searches the input, as ripgrep does on a host. Today it searches the working directory and exits 0 (EXECUTED, `what_closes_a_program_and_what_a_run_meets`)."
4. M2: closed. With the rungs the four parts name, `ladder_faults` admits each of the nine imports they need (EXECUTED).
5. M3: closed. `router`, `windows` and `env` agree with part 3 decision 2 and part 4 decisions 8 and 25 (READ).
6. L1 to L5: closed (READ).
7. L6: closed as to its price, and its new rule is M4 below.
8. L7 to L9: closed (READ).

What the amendments added, checked:

- **The worker forked after the start** holds. The words are in a catalogue only where `_programs_ready` read the store, which starts wasiverse's engine, so another process's id at that point is one in which no program can run (READ, `what_a_forked_worker_can_run`). A child forked before the first call reads the store itself and keeps its own id. The answer is `_tool_not_here`'s (READ, `src/vfs/base.py:6902`), and it agrees with part 2 decision 10. A real fork is listed as not checked.
- **`Ended.error` and `RunRefused`** agree with part 5 decisions 23 and 25 (READ).
- **The gate's own refusals** in decision 10 agree with the probe and with `src/vfs/params.py` (READ).

One new finding.

**M4. The rule that hides an absent host file also hides a refused write, which the same decision says is shown** (decision 16; `test_an_absent_host_folder_is_no_warning`). The rule reads a fact's kind and path alone. A `write` to `/etc/x` where `/etc` is missing or closed to the caller answers `vfs.not_found` at `/etc`, the same kind and path as a `read` of it, and a caller with no name gets `vfs.unauthenticated` for both (EXECUTED). A `ResultError` does not say which verb it answers, and `RefusalLog` keeps one fact for two of one kind, path and message. So `run_program` cannot tell the two apart, and an `awk` whose save under `/etc` is refused at its close with either kind exits 0 with no sign, which is the case the decision gives as its reason. The provider does know the verb. Evidence that closes it: this text.

- Decision 16, first bullet, its first two sentences become: "**Each fact `CallerFiles.evidence` holds is a warning of the `Run`.** `CallerFiles` does not keep one kind of fact: a refused `read` or `ls`, of kind `vfs.not_found` or `vfs.unauthenticated`, at or beneath `/dev`, `/etc`, `/proc` or `/sys`, held in the constant `HOST_FOLDERS` of `caller_files.py`. It is left out where the fact would be kept, since a fact does not name its verb and a refused write can have the same kind and path (EXECUTED in the review, M4)." The rest of the bullet stands.
- The test becomes: "`test_an_absent_host_folder_is_no_warning`: a refused `read` of `/dev/urandom`, `/etc/gitconfig` and `/sys/fs/cgroup/cpu.max`, `vfs.not_found` and `vfs.unauthenticated`, is not shown; the same at `/etcetera`, a denied read of `/etc/secret`, and a commit at `/etc/x` refused with each of the two kinds, after a read of `/etc/x` refused with the same, are."
- Scope, In: add "`src/vfs/programs/caller_files.py` (`HOST_FOLDERS` and the refusals not kept)". Part 3 decision 21 and part 4 decision 23 need no change, since this part amends what is kept as it lands.

## Verdict

Not yet: M4 stands, on the draft of 2026-12-22 read in round 2. Every finding of round 1 is closed, and the text given under M4 closes it.
