# The shell of 0.1.0 runs what agents type, is safe to serve, and refuses the rest in words

A scope spec, written on 2026-12-09 and not reviewed. It was checked against `dev` at `c6a16bb4`. It writes out spec 8 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "The shell is bash, finished", and serves roadmap stories F3 to F8. It decides which of the 38 work directories folded into that spec are part of 0.1.0 and in what order they land; each directory's own spec still holds the decisions of its build. The eight landings of decision 6 are built on the branch that adds this spec, and each has a code review with a disposition under [reviews/](reviews/). Two landings were added during the build: [the options of bash's builtins](../2026-12-09-a-bash-builtin-refuses-an-option-it-does-not-know-and-reads-its-flags-as-bash-does/spec.md), and a pass over the programs' options that refuses `find -exec` and `-delete` in words and serves a file's modified time. What the build found and did not do is in the draft specs dated 2026-12-09 beside this directory. `rg` was built in landing 5 and removed before the pull request, by decision 8: it answers 127 with a hint to `grep -r`.

## The outcome wanted

An agent that types the bash it already knows gets the answer bash gives for nine lines in ten of what agents measurably type, over a served vfs, with every line bounded. A line the shell does not run is refused before or as it runs, in words that say what is missing and what to use instead. Every builtin prints its own manual.

It is seen in three published numbers, each with its denominator: the share of recorded bash cases that pass, the share of the sampled agent lines that run, and the list of programs that answer 127 with a hint.

## Builds on

- **The shell: built on `dev`.** `crates/vfs-shell` is the machine, `crates/vfs-shell-wasm` its WebAssembly build, and `src/vfs/shell/host.py` the host that answers it through the public verbs. 26 library programs are in `programs::NAMES` (`crates/vfs-shell/src/programs/mod.rs:27`).
- **The fold: on `dev`.** [folded.md](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md) lists the 38 directories, and [data/inventory.json](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/data/inventory.json) holds each one's state, size, dependencies and open choices.
- **The usage study: on `dev`.** [The program catalogue](../../context/research/studies/2026-10-15-agent-shell/02-program-catalog.md) counts 67,446 pipeline segments of 12,627 measured agent calls by program name.
- **Spec 6 of the ten, programs run inside vfs: not built.** `awk` and the programs decision 3 names wait on it. Nothing else here does.
- **Spec 4 of the ten, the session's read memory: not built.** The rest of `sed -i` waits on it, and is out of this scope for that reason.

## What the code does today

| Measure | Value | How it is known |
|---|---|---|
| Recorded bash cases that pass | 3,249 of 3,369, 96.4% | READ, `documentation/reference/shell.md`. The tree holds 3,381 case scripts, and `tests/shell/known_failures.txt` names the failing ones. |
| Sampled agent lines that run, of those in scope | 72 of 77, 93.5% | READ, `agents/2026-11-21-the-shell-speaks-bash/progress.md`. The five that fail name `date` three times, `sleep` and `uname`. |
| Sampled agent lines that run, of all | 72 of 100 | READ, the same file. 23 of the other 28 name `git`, `uv`, `docker` or another program no shell inside vfs runs. |
| Segments in scope for a shell | 88.9% of 67,446 | READ, `context/research/studies/2026-10-15-agent-shell/experiments/s2/classes.md`: classes a, b and c. Guests are 1.2% and host programs 9.1%. |
| In-scope segments whose program exists | about 98% | COMPUTED from the catalogue's counts, by program name only; flags are not counted. |

The programs that answer 127 today, with the catalogue's count of each:

| Program | Measured segments | Specified |
|---|---|---|
| `rg` | 393 | built in landing 5 and removed before the pull request; answers 127 with a hint to `grep -r`, by decision 8 |
| `awk` | 331 | no |
| `sleep`, `timeout` | 250 | yes, the program table |
| `diff`, `cmp` | 27 | placed after 0.1.0 by the ten specs |
| `date` | 22 | yes, the program table |
| `base64`, `file`, `fold`, `expand`, `column`, `paste`, `comm`, `join`, `stat` | 32 together | `file` and `stat` yes; the others no |

Together they are about 1,055 segments, 1.6% of all and 1.8% of those in scope.

## The problem

Spec 8 of the ten is sized at 7 agent-weeks for its core and 20 in full, across 38 directories, and two rulings were open on it. Read as "every line runs as bash runs it", it has no end: bash's surface is larger than any release can finish, and the last tenth of it costs more than the first nine.

The measures say breadth is not what is missing. The shell already runs more than nine in ten of what agents type. What it lacks is what makes it safe to put behind a served endpoint, the dozen programs of the standing table, a manual an agent can ask for, and a refusal that says what to do instead. An agent that is refused without a reason retries in a loop, and at the reference deployment's 150,000 verb calls a day a retry loop is paid by every other caller.

## Decisions

### 1. The scope is set by measured use, not by the whole of bash

A directory is in 0.1.0 when it makes the shell safe to serve, when the usage study counts its programs or forms, or when it turns a wrong or silent answer into a true one. A directory that only widens agreement with bash, where no measure counts the form, follows the release.

Reason: the three measures above each stand past 90% already, so the remaining work is ranked by what a caller meets, and a later release can add an answer where 0.1.0 refuses without breaking a caller.

### 2. `eval`, `source`, `trap`, `exec` with redirections and the job-control words stay refused

Decided 2026-12-09. Each is refused before the line runs, as `vfs.unsupported` with exit status 2 and a reason, as on `dev` today. [The shell acts as bash where it refused](../2026-11-22-the-shell-acts-as-bash-where-it-refused/spec.md) follows 0.1.0.

Reason: it is the one directory of size XL, it changes how every line is parsed and run, and the usage study counts about 450 segments for the whole of bash's builtin table together. A refusal that becomes an answer in a later release is additive.

### 3. `awk` is not a builtin of the shell; it comes with the programs that run inside vfs

Decided 2026-12-09. `awk` is served by spec 6 of the ten, as a WebAssembly program, and ships in 0.1.0 only if that spec does. Until then `awk` answers 127 with a hint that names `cut`, `sed` and a `while read` loop.

The fifteen other programs with no spec (`rev`, `comm`, `paste`, `column`, `readlink`, `realpath`, `ln`, `du`, `df`, `yes`, `md5sum`, `sha256sum`, `base64`, `man`, `less`) are treated the same way, but for `man`, which decision 4 serves. Each answers 127, with a hint where one exists.

Reason: the measured forms of `awk` are a few hundred lines and the full language four to ten thousand, and a forms-only builtin would be replaced when the full program arrives. The fifteen together are under 35 measured segments.

### 4. Every builtin prints its own manual

Decided 2026-12-09. `--help`, `help` and `man` answer for every library program and every bash builtin the shell has, and `--version` answers the same way everywhere. The three directories are in: [a builtin prints its own manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md), [the builtins of bash print their manuals through help](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md) and [what a builtin prints for version](../2026-12-06-what-a-builtin-prints-for-version/spec.md).

Reason: a manual is how an agent learns which flags this shell serves without a failed call, and the GNU `sed` banner the shell prints today is an attribution concern to settle before a release.

Consequence: [the one option reader](../2026-12-04-the-shell-has-one-option-reader/spec.md) is on the critical path. The manual spec is held until it lands, and the program table depends on it.

### 5. One bounded week goes to the known failures, and the rate is published as measured

Decided 2026-12-09. [The shell closes its known failures](../2026-11-21-the-shell-closes-its-known-failures/spec.md) is built for one agent-week, on the failures that share a cause: `declare` (14 cases), `mapfile` (6) and the `printf` float forms first. The cases still failing stay listed by name. The README and the shell reference page state the corpus rate and the sampled-line rate. The Oils spec-suite rate is not measured for 0.1.0, and the parse depth keeps its count and its default.

Reason: 96.4% is already published and true, and a shared cause closes several cases for the cost of one.

### 6. Twenty-six directories are in, in eight landings

Each landing is one pull request. The order is the order of work; a landing waits only on those named in its row.

| # | Landing | Directories | Size | Waits on |
|---|---|---|---|---|
| 1 | Five decided fixes | [every library program returns to its slice](../2026-12-04-every-library-program-returns-to-its-slice/spec.md), [a lastpipe stage that stops reading ends its writer](../2026-12-06-a-lastpipe-stage-that-stops-reading-ends-its-writer/spec.md), [pattern replacement honours nocasematch](../2026-12-04-pattern-replacement-honours-nocasematch/spec.md), [the corpus test passes in a debug build](../2026-12-04-the-shells-corpus-test-passes-in-a-debug-build/spec.md), [two tests of the refusal roll-up run under no wall](../2026-12-06-two-shell-tests-of-the-refusal-roll-up-run-under-no-wall/spec.md) | 5 S | nothing |
| 2 | One option reader | [the shell has one option reader](../2026-12-04-the-shell-has-one-option-reader/spec.md) | M | its spec review; a Docker daemon for the recorded cases |
| 3 | A line's deadline bounds the whole call | [shell runtime termination](../2026-11-22-shell-runtime-termination/spec.md), [shell wire and instance lifecycle](../2026-11-22-shell-wire-and-instance-lifecycle/spec.md) | L, S | nothing; spec 1 of the ten waits on it |
| 4 | Listings page and files read under the caller's rights | [a pipeline runs gated verbs through cli](../2026-11-25-a-pipeline-runs-gated-verbs-through-cli-with-the-minimal-programs/spec.md), [a piped while read consumes each listing page](../2026-11-25-a-piped-while-read-consumes-each-listing-page-through-a-bounded-byte-pipe/spec.md), [shell file reads and metadata](../2026-11-22-shell-file-reads-and-metadata/spec.md), [the shell shows read and write from the caller's rights](../2026-12-06-the-shell-shows-read-and-write-from-the-callers-rights/spec.md), [shell file operations](../2026-11-22-shell-file-operations/spec.md) | M, S, M, M, S | landing 5 for the `ls -l` columns |
| 5 | The program table | [the shell runs the rest of the program table](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md) | L | landing 2 |
| 6 | A failure says what happened | [a write that is unavailable](../2026-12-03-a-shell-line-whose-write-is-unavailable-prints-a-word-of-its-own/spec.md), [a damaged file](../2026-12-04-a-shell-line-reads-a-damaged-file-as-an-input-output-error/spec.md), [a line ended by its verb budget](../2026-12-04-a-line-ended-by-its-verb-budget-says-so-on-stderr-in-words/spec.md), [a read program prints its warnings](../2026-12-04-a-shell-read-program-prints-the-warnings-its-verb-returned/spec.md), [the syntax error says where](../2026-11-25-the-shell-parses-the-whole-bash-grammar-before-anything-runs/spec.md), [unavailable programs explain themselves](../2026-11-25-the-shell-resolves-trav-explains-unavailable-programs-and-reports-a-busy-mount/spec.md) | 6 S | nothing; the hints of decision 3 land here |
| 7 | Manuals | [a builtin prints its own manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md), [bash's builtins through help](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md), [what a builtin prints for version](../2026-12-06-what-a-builtin-prints-for-version/spec.md) | L, M, S | landings 2 and 5; the held spec amended to its third review |
| 8 | Lines run on a pool of their own, and the numbers are published | [a router bounds its running lines](../2026-12-04-a-router-bounds-its-running-lines-and-runs-them-on-a-pool-of-their-own/spec.md), [the shell closes its known failures](../2026-11-21-the-shell-closes-its-known-failures/spec.md) for its bounded week, [the shell page's corpus counts match the corpus](../2026-12-06-the-shell-pages-corpus-counts-match-the-corpus/spec.md) | M, 1 week, S | landing 3 for the pool |

Reason for the order: landing 1 has every decision taken; landing 2 unblocks 5 and 7; landing 3 is the one "must" another of the ten specs waits on.

The sum is about 12 agent-weeks done in series, at a day for S, three days for M and a week and a half for L. It stands between the 7 the ten specs give the core and the 20 they give the whole; the manuals of decision 4 are about two and a half of the twelve.

### 7. Twelve directories follow 0.1.0

| Directory | Why it waits |
|---|---|
| [the shell acts as bash where it refused](../2026-11-22-the-shell-acts-as-bash-where-it-refused/spec.md) | decision 2 |
| [the shell crosses its boundary in binary](../2026-11-21-the-shell-crosses-its-boundary-in-binary/spec.md) | it changes cost and no answer; a line already reads about 70 MB under the default fuel |
| [shell descriptors](../2026-11-22-shell-descriptors/spec.md) | the forms left are a shared descriptor read twice and the order of two error streams, which no measure counts |
| [shell filters and matching](../2026-11-22-shell-filters-and-matching/spec.md) | it waits on the `sed` byte representation below |
| [shell parsing and memory](../2026-11-22-shell-parsing-and-memory/spec.md) | the module's memory and fuel already bound a line; the directory tightens declared limits |
| [shell sed edits](../2026-11-22-shell-sed-edits/spec.md) | it waits on the session's read memory, spec 4 of the ten |
| [xargs and find -exec dispatch through the runner](../2026-11-25-xargs-and-find-exec-dispatch-through-the-runner-so-no-program-runs-another/spec.md) | `xargs` itself lands with the program table; `find -exec` and `-delete` have a `while read` loop as their spelling until then |
| [shell builtins and variables](../2026-11-22-shell-builtins-and-variables/spec.md) | three of its rows are known failures and are taken by decision 5 if they share a cause; the rest are forms no measure counts |
| [a replay corpus measures shell coverage](../2026-11-25-a-replay-corpus-measures-shell-coverage-and-a-reference-page-lists-the-surface/spec.md) | decision 5 publishes the two rates that exist |
| [sort, uniq, tr and tee run as kernels](../2026-11-25-sort-uniq-tr-and-tee-run-as-kernels-pinned-by-gnu-fixtures/spec.md) | the programs are built; what remains is one counted pin, and its `awk` hint moves to landing 6 |
| [regex empty iterations answer as bash](../2026-12-04-regex-empty-iterations-answer-as-bash/spec.md) | 35,178 small cases change, for a form no measure counts |
| [two chmod and cp forms are recorded against GNU](../2026-12-06-two-chmod-and-cp-forms-are-recorded-against-gnu/spec.md) | it records two cases and changes no answer |

### 8. `rg` is not a program of the shell; it answers 127 with a hint to `grep -r`

Decided 2026-12-09, after the program table landed. `rg` was built in landing 5, from [the rest of the program table](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md), and removed before the pull request. It answers 127, as it did before landing 5, and prints `command not found; use grep -r, which searches a tree through the index`. Its 393 measured segments are answered by that hint.

Reason: the `rg` landing 5 built was a library program that listed every directory beneath its root and read every file, so its cost followed the size of the tree, not what matched; it did not read the gram index. At the reference deployment a read costs in proportion to what it returns. `grep -r` is served from the `grep` verb and the index, so a line that searches a tree types `grep -r`. A shell that ran `rg` the slow way would teach callers the slow way. Serving `rg` from the index is not part of 0.1.0.

## Left as it is

- Each directory's own decisions. This spec moves no decision of a build; where a directory has choices open, they are ruled when its landing is written out.
- The refusals of `git`, `uv`, `docker`, `curl` and the other host programs, which are 9.1% of measured segments and never run inside vfs.
- `diff` and `cmp`, which the ten specs already place after 0.1.0.

## Tests

Each landing carries the tests its own directories name. This spec adds two, in landing 8:

- A test that holds the case count on `documentation/reference/shell.md` to the corpus, as [the page's counts match the corpus](../2026-12-06-the-shell-pages-corpus-counts-match-the-corpus/spec.md) decides it.
- A test that every name of decision 3 answers 127, and that `awk` answers with its hint, beside the existing table of unavailable programs in `tests/shell/`.

## Scope

In: the 26 directories of decision 6, `crates/vfs-shell`, `crates/vfs-shell-wasm`, `src/vfs/shell/`, `tests/shell/`, `documentation/reference/shell.md` and the README's two rates.

Out: the 12 directories of decision 7; `awk` and every program of decision 3, which are spec 6 of the ten; a stored script run as a command and `bash s.sh`, which are spec 5 of the ten.

## What the docs must say

`documentation/reference/shell.md` lists the refused words of decision 2 and the unavailable programs of decision 3 as what 0.1.0 does, and says nothing of a later release. The README states the two rates with their denominators.

## Earlier decisions this reverses

- The decision of [the rest of the program table](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md) to serve `rg` as a library program, reversed by decision 8.
- The ruling of 2026-11-22 that `eval`, `source`, `trap`, `exec` and the job-control words act as bash, recorded in roadmap story F8 item 6 and in the first paragraph of the directory decision 2 names. It is put off, not struck: the directory stays.
- Roadmap story F5 criterion 1 and F7 criterion 5, which ask for the Oils spec-suite rate beside the corpus rate.
- Roadmap story F8's line that all six follow-up specs land before the surface is frozen: the binary boundary and the words the shell refused now follow the release.

## Not checked

- The 26 directories were read through the inventory's record of each. Only the five of landing 1, the option reader and the first 40 lines of the runtime-termination spec were read in full.
- Whether the program table's `xargs` stands without the runner the `find -exec` directory designs.
- The share of in-scope segments counts program names, not flags. A program that exists can still refuse a measured flag.
- The usage study is of coding agents on a developer's machine. No measure exists for an agent working over documents, which may type `awk`, `column` or `paste` more often.
- No test suite was run in writing this spec.

## Choices to confirm

1. **The fifteen programs with no spec follow `awk`.** Side taken: none is built into the shell for 0.1.0. The ruling of 2026-12-09 names `awk`; the others are taken the same way because they are under 35 measured segments together. The other side is a builtin for any one of them, which is additive.
2. **The pool of the shell's own is in.** Side taken: in, as landing 8, because a served shell that shares a pool with the file verbs lets one caller's lines slow another's reads. Its three open choices (the default bound, the pool's size, per router or per process) are ruled when it is written out.
3. **`find -exec` and `-delete` follow 0.1.0.** Side taken: out, with `xargs` in. The other side adds a landing of size L.
4. **The bounded week names its causes.** Side taken: `declare`, `mapfile` and `printf` floats, read from the counts in `known_failures.txt` by area. A reading of the cases may find a cheaper cause first.

## One line

The shell of 0.1.0 is 26 directories in eight landings, about twelve agent-weeks: safe to serve, the program table, a manual for every builtin and a refusal in words, with `eval`, `trap`, `awk` and eleven narrower pieces left for later.
