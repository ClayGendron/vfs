# A relative path in an entry follows the tool's working directory

A draft, written on 2026-12-17 against the work branch `a-tool-is-a-file-a-grant-names-and-exec-runs` at `423ac0c5`. It is not reviewed, and nothing is built. It records one ruling of 2026-12-17 on the finding the review of parts 2 to 12 named B1, and what the ruling leaves to design.

## The outcome wanted

Inside a tool, a relative path means the same place however it is spelt: beneath the tool's working directory. A tool that writes `x` by a string and a tool that writes `x` by an `Entry` write the same file.

## Builds on

- **The tool context**, built by part 7: a tool's function is handed the verbs as its caller, and a path given as a string (`path=`, `paths=`, `src=`, `dest=`) is joined to `ctx.cwd`.
- **The path type**: `Path("x")` is `/x` from the moment it is built, so a value that holds a path holds no relative spelling.

## What the code does today

- **Two spellings of one write land in two places.** In a tool whose working directory is `/work`, `ctx.write(path="x", ...)` writes `/work/x` and `ctx.write(entries=[Entry(path="x")])` writes `/x`. The documentation of the tool context says so.
- **Outside a tool there is no working directory.** `fs.write(path="x")` writes `/x`, which is what a working directory of `/` gives.

## The problem

On Linux a relative name always means a place beneath the working directory, and nothing turns `x` into `/x` unless the working directory is `/`. An `Entry` gives `/x` inside a tool because the path type resolves a name when the value is built, as though the working directory were `/`. A tool's author who moves a write from a string to an `Entry` is not told that the file moved.

## Decisions

1. **A relative path in an `Entry` given to a tool's verbs lands beneath the tool's working directory.** Ruled on 2026-12-17. The sides not taken were to keep the path absolute and documented, as built, and to refuse a relative path in an `Entry` inside a tool. Reason: it is what the file system a tool's author knows does, and it makes the two spellings agree.
2. **Outside a tool nothing changes.** The working directory there is `/`, so `fs.write(path="x")` and an `Entry(path="x")` both name `/x`, as today.

## Choices to confirm

1. **How a value keeps a relative spelling until a verb reads it.** The path type drops it when the value is built. The sides are a path type that keeps the spelling it was given and resolves at the verb, and a working directory the constructor reads from the running tool.
2. **Whether an `Edge` follows the same rule at both ends.**
3. **What a tool is answered for a relative path that climbs above the root by `..`.**

## Tests

Not drafted. The first is the write above by both spellings in a tool at `/work`, each landing at `/work/x`, seen failing first.

## Scope

Not drafted. The ruling reaches the path type, `Entry` and `Edge`, the tool context, and the page that documents the tool context.

## Not checked

- No probe was run for this draft; the two spellings were run during the review of parts 2 to 12.
- How many call sites build an `Entry` from a relative string outside a tool, where decision 2 leaves them unchanged.

## One line

Ruled on 2026-12-17: inside a tool a relative path in an `Entry` lands beneath the tool's working directory, as a string's does and as Linux's would; how a value keeps its relative spelling is left to design.
