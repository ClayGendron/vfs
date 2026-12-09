# A search of a tree is answered from the index or says it is not, and never walks

A draft, written on 2026-12-09. It is not reviewed. It was checked against `730c805b` on the branch of [the shell of 0.1.0](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md). It was found while building that shell: `rg` was built as a program that reads every file beneath its root, and was removed for it. Decisions 1 to 3 are built on that branch; decisions 4 to 7 are not built and wait on the choice at the end.

## The outcome wanted

On the vfs host, a line that searches a tree costs in proportion to what it prints. `grep -rn -C3 token /docs` is one call of the `grep` verb whatever `/docs` holds. A form no verb can answer says so in words and names the form that can, and no program lists every directory or reads every file to print a few lines.

## Builds on

- The served `grep` and `find` of `src/vfs/shell/served.py`: built. `grep -r` is one `stat` and one call of the `grep` verb; `find` is one `glob` for each directory it starts from.
- The `grep` verb of `src/vfs/base.py`, which takes `word_regexp`, `invert_match`, `before_context`, `after_context` and `max_count`: built.
- The line's budgets: 10,000 verb calls, 30 seconds, 64 MB, 16 MB of output (`crates/vfs-shell/src/machine/mod.rs:65-76`, `src/vfs/shell/host.py:125`): built.
- The reference deployment of [AGENTS.md](../../AGENTS.md): 10,000,000 files, about 150,000 verb calls a day, about 20 a second at peak; "a read must cost in proportion to what it returns, never to the corpus".

## What the code does today

| Fact | How it is known |
|---|---|
| A served `grep` reads `-E -F -G -i -y -n -l -L -c -r -R -h -H -s -q`, `-e`, `--include` and `--exclude`. Any other letter hands the line to the library. | READ, `src/vfs/shell/served.py:46-63`, `:321-323`. |
| So `grep -r` with `-w`, `-v`, `-o`, `-x`, `-m`, `-A`, `-B` or `-C` is answered by the library. | READ, the same lines. |
| The library's recursive `grep` lists every directory beneath its roots and reads every file whole. | READ, `crates/vfs-shell/src/programs/grep.rs:368-392`, `:268`. |
| A served `grep` whose verb answer failed or carried an error, a cut-short answer among them, is handed to the same walk. | READ, `src/vfs/shell/served.py:167-168`, `:174-175`. |
| A served `find` reads `-name -iname -path -wholename -ipath`, `-type f` and `-type d`, `-maxdepth`, `-mindepth`, `-a`, `-true` and a last `-print`. Any other test, `!`, `-o` or a parenthesis hands the line to the library. | READ, `src/vfs/shell/served.py:448-488`. |
| The library's `find` lists every directory beneath its roots; `-size` and `-newer` also ask one `stat` for every entry visited. | READ, `crates/vfs-shell/src/programs/files.rs`; counted by the code review of the program fix pass: 3 stats plain, 6 with `-size`, 7 with `-newer` on a tree of 4 directories and 2 files. |
| `rg` listed every directory and read every file, and read no index. | READ at `730c805b`, `crates/vfs-shell/src/programs/rg.rs`; removed after it. |
| `tree`, `ls -R` and a `**` pattern under `globstar` ask one listing for each directory, and print every entry they list. `**` stops at 1,048,576 entries visited. | READ, `crates/vfs-shell/src/programs/inspect.rs:447`, `programs/files.rs:266`, `machine/expand.rs:24`, `:1947-1975`. |
| `head`, `tail` and `sed` read a file's whole body to print one line of it; the host reads a body whole on the first read of an open. | READ, `crates/vfs-shell/src/programs/mod.rs:323`, `src/vfs/shell/host.py:710-740`. |

## The problem

A walk does not answer slowly on a large tree: it spends the line's 10,000 verb calls and ends on its budget. Any subtree of more than about 10,000 files and directories cannot be searched by a walking form at all. One such line is about 7% of the reference deployment's daily calls, issued at several hundred a second where the design's peak is 20.

The walking forms are not rare ones. `grep -rn -C3` and `grep -rw` are among the forms typed most, and each walks today while `grep -rn` beside it is one call. Nothing a caller sees tells the two apart, so a caller learns the slow form as readily as the fast one.

## Decisions

1. **`rg` is not a program of the shell.** It answers 127 with a hint that names `grep -r`. Reason: it was a walk under a name that promises speed, and serving it from the index is the served `grep` written twice.
2. **`grep -r` with `-w`, `-v`, `-m`, `-A`, `-B` and `-C` is served from the `grep` verb**, each where the verb's answer is the library's byte for byte. Reason: the verb already takes each; only the served layer did not read them.
3. **`find -size` and `-newer` are refused in words on the same footing as `-exec`.** The pull request added them as forms that stat every entry beneath the roots. Reason: a pull request that removes a walk does not add one.
4. **A recursive `grep` the verb cannot answer is refused in words on the vfs host**, with what to type: the nearest served form, or `search`. `-o` is the form left; a cut-short answer prints what it holds and says it was cut short, as a list of paths already does. Reason: a refusal costs nothing and teaches the served form; a walk costs the budget and teaches nothing.
5. **A `find` the `glob` verb cannot answer is refused in words on the vfs host**, naming the test that is not served. `-size`, `-newer`, `-empty` and the time tests are served when `glob` can filter on an entry's size and modified time in the one call; `!`, `-o` and parentheses when the expression can be judged over the rows one `glob` returns. Reason: the same.
6. **`tree`, `ls -R` and `**` stay.** Each prints what it lists, so its cost follows its answer. Each is served by one `glob` call in place of a listing for each directory. Reason: proportional already; the calls are what is left to save.
7. **The reference host keeps every walk.** It is the oracle of the shell's bash behaviour over a tree held in memory, and it serves no caller. Reason: the corpus needs the library's answers to compare against.

## Cost

Decision 2 turns up to 10,000 verb calls into two for the forms it serves. Decisions 4 and 5 turn a line that fails after 10,000 calls into one that fails after one `stat`. Nothing here adds a statement to a write, an index visit or a lock.

`-v` is a scan inside the `grep` verb: no index names the lines that do not match. It is one verb call, and its cost in the engine follows the bodies beneath its roots. It is bounded by the verb's own limits and is named here so that it is not taken for an indexed form.

## Tests

- For each form of decision 2: the line is answered by one call of the `grep` verb, counted, and prints what the library prints over the same tree.
- For decisions 4 and 5: a refused form makes no listing and no read, counted, exits 2 and names the served form.
- `rg`, `type rg` and `man rg` answer as for a name that is no program, and `rg` prints its hint through the vfs host.
- No test asserts on elapsed time.

## Scope

In: `src/vfs/shell/served.py`, `src/vfs/shell/unavailable.py`, the `find` and `rg` of `crates/vfs-shell/src/programs/`, the shell page. Out: the verbs themselves; `head` and `tail` reading a range of a body, which [a program that takes a long input reads it as it goes](../2026-12-09-a-program-that-takes-a-long-input-reads-it-as-it-goes-and-a-files-time-is-shown/spec.md) holds; `xargs` and loops, whose cost follows what the line names.

## Choices to confirm

1. **Decisions 4 and 5 change what `dev` does today.** A form that walks today would be refused. Side taken: refuse, since at the reference deployment the walk fails anyway and spends the budget first. The other side keeps the walk for small trees, where it answers, and leaves the rule as written intent.
2. **Whether a small tree may walk.** A third side: the served layer counts the entries beneath the roots with one `glob` and walks only under a declared number. Side taken: no; two behaviours for one line is harder to explain than a refusal.

## One line

A line that searches a tree asks the index once or is told what to type; nothing walks to find a few lines.
