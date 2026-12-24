# Upstream reports, drafted and not filed

Six drafts made on 2026-12-24 from [study 01](../studies/01-what-bounds-a-parse-and-what-contains-an-abort.md) and [the spec](../spec.md). Nothing was filed, posted or sent. In each file, everything above the line is for this repository, and everything below it is the text of the report.

## Three things to settle before filing

- **The text cannot be pasted as it stands.** The tree-sitter project's [contributing page](https://raw.githubusercontent.com/tree-sitter/tree-sitter/HEAD/docs/src/6-contributing.md) says "No direct coding agent interaction with the repository", "No copy-pasted LLM output in issues, PR descriptions or comments" and "All AI use must be disclosed", with a short description of how the tool was used. An issue that breaks these is closed without discussion. These drafts are machine-written. They are notes to check and rewrite, and the filed text needs the disclosure, which the drafts do not carry. The issue form of `tree-sitter/tree-sitter` has a box to tick for it. No such page was found in the three grammar repositories, and whether the project's applies there is not stated.
- **The trackers were not read.** `github.com` answered 403 for the four repositories, so each tracker is to be searched first. The issue numbers below come from an earlier search of GitHub and from a web search; no issue's text was read.
- **No project has a security policy that was found.** `SECURITY.md`, `.github/SECURITY.md` and `docs/SECURITY.md` are absent from the four repositories and from both organizations' `.github` repositories. Public or private is therefore open, and the Security tab of each repository shows whether private reports are accepted. The column below says which faults are a write past a buffer.

## The order to file in

| | Report | Repository | Existing issue | Write past a buffer |
|---|---|---|---|---|
| 1 | [Scanner state is checked after the write](01-tree-sitter-scanner-state-is-checked-after-the-write.md) | `tree-sitter/tree-sitter` | none known; pull request 3318 is on the same check, and the assertion looks deliberate | yes |
| 2 | [YAML `serialize`](02-tree-sitter-yaml-serialize-writes-past-the-buffer.md) | `tree-sitter-grammars/tree-sitter-yaml` | probably a duplicate: issue 48 and pull request 47, open | yes, 2 bytes |
| 3 | [Python `serialize`](03-tree-sitter-python-serialize-writes-past-the-buffer.md) | `tree-sitter/tree-sitter-python` | probably a duplicate: issue 350, open | yes, 1 byte |
| 4 | [Ruby, a release of the fix](04-tree-sitter-ruby-release-the-heredoc-fix.md) | `tree-sitter/tree-sitter-ruby` | none known; fixed on the default branch by `ad907a6` | yes, 1 byte, for one of its two inputs |
| 5 | [Memory at the end of input](05-tree-sitter-end-of-input-copies-the-stack-for-every-fork.md) | `tree-sitter/tree-sitter` | none known | no |
| 6 | [Null chunk in the lexer](06-tree-sitter-lexer-reads-a-null-chunk-after-a-split-character.md) | `tree-sitter/tree-sitter` | none known | no, a read through a null pointer |

Report 1 contains a YAML input that reaches the fault of report 2, so a choice to report one of them privately covers both.

## What was run

Each report's program and commands were taken from the file and run in an empty directory, one process at a time, under a limit of 6 GB. Each ran with tree-sitter 0.27.3, the newest release, and with 0.26.13, the version pinned here, with assertions and with `-DNDEBUG`. All gave the outcome stated. They use the crates published on crates.io and no part of vfs.

The grammar versions are those `Cargo.lock` pins. crates.io's index shows YAML 0.7.2, Python 0.25.0, Ruby 0.23.1, Java 0.23.5 and Groovy 0.1.2 as the newest. C# is pinned at 0.23.5 and the newest is 0.25.1; both have the fault of report 5.

## Corrections to the evidence

- YAML needs 254 levels, a 508-byte body, and not the 2,200 bytes first found.
- Ruby needs one heredoc, 2 KB for the first abort and 614 bytes for the second, and not 4 KB.
- With `NDEBUG`, Ruby's 300-letter word parses without a crash, on a state read back wrongly.
- The lexer fault is in the published core and not in the patch, but only a `read` that ends the document inside a character reaches it.

## Not reported

- The slow parses of the study's census. They are many grammars' costs and not one defect.
- The copy in the wrong direction in reStructuredText's scanner (study 01, "Not checked"). Its effect was not studied.
