# The shell page's corpus counts match the corpus, and the program-tier cases run on the vfs host

A draft, written on 2026-12-06 while the executable-bit spec was built on the branch `a-file-carries-its-executable-bit`. Nothing is built.

## The facts

- `documentation/reference/shell.md`, "How Closely It Follows Bash", says the corpus holds 3,339 scripts and that 3,218 pass. Before the `chmod` cases landed, `git ls-files tests/shell/cases | grep -c '\.sh$'` counted 3,369, so the page was already 30 scripts behind; the twelve `programs/chmod/` cases bring the count to 3,381. The pass count was not recounted.
- `tests/shell/test_host.py::_sampled` runs a tenth of the language-tier cases on the vfs host and no program-tier case. `tests/shell/test_programs.py` runs the program-tier cases of `grep` and `find` alone. The twelve `chmod` cases were run once on the vfs host by a scratch script, all passing, and no test holds that.

## The outcome wanted

- The page's two counts are read from the corpus, by a test that fails when they drift, or the page states no number.
- Every program-tier case runs on the vfs host in some test, sampled if the cost asks for it, so a program whose vfs host answer differs from the reference host's is caught.

## The choices left

- A count on the page held by a test, or the sentence rewritten without numbers.
- Every program-tier case on the vfs host, or a sample, and whether it is marked `slow`.
