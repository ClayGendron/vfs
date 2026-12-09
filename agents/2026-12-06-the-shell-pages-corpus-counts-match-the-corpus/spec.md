# The shell page's corpus counts match the corpus, and the program-tier cases run on the vfs host

A draft, written on 2026-12-06 while the executable-bit spec was built on the branch `a-file-carries-its-executable-bit`. Built on 2026-12-09: the page's counts are held to the corpus by a test, and one command rewrites them. The program-tier cases on the vfs host stay sampled as they were; that half is decided, not built.

## The facts

- `documentation/reference/shell.md`, "How Closely It Follows Bash", says the corpus holds 3,339 scripts and that 3,218 pass. Before the `chmod` cases landed, `git ls-files tests/shell/cases | grep -c '\.sh$'` counted 3,369, so the page was already 30 scripts behind; the twelve `programs/chmod/` cases bring the count to 3,381. The pass count was not recounted.
- `tests/shell/test_host.py::_sampled` runs a tenth of the language-tier cases on the vfs host and no program-tier case. `tests/shell/test_programs.py` runs the program-tier cases of `grep` and `find` alone. The twelve `chmod` cases were run once on the vfs host by a scratch script, all passing, and no test holds that.

## The outcome wanted

- The page's two counts are read from the corpus, by a test that fails when they drift, or the page states no number.
- Every program-tier case runs on the vfs host in some test, sampled if the cost asks for it, so a program whose vfs host answer differs from the reference host's is caught.

## Decisions

1. Decided 2026-12-09: the count stays on the page and a test holds it. `scripts/shell_page_counts.py` reads four numbers from the tree: the case scripts under `tests/shell/cases`, those under `found/`, the names in `tests/shell/known_failures.txt`, and the cases that pass, which is the first less the third because the corpus test keeps the list exact. `tests/shell/test_page_counts.py` borrows the script and fails when the paragraph "How Closely It Follows Bash" states other numbers. `uv run python scripts/shell_page_counts.py --fix` rewrites them, and the failure message names that command. The reason: a number a reader can check is worth more than a sentence without one, and the test costs a file walk.
2. Decided 2026-12-09: the program-tier cases on the vfs host stay as they are today, `grep` and `find` in `tests/shell/test_programs.py` and a sample of the language tier in `tests/shell/test_host.py`. The reason: it is the cheaper side, and every program-tier case already runs on the reference host in the corpus test.
