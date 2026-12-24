# Every wasiverse word is listed in `/bin` with its manual, and `ls`, `cat`, `--help`, `which` and `search` all find it

Withdrawn on 2026-12-22 and kept as a record. Spec 5 as built makes each word of `/bin` an entry of the root storage, which gives a wasiverse word its listing, its manual, `--help` and its place in `search` with no code of this part. What is left, the manual's text, is part 6's. [The plan](plan.md) says what was run to show it.

A draft, written on 2026-12-17, reviewed twice that day ([the review](reviews/part-7-spec-review.md)), amended to the first reading and found fit to build at the second, whose four fix texts are written in; nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `14ecb2de`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. Its claims about wasiverse were read again on 2026-12-18 against wasiverse on `wasiverse-build` at `75c8eeb`, 266 commits later, by reading alone; no probe was run again, and the text has not been reviewed since. It is part 7 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), written from [spec 5's part 19](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md) (decisions 6, 7, 18 to 20 and 22) and wasiverse's specification 224. It builds on [part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md), which runs a word and answers `stat` of its path; this part answers every other face. A line marked READ was read in the named file. EXECUTED names a probe under [probes/part-7/](probes/part-7/), each beside its output: [what each face of `/bin` answers today](probes/part-7/part_7_what_each_face_of_bin_answers_today.py) (the faces probe), run in the vfs environment with a host's tool standing in for a word, and [what the built wasiverse offers a manual from](probes/part-7/part_7_what_the_built_wasiverse_offers_for_a_manual_and_for_help.py) (the wasiverse probe), run against the built wheel; the review's two probes, named `review_*`, are cited where used.

## The outcome wanted

A wasiverse word is in `/bin` beside `grep` and the host's tools, with the manual wasiverse ships: what the word does in wasiverse's sandbox. What it does inside vfs, as its caller, is `documentation/reference/programs.md`'s.

```
$ ls /bin | grep -c .
79                                    # part 19's 49 shell entries and 30 served words, every program installed
$ cat /bin/jq | head -1
NAME
$ jq --help | head -1                 # the same text; nothing runs
NAME
$ which jq; type jq; type -t jq
/bin/jq
jq is /bin/jq
file
```

- **`ls`, `tree`, a scoped `glob` and `grep` show a word as a host's tool**, and no column tells the two apart.
- **`read` of `/bin/<word>` answers its manual**, and `<word> --help` prints it and runs nothing.
- **`which`, `type -a` and `type -P` name `/bin/<word>`**, and `search` ranks the manual once spec 5's part 15 is built.
- **Every caller sees every served word**, with no rights question; a policy keeps one caller from running one.

## Builds on

- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, reviewed, fit to build, not built: a served word and `served_words` (decision 1); `Catalogue.programs`, `Catalogue.words` and `NO_PROGRAMS` (decision 2); the `stat` row, whose `size_bytes` is `None` until this part, and `vfs.not_found` for a word not installed (decision 3); `answer_bin_exec` selects the arm for a name in `catalogue.words` before any rung, a deeper path answers `vfs.wrong_kind` (decision 6); `answer_bin_takes_stdin` answers true for a served word, "Part 7 decides whether `--help` as the first word prints the manual, and amends this answer for that word if it does" (decision 8); `argv` reaches the program unchanged, `--help` included, "`--help` is the program's until part 7 decides" (decision 13); a policy denying `exec` at `/bin/<word>` binds a typed word and a direct call alike (decisions 9 and 21). Parts 6 and 7 reach `dev` together (the plan's seam "Part 6 and part 7").
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, reviewed, not built: what is installed is read once a file system (decisions 11, 12); no verb call fetches anything (decision 7); the listing does not change when files go (decision 18); the test store (decisions 22 to 27).
- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**, reviewed, not built: a program's open of a path is one `read` (decision 9), and `/bin` answers a program as it answers its caller (decision 25).
- **Spec 5 on this branch, built**: the catalogue's read faces (`src/vfs/catalogue.py:367-591`), a tool's row (`:1394-1459`) and `--help` (`:719`, `:738-753`), the lookup on `PATH` and what `which` and `type` print for what it finds (spec 5 part 9 decisions 6 and 23), and the policies asked before a view is answered (`src/vfs/base.py:4285-4300`).
- **Spec 5's part 19**, drafted, not reviewed, not built, waited on, as part 6 waits on it. Relied on: decision 6, "No column tells a shipped entry from a host's tool … a page and its next key are made after the two are merged"; decision 8, "Every caller holds `contribute` at a shipped entry … no rights question is asked"; decision 11, "Rungs are asked for the names of a host's tools alone"; decision 19, a word whose files are absent "is not listed and is not found"; decision 20, "`read` of a wasiverse word's path answers that text, and part 15 ranks it"; decision 22, "`search` ranks a shipped entry's manual, for every caller". If part 19 keeps its shell words in another shape, this part's words join whatever run of shipped names it keeps (decision 6).
- **Spec 5's part 15**, drafted, not reviewed, not built, waited on by this part's `search` alone (decision 13). Relied on: decision 1, a `search` that reaches `/bin` is answered by the catalogue; decision 7, "A manual's terms are counted once, when its snapshot is built"; decision 12, a manual's vector is made off every call and "held … under the SHA-256 of the region text it was made from".
- **wasiverse's specification 224, "The catalogue and a manual for every name"**, reviewed twice in wasiverse, and built on `wasiverse-build` by commit `a6ea535` (#151); its status line still says it is not merged, while `catalog` and `manual` are exported on the branch (`tests_wasiverse/public_api.txt:78`, `:81`). It is not released. Relied on, quoted: decision 4, "`manual(name)` returns one name's manual as a `str` … An unknown name raises `ValueError`"; decision 5, "Every name has a manual; there are 27 texts for 31 names"; decision 6, "A manual is written here, not taken from `--help`"; decision 7, "Manuals live inside the manifest crate and ship in every binary … A manual is readable whether or not its program is installed"; decision 8, "Each manual is pinned in the manifest, and the release keeps the pin"; decision 9, seven sections, "at most 8,192 bytes"; decision 10, examples run with a fixture "granted read-only at `/examples`"; decision 12, "A manual names no host and no embedder". What this part does if the build changes the shape is decision 16. Each was read again at `75c8eeb` in the specification's text, unchanged since `b79f2eb`, its Landing notes and the code (READ). Decision 4 differs in one spelling: an unknown name raises `UnknownProgram`, a subclass of `ValueError`, whose message lists every name (`python/wasiverse/_types.py:38-39`; `_artifacts.py:168-183`), so an `except ValueError` still catches it. Decisions 5 to 10 and 12 hold as quoted: the catalogue maps each of the 31 names to one of 27 files (`crates/wasiverse-manifest/artifacts.toml:18`, `:68`, `:108`, `:155`, `:190`, `:221`, `:252`, `:283`, `:318`), each pinned by `manual_sha256` beside it; the files are `crates/wasiverse-manifest/manuals/*.txt`, compiled into the manifest crate by `include_str!` (`crates/wasiverse-manifest/src/lib.rs:297-301`); `manual()` reads one through the native module and opens no file (`_artifacts.py:168-183`; `tests_wasiverse/test_catalog_and_manuals.py:274-289`); its docstring says it answers "whether or not it is installed"; a check holds each file to the seven sections and 8,192 bytes (`tests_wasiverse/manual_examples.py:44`); the fixture is `crates/wasiverse-manifest/manuals/examples/`. Decision 1's `Program` fields changed after the build (commit `6c83806`): `name`, `aliases`, `version`, `licence`, `description`, `installed`, `sessions`, `snapshots`, `tools`, `packages` (`tests_wasiverse/public_api.txt:38`); this part reads none of them.
- **The order**: after part 6, in the same pull request's landing on `dev` (part 6's Scope); after spec 5's part 19, which part 6 also waits on; before part 8, which moves `sed`. Its `search` half is pinned by whichever of this part and spec 5's part 15 lands second.

## What this part asks of wasiverse

Nothing beyond item 1 of part 2's list: specification 224 built and released, with `manual(name)`. The wheel built at `b79f2eb` had neither `catalog()` nor `manual()`, and no manual was written (EXECUTED at `b79f2eb`, the wasiverse probe, part A: no public name `catalog`, `manual` or `Program`; no folder `crates/wasiverse-manifest/manuals`). At `75c8eeb` both are built and exported and the 27 manuals are written (READ, above); none is released: no `wasiverse` is on the package index and the repository has no `wasiverse-v0.1.0` tag. wasiverse's repository is changed by its own work; this part edits nothing there.

## Terms

The plan's terms hold, and those of parts 2 and 6. This part adds two.

- **A face**: one way a caller meets a name in `/bin`: its row in `stat`, `ls`, `tree`, a scoped `glob` or `grep`; `read` of its path; `--help` as the first word; `which` and `type`; `search`.
- **A word's manual**: the text `wasiverse.manual(word)` returns for a served word.

## What the code does today

### vfs

EXECUTED, the faces probe, on an open file system in memory with `alice` and `bob` each granted `read_write` at `/`:

- **No face answers a wasiverse word**: `ls /bin` answers no row, `stat` and `read` of `/bin/jq` `vfs.not_found`.
- **A host's tool shows the shape a word takes.** `stat` of `/bin/hello` populates `path`, `kind`, `source`, `mime_type`, `size_bytes` and `executable`; `read` answers the manual, `range=(0, 5)` its first five characters, `version=1` `vfs.not_found`; `ls /bin` asked one rights question of the head and the tool.
- **The lookup's faces** print, for the tool, every answer of decision 12's table with `hello` for `jq` (part C); for a name nothing serves and with `PATH=/usr/bin`, the answers decision 12 gives (part F).
- **`--help` and the policies.** A policy denying `bob` the `exec` step at `/bin/hello` refuses `hello --help` typed and called, 126 `vfs.permission_denied.policy`, and leaves `cat /bin/hello`. A policy denying `alice` the `read` step at `/bin/hello` refuses `read` and leaves `hello --help` and `grep name /bin`, which matches `/bin/hello`.
- **A named caller's lookup is one batched `stat`.** A policy that denied `carol` the `stat` step whose `path` is `/bin/hello` refused the `stat` verb and left `hello x`, `which hello` and `cat /bin/hello` answering (part G).
- **`--help` and input.** A line gathers nothing for `--help` and hands a piped command `stdin=b""` (`src/vfs/shell/host_components.py:442-451`); a tool's `--help` refuses any `stdin` but `None` (`catalogue.py:739-742`), so `echo x | hello --help` answers "standard input was not read", `vfs.invalid`, 2.
- **A scoped `search` over `/bin` answers no hit** (`catalogue.py:572-591`, "return empty Ranking until ranked tool search lands").

### wasiverse

EXECUTED at `b79f2eb`, the wasiverse probe; not run again at `75c8eeb`:

- **No manual existed to serve**: a program's entry held a `description` of one sentence, 129 bytes at most. At `75c8eeb` every name has a manual (READ): the 27 texts total 54,056 bytes, the largest `perl.txt` at 4,716 bytes and the smallest `rev.txt` at 1,183; each begins with the line `NAME`. Counted per name, the 31 names' manuals total 66,323 bytes, and the 30 served words' (all but `sed`) 64,549. In 26 of the 27, the `DIFFERENCES` section names wasiverse and points to "the programs page of the wasiverse documentation (docs/wasiverse/programs.md)", a path of wasiverse's repository and no path of a vfs file system (commit `5adf857`; for example `crates/wasiverse-manifest/manuals/awk.txt:30-31`).
- **`--help` handed to a program prints the native tool's help, or an error**: `perl --help` printed upstream Perl's usage, status 0; `python3 --help` "unknown option --help", status 2. Both programs were rebuilt by 222 since, and Perl gained sessions (`f225b09`); neither answer was run again.

## The problem

After part 6 a line can type `jq`, but `ls /bin` does not list it, `cat /bin/jq` answers `vfs.not_found`, `jq --help` hands `--help` to the program, and `search` cannot find it. An agent that does not know `jq` cannot learn it, and one that does cannot read what it does. A listing that omits what `exec` runs lies to every caller. At the reference deployment every face of `/bin` rides the verb call, about 150,000 a day, so none may ask a storage question or load a program to answer a name every caller is shown alike.

## Decisions

### What is listed, and its manual

1. **The words every face answers are part 6's served words, `catalogue.words`, and no other.** A word whose program is not installed is answered by no face: it is in no listing, and `read`, a scoped `glob` or `grep` naming its path answer `vfs.not_found`, as `stat` does (part 6 decision 3). `sed` is the shell's until part 8. Reason: spec 5 part 19 decisions 18 and 19; one set decides every face.
2. **A word's manual is `wasiverse.manual(word)`, read once a process for each word.** `src/vfs/programs/manuals.py`, new, holds the one call of `wasiverse.manual` in vfs, in `manual_of(word: str) -> str`, wrapped in `functools.cache`, so a process calls it at most once for each of the 31 words. `word_entry(word: str) -> WordEntry`, beside it and also wrapped in `functools.cache`, makes each word's entry, its UTF-8 bytes included, once a process; `word_manuals` reads entries from it and copies none. The module imports `wasiverse` at its top and calls through the module, so a test can stand a double in its place. Reason: the manuals are compiled into wasiverse's binary (224 decision 7), so reading one costs no file, storage question or load, and a pinned text does not change in a process (224 decision 8). Built so at `75c8eeb`: `manual` reads the text from the native module by its file name and opens no file (READ, `python/wasiverse/_artifacts.py:168-183`; `crates/wasiverse-manifest/src/lib.rs:297-301`).
3. **The catalogue holds each served word's manual, once.** `manuals.py` defines `WordEntry`, frozen and slotted, holding `name: str`, `face: Path` (`/bin/<name>`), `manual: str` and `manual_bytes: bytes` (its UTF-8), and `WordManuals`, frozen and slotted, holding `entries: Mapping[str, WordEntry]` (a `MappingProxyType`), `names: tuple[str, ...]` in sorted order and `paths: tuple[Path, ...]` in the same order. `word_manuals(words: Mapping[str, str]) -> WordManuals` builds it. `Catalogue` gains one field, `manuals: WordManuals`, set from `word_manuals(words)` where part 6 sets `words`, and kept by `with_added` and `with_removed`; `NO_MANUALS`, holding none, goes with `NO_PROGRAMS`. Every face asks `name in catalogue.words`; `catalogue.manuals.entries[name]` is read only to fetch a word's entry, and `word_manuals` is the one maker of `manuals`, from `words`, so the two key sets are equal by construction. Reason: one snapshot answers every name of `/bin` (part 6 decision 2); sorted paths let a page seek by `bisect`, as for tools (`catalogue.py:1033`).
4. **A word's row is a tool's row at `contribute`.** `_tool_row`, `_manual_fields` and `_grep_hit` take any value with `face`, `manual` and `manual_bytes`, typed by a private `Protocol`, `_ManualEntry`, in `catalogue.py`, which `CompiledTool` and `WordEntry` both meet; a word's row is `_tool_row(entry, TOOL_CALL_RUNG, …)`. So the row is `kind` `file`, `source` `text`, `mime_type` `text/plain`, `size_bytes` the manual's byte count, `executable` true, and, where the columns ask for them, `can_read` true and `can_write` false; no `version`, `owner_id`, `content_hash` or time. Part 6 decision 3's `size_bytes`, `None` on its commit, is this count. Reason: spec 5 part 19 decision 6, held by construction rather than by a second builder; a tool's row is built from these three fields alone (READ, `catalogue.py:1404-1424`).

### No rights question

5. **Every face answers a served word with no rights question, for every caller.** Each function of `catalogue.py` that asks `_ask_rungs` for a path beneath `/bin` (`answer_bin_read`, `answer_bin_batch`, `_answer_glob`, `_answer_grep`, `answer_bin_fanout`'s search, `_answer_traverse`) first tells a path whose first name is in `catalogue.words` from a tool's, and never puts a word's seam in a question. A word is answered as a tool held at `contribute`, by a named caller, a caller with no name and the system actor alike. A deeper path, `/bin/jq/x`, answers `vfs.wrong_kind` with the detail `file`, as a tool's does (`catalogue.py:1389-1390`). What the head `/bin` answers to a caller with no name is part 19's, and a word is shown wherever part 19 shows a shell word. Reason: spec 5 part 19 decisions 8 and 11; part 6 decision 6 selects its arm before any rung for the same reason.

### The faces

6. **`ls /bin` and `tree /bin` list the served words beside the shell's words and the visible tools, in one run of names, and page after the merge.** `_list_head`, and the head's branch of `answer_bin_batch`, take the words after the cursor's key from `manuals.paths` by `bisect_right`, merge them with part 19's run of shell words and with the tools the caller may list, and cut the page, its next key and the row ceiling (`current_row_ceiling`) from the merged run. No name is in two runs (part 6 decisions 1 and 4). The rights questions asked for a host's tools are those asked today, slice by slice, whatever words the page holds. Reason: part 19 decision 6 merges before it pages; words that change no question keep part 19's leak test true.
7. **`read` of `/bin/<word>` answers the manual, and a version answers `vfs.not_found`.** The row is decision 4's with `content` the manual. `range=` answers its slice by `cut_row`, as a tool's manual (`catalogue.py:1457-1458`); `version=` answers `vfs.not_found`, and so does `versions` of the path (`:1361-1367`). A batched `read` charges the manual's bytes to the read budget, as a tool's (`:499-503`). Reason: spec 5 part 19 decisions 7 and 20; one text a word wherever it is asked for.
8. **A `glob` scoped to `/bin` matches a served word by its name, and one scoped to `/bin/<word>` answers its row.** In `_answer_glob` the words join the children of the head after the cursor, matched by the same gates as a tool's row; a point root that names a word answers decision 4's row. A `glob` scoped to `/` or to nothing matches nothing in `/bin` (spec 5 part 2 decision 11). Reason: the faces part 19 decision 6 names.
9. **A `grep` scoped to `/bin` reads every served word's manual, for every caller.** In `_answer_grep` each word is a candidate beside the tools the caller may read, and a point root that names a word makes it one. The pass leaves the loop where the candidates number `MEASURE_OFFLOAD_ITEMS`, 256, or more (`src/vfs/offload.py:122`; `catalogue.py:1318-1321`), counting words and tools together. A `grep` scoped to `/` or to nothing reads no manual (spec 5 part 2 decision 11). Reason: a caller who names `/bin` asks for its manuals; a word's manual is every caller's (decision 5).
10. **`<word> --help` prints the word's manual and runs nothing.** This amends part 6 decision 13 for that one word. In `answer_bin_exec`, for a name in `catalogue.words`, after part 6's check of a deeper path and before `runtime.run_word`: where `words` is not empty, `words[0] == "--help"` and `arguments` is `None`, the call is answered by the manual. The policies are asked first, exactly as a tool's `--help` asks them: where `runtime.has_exec_policy()` answers true, `runtime.admit_exec` is given the call with `path` the word's face, `args` `("--help",)`, `arguments` `None` and `stdin` `None`, and a refusal is the answer (`catalogue.py:743-752`). Then the answer is `Run(ops=("exec",), stdout=entry.manual, stderr="", exit_code=0)`, by `_streams_of`. No place, depth, load or file call is spent; part 6 decision 9's refusals guard a run and are not asked, so the system actor reads a manual this way as by `read`. Any later word is ignored, as a tool's `--help` ignores it (`catalogue.py:719`). `-h`, and `--help` anywhere but first, are the program's. Reason: the plan's choice 7; 224 decision 6; handed to the program, `python3 --help` answers "unknown option --help", status 2, and `perl --help` upstream Perl's usage (EXECUTED at `b79f2eb`, the wasiverse probe; not run again at `75c8eeb`). Precedent: a tool's `--help`, `catalogue.py:738-753`.
11. **`--help` reads no standard input and refuses none.** `answer_bin_takes_stdin` answers false for a served word whose first word is `--help` (with `arguments` `None`), amending part 6 decision 8 for that word, so a line gathers nothing; whatever `stdin` the call carries, `None`, `b""` or more, is not read and not refused, and part 5's `stdin_refusal` is not asked. Reason: refusing the `b""` a line hands would fail `echo x | jq --help`, as a tool's `--help` fails today (EXECUTED, the faces probe). This departs from a tool's `--help`; choice 1 gives the other side.
12. **`which`, `type -a` and `type -P` name `/bin/<word>`, by part 6's `stat` and part 9's lookup, with no code of this part.** For a served word on a `PATH` holding `/bin`:

    | The command | It prints | Status |
    |---|---|---|
    | `which jq` | `/bin/jq` | 0 |
    | `type jq` | `jq is /bin/jq` | 0 |
    | `type -t jq` | `file` | 0 |
    | `type -a jq` | `jq is /bin/jq` | 0 |
    | `type -P jq` | `/bin/jq` | 0 |
    | `command -v jq` | `/bin/jq` | 0 |

    A word whose program is not installed answers as any name nothing serves: `which` and `type -P` print nothing, status 1, and `type` prints "bash: line 1: type: python3: not found" on standard error, status 1. Where `PATH` leaves `/bin` out, `which jq` prints nothing. `sed` keeps the shell's answer, `builtin`, until part 8. Reason: these are spec 5 part 9 decision 23's answers for a command its lookup finds, which reads only the row part 6 decision 3 gives (EXECUTED, the faces probe, parts C and F, with a host's tool); part 19 decision 16's amendment is for a shell word alone, since a wasiverse word is no builtin. This part pins them by test.
13. **`search` ranks a served word's manual as part 15 ranks a tool's, and this half is built by whichever of this part and spec 5's part 15 lands second.** A word's manual is a manual of the catalogue to part 15, held at `contribute` by every caller (decision 5). Whatever part 15's counts are, those of a word's manual are made once a process for each distinct text and are not made again by `with_added` or `with_removed`; where they are held is part 15's; its vector is part 15's, held under the SHA-256 of its region text, so `jq` and `jaq`, which share a text (224 decision 5; `crates/wasiverse-manifest/artifacts.toml:155` at `75c8eeb`), hold one. Until part 15 is built, a `search` scoped to `/bin` answers no hit for a word, as for a tool today (`catalogue.py:572-591`). Reason: the plan's "On spec 5"; 30 manuals counted again at every `add_tool` would be paid for nothing.

### Rights and policies

14. **A policy is shown each face's own step, and what it denies is that face alone.**

    | Face | The step a policy is shown | A policy that denies the step |
    |---|---|---|
    | `ls /bin`, `tree /bin` | `LsStep` or `TreeStep` at `/bin` | refuses the whole listing; no policy removes one word's row |
    | `stat /bin/jq` | `StatStep` with `path` `/bin/jq` | refuses the `stat` verb |
    | a line's lookup, and so `which`, `type` and the word typed | for a named caller one batched `StatStep` whose `paths` hold every candidate (`host_components.py:357-362`); for a caller with no name one `StatStep` a candidate (`:334-339`) | a denial is fatal to the lookup: the line answers 126 and keeps the policy's refusal (`:374-378`); a policy that reads `path` alone is not shown a named caller's lookup (EXECUTED) |
    | `read /bin/jq`, `cat /bin/jq` | `ReadStep` at `/bin/jq` | refuses the read with the policy's answer; a scoped `grep` of `/bin` still reads the manual |
    | `glob`, `grep` scoped to `/bin` | `GlobStep` or `GrepStep` with `paths` `/bin` | refuses the whole call |
    | `jq --help`, typed or called | `ExecStep` at `/bin/jq`, `args` `("--help",)` | refuses it, 126 `vfs.permission_denied.policy`, as it refuses a run (part 6 decision 9) |
    | `search` | `SearchStep` | part 15's |

    A policy that denies a caller the `exec` step at `/bin/jq` therefore refuses `jq ...` and `jq --help`, typed or called, and leaves `ls`, `cat`, `which` and `grep` answering; part 6 decisions 9 and 21 hold unchanged. Reason: the policies are asked before a view is answered, on the step the call names (`base.py:4285-4300`); a host's tool answers so today (EXECUTED, the faces probe, parts C, D and G); a manual pinned in a public release keeps no secret, so running a word is the one thing worth keeping from a caller. Choice 2 gives the other side for `grep`.
15. **A program's file calls meet the same faces.** A program that opens `/bin/jq` makes one `read` of it as the caller (part 3 decision 9) and reads the manual; one that lists `/bin` gets decision 6's rows (part 3 decision 25). A write, `mkdir`, removal or rename at `/bin/<word>` is refused `vfs.invalid` as any at `/bin` is (spec 5 part 2 decision 8), and the program sees `EINVAL` by part 3's table, installed or not (EXECUTED, `review_what_a_change_beneath_bin_answers_today`). Reason: the provider adds no rule of its own (part 3 decision 25).

### If wasiverse's build changes

16. **`manual_of` is the one place a change of 224's shape reaches.** A renamed function changes that function alone. A manual returned as `bytes` fails `test_every_word_has_its_manual_on_the_pinned_release`, which asks for a `str`; no decode is written until a release does so, and then it is written in `manual_of` alone. A served word for which the release raises `ValueError` (at `75c8eeb`, `UnknownProgram`, a `ValueError`) is a release that breaks 224 decision 5, and `test_every_word_has_its_manual_on_the_pinned_release` fails on it, so no vfs release pins it; `manual_of` catches nothing. A release that ships no `manual` at all leaves this part unbuilt, and then part 6 does not reach `dev` either, since the two land together (spec 5 part 19 decision 20). A manual over 8,192 bytes changes no answer, only decision 13's and the Cost's arithmetic, and the same test fails on it. Reason: part 2 decision 14's rule, one reader of each name of wasiverse.

## Cost

The multiplier is the verb call, about 150,000 a day, 20 a second at peak. No face of a word adds a statement, a row, a lock or a file read; nothing is added to a write, an index pass or a rebuild.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| Reading the manuals | per process | at most 31 calls of `wasiverse.manual`, each a copy out of the binary | 31 × 8,192 = 253,952 bytes as text, the same again as bytes, 507,904 at most; the manuals at `75c8eeb` measure 66,323 bytes for the 31 names, 132,646 as text and bytes |
| Building `WordManuals` | per file system made | 30 cached `word_entry` lookups and one `WordManuals`; no entry, text or bytes made again; no storage question | the suite makes 1,499 file systems (part 2's Cost); about 45,000 lookups in all |
| `stat`, `read`, a point `glob` of a word | per verb call | one dict lookup, no statement | in proportion |
| `ls /bin`, `tree /bin` | per verb call | one `bisect` and a merge of at most one page of each run; the tools' questions unchanged | 79 entries and the host's tools; the page, not the catalogue, sets the work |
| A `grep` scoped to `/bin` | per such call | one match over every readable manual | 30 × 8,192 = 245,760 bytes of words' manuals at most, 64,549 at `75c8eeb`, beside part 19's 42,078; off the loop past 256 candidates |
| Term counts for `search` | per process | 27 distinct texts tokenized once | 221,184 bytes at most (224 decisions 5 and 9); 54,056 at `75c8eeb` |

- **A read never waits on a run, a writer or a load.** No face of a word reaches the program store, a program's files or the `vfs-programs` pool. No designed cap: every installed word is listed, and the listing pages.

## Left as it is

- **`man jq` and `help jq`**, which print "No manual entry for jq" and "no help topics match", as for a host's tool (EXECUTED). The shell's `man` reads its own table in the crate (`crates/vfs-shell/src/programs/man.rs:24-31`), and reaching the catalogue from it is a host call no part of spec 5 or this work owns; a manual is reached by `cat /bin/jq` and `jq --help`. Choice 4 gives the other side.
- **An edge naming a word**: spec 5 part 16, which part 19 decision 22 points to.
- **A manual for a stored module**: none (the plan; 224's scope).

## Tests

Each is written and seen failing before its code, counts or states, and reads no clock. In `tests/programs/test_word_faces.py`, with no program's files: part 6's double of `wasiverse.catalog` installs the programs named, a double of `wasiverse.manual` answers a text of the test's own for each word, and `manual_of.cache_clear()` and `word_entry.cache_clear()` run before each test; wrappers of `vfs.catalogue.ask_rungs` and `run_word` count rights questions and runs.

- `test_the_manuals_are_read_once_a_process`: two file systems made with `utils` and `jq` installed; the double of `manual` is called once for each of the 19 served words and not again across `ls`, `read`, `grep` and `--help` on both.
- `test_a_word_not_installed_has_no_face`: with `jq` installed and `python` not, `ls /bin` holds `/bin/jq` and `/bin/jaq` and no `/bin/python3`; `read`, a scoped `glob` and `grep` naming `/bin/python3` answer `vfs.not_found`; the double of `manual` is never asked for `python3`.
- `test_a_words_row_is_a_tools_row`: with a host's tool whose manual equals the double's text for `jq`, `stat` and `ls` of `/bin/jq` and of the tool, under the default projection and with `can_read` and `can_write` asked, differ in `path` alone; `size_bytes` is the manual's UTF-8 length.
- `test_every_caller_sees_every_word_with_no_rights_question`: under a posture of `none` at `/`, a named caller with no grant, a caller with no name and the system actor each `stat`, `read`, list, `glob` and `grep` the words, and no seam of a word is in any question, counted.
- `test_no_face_of_a_word_touches_storage_or_a_program`: on a file system with no host's tool, as a named caller, a caller with no name and the system actor, `stat`, `read`, `read` with `range=`, `versions`, `ls`, `tree` and `traverse` of `/bin` and `/bin/jq`, a `glob` and a `grep` scoped to each, `jq --help` typed and called, and `which jq`, the typed lines as the named caller and the caller with no name alone, since a line never runs as the system actor, issue zero storage statements, counted by `recorded`, beyond those a line's own lookup issues today for a host's tool; the doubles of `wasiverse.catalog`, `run_word` and part 2's store reads are each called zero times after the file system is made; and the double of `wasiverse.manual` is called zero times after `word_manuals`.
- `test_a_deeper_path_of_a_word_is_wrong_kind`: `stat`, `read`, `glob` and `grep` of `/bin/jq/x` answer `vfs.wrong_kind`, detail `file`; and `traverse` of `/bin/jq` as a caller with no name answers an empty graph and names no word's seam in a question.
- `test_the_listing_merges_words_and_tools_and_pages_after_the_merge`: with tools `aaa`, `jqz` and `zzz` and the words of `jq` and `utils`, `ls /bin` at page sizes 1 to 25 walks every name once, in order; the row ceiling cuts the merged run.
- `test_a_hidden_tool_leaves_no_trace_among_the_words`, the leak test: a tool `jb`, sorting between `jaq` and `jq`, hidden from one caller; that caller's `ls`, `tree`, a scoped `glob`, a scoped `grep` and every next key, at page sizes that cut either side of it, equal in rows, errors and next key a file system's without the tool; the two ask `ask_rungs` the same number of times and issue the same number of storage statements, counted by `recorded` as `tests/base/test_tools.py:395-402` counts them; and no question on either names a word's seam.
- `test_read_of_a_word_answers_its_manual`: `read` answers the text; `range=(0, 4)` its first four bytes; `version=1` and `versions` `vfs.not_found`; a batched `read` of two words and a tool charges the three manuals' bytes to the read budget.
- `test_a_scoped_glob_and_grep_find_a_word`: `glob("j*", paths=["/bin"])` answers `/bin/jaq` and `/bin/jq`; `grep` of a phrase in the double's `jq` text over `/bin` answers both; a `glob` and a `grep` scoped to `/` answer no row in `/bin`.
- `test_help_prints_the_manual_and_runs_nothing`: `exec("/bin/jq", ["--help"])` and the line `jq --help` answer the text, status 0; `--help x` the same; `["x", "--help"]` and `["-h"]` reach the double of `run_word`, once each; for `--help`, the double of `run_word`, `PLACES.acquire` and `exec_depth` are each counted zero times; the system actor is answered the text.
- `test_help_reads_no_input_and_refuses_none`: `exec_takes_input("/bin/jq", ["--help"])` is false; `echo x | jq --help` prints the text, status 0; a direct call with `stdin=b"x"` and with `b""` prints it.
- `test_which_and_type_name_a_words_path`: each row of decision 12's table for `jq`; `which python3`, `type python3` and `type -P python3` with `python` not installed; `PATH=/usr/bin; which jq` prints nothing; `type -t sed` prints `builtin`.
- `test_a_policy_is_shown_each_faces_step`: a policy denying `alice` the `exec` step at `/bin/jq` refuses `jq --help` and `jq .` typed and called, 126 `vfs.permission_denied.policy`, and leaves `ls`, `cat`, `which` and `grep` answering; one denying her the `read` step at `/bin/jq` refuses `cat /bin/jq` and leaves `jq --help` and `grep` over `/bin`; one denying her a `stat` step whose `path` is `/bin/jq` refuses the `stat` verb and leaves `jq .` typed and `which jq`, and one denying a `stat` step whose `paths` hold `/bin/jq` makes `jq .` typed answer 126; `bob` is answered every face throughout.
- `test_a_program_reads_a_words_manual`: through part 3's provider, driven by direct calls with no program, an open of `/bin/jq` makes one `read` and returns the text; a listing of `/bin` holds the words; a write at `/bin/jq` is refused with `EINVAL`.
- `test_search_ranks_a_words_manual`, written by whichever of this part and spec 5's part 15 lands second: under a posture of `none` at `/`, a caller with no grant searching a phrase from the double's `jq` text, scoped to `/bin` and unscoped, is answered `/bin/jq`; the terms of the words are counted once across an `add_tool` and a `remove_tool`.

In `tests/programs/test_word_manuals.py`, against the pinned release, needing no program's files (224 decision 7):

- `test_every_word_has_its_manual_on_the_pinned_release`: `manual_of` answers a `str` for each of the 31 words; 27 distinct texts; each at most 8,192 bytes of UTF-8 and starting with the line `NAME`.

## Scope

In: `src/vfs/programs/manuals.py`, new (`manual_of`, `word_entry`, `WordEntry`, `WordManuals`, `word_manuals`, `NO_MANUALS`); `src/vfs/catalogue.py` (`Catalogue.manuals`, `_ManualEntry`, and each function named in decisions 5 to 11 and 13); `src/vfs/base.py`, where part 6 makes the catalogue, to set `manuals`; the two test files named. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and `scripts/docs.sh check`; its CI is the gate. It waits on spec 5's part 19, on part 6, and on the release of part 2's decision 1, and reaches `dev` with part 6.

Out:

- `stat` and `exec` of a word, the served set and the catalogue's `words`: part 6.
- `sed`, and the table of the 31 names: part 8.
- Ranking a manual, its counts' structure and its vectors: spec 5's part 15 (decision 13).
- The run of shell words and the head's answer to a caller with no name: spec 5's part 19.

## What the docs must say

- `documentation/reference/programs.md` (part 6's) gains a section "Finding a program": a served word is listed in `/bin` with its manual; `cat /bin/<word>` and `<word> --help` print it and run nothing; `which` and `type` name its path; every caller sees every word, and a policy on the `exec` step keeps one caller from running it, `--help` included; a manual's examples name files under `/examples`, wasiverse's own fixture, which no vfs file system holds.
- `documentation/reference/shell.md`: a wasiverse word's `--help` prints the manual wasiverse ships, not the program's own help; `type` names it a file at `/bin/<word>`.
- The docstrings of `read` and `exec`: what each answers at a word's path.

## Not checked

- 224 is built on `wasiverse-build` at `75c8eeb` and not released. The 27 manual files were read and measured there as files (READ); `manual()` was never called, since no wasiverse wheel exists on this machine, so that it answers each file's text is read in its code and its checks, not run. The bound in the Cost is 224's; the measured figures beside it are the files at `75c8eeb`, which a release may change.
- The pass of 2026-12-18 against `75c8eeb` ran no probe: the wasiverse probe was not run again, and its EXECUTED lines hold at `b79f2eb` only.
- Spec 5's parts 19 and 15 are not built or reviewed: the run of shell words and the ranking were read in their text.
- Every face was probed with a host's tool standing in for a word; no word's row exists in the tree.
- Whether part 3's provider handles a row with no `version` at `/bin` was read in part 3, not run; a policy denying a batched `stat` of a lookup was read in `host_components.py`, not run.
- `utils` and `jq` were not at their pinned digests in the build of `b79f2eb`, and their `--help` was not run; the JavaScript program has never been built here.

## Choices to confirm

1. **Whether `--help` refuses standard input.** The side taken: it reads none and refuses none (decision 11), so `echo x | jq --help` prints the manual. The other side refuses any `stdin` but `None`, as a tool's `--help` does, which fails a piped `jq --help` in a line.
2. **Whether a policy that denies the `read` of a word's manual also hides it from a scoped `grep`.** The side taken: no; a policy sees the `grep` step at `/bin` and denies it whole, as for a tool today (decision 14). The other side asks a policy one `read` step for each manual a `grep` reads, 79 steps or more a call, to keep a public text from one caller.
3. **What `-h` does.** The side taken: it is the program's (decision 10), since some programs give it another meaning. The other side prints the manual for `-h` too.
4. **Whether `man <word>` and `help <word>` print a wasiverse word's manual.** The side taken: not in this part; both keep today's answer for every name the shell does not hold, and the work is written as [a spec of its own](../2026-12-17-man-and-help-print-the-manual-of-a-word-in-bin/spec.md). The other side has both read `/bin/<name>` as the caller, which serves a host's tool and a wasiverse word alike and changes a shell word's answer nowhere.
5. **What a manual's pointer to wasiverse's documentation tells a vfs caller.** Found on 2026-12-18: the built manuals hold in their `DIFFERENCES` a pointer to `docs/wasiverse/programs.md`, a page of wasiverse's repository (READ, `crates/wasiverse-manifest/manuals/awk.txt:30-31`; the path is in 26 of the 27 files at `75c8eeb`), which `cat /bin/<word>` would print to a caller who cannot open it. 224 decision 12 forbids naming a host or an embedder and allows this. The options: serve the text as shipped, and `documentation/reference/programs.md` says where that page is, as it says that `/examples` is wasiverse's own fixture; or ask wasiverse for manuals that point to no path. The side this text still takes: decision 2 serves the text as shipped and edits none, since a manual pinned by digest is the release's (224 decision 8) and a line in vfs's docs is additive.

## One line

Every served wasiverse word is listed in `/bin` beside the shell's words and the host's tools, with the manual wasiverse ships, read once a process, and answered to `ls`, `tree`, `read`, a scoped `glob` and `grep`, `--help`, `which` and `type` for every caller with no rights question and no storage statement, and ranked by `search` once spec 5's part 15 is built.
