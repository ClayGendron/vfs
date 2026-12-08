"""The description of the `cli` tool as spec 1 writes it, and its length at the widest deadline a host can set.

Run from the repository root: uv run --no-sync python <this file>
"""

DESCRIPTION = (
    "Run one line of bash inside a virtual file system and get back what it printed. "
    "The file system is all the line can reach: there is no network and no interpreter of another language, "
    "so curl, git, python and node do not exist.\n\n"
    "The shell is bash 5.3: pipes, redirections, loops, functions, arrays and command substitution. "
    "The commands are bash's builtins and basename, cat, chmod, cp, cut, dirname, env, find, grep, head, ls, mkdir, "
    "mv, nl, printenv, rm, sed, seq, sort, tail, tee, touch, tr, uniq, wc and which, and the file system's own glob, "
    "search, traverse, edit, grants, grant, revoke, mkedge and rmedge. Each prints its options with --help. "
    "eval, source, exec, trap, alias and job control are refused.\n\n"
    "Each call is a new shell. A variable, a function or a cd is gone in the next call, and only files last. "
    "Pass cwd to start in a directory other than /.\n\n"
    "One pipeline does the work of many calls: grep -rn TODO /src | head -20 is one call. "
    "Send a large output to a file and read the part that is needed.\n\n"
    "The reply is the line's standard output, then its standard error. A line that prints nothing replies (no output). "
    "A line that does not exit 0 ends its reply with [exit code: N]. A reply is at most 32,768 characters: a longer one "
    "is cut, and a marker line says how much was removed. The line is stopped at its deadline, {seconds} seconds unless "
    "timeout_ms asks for less."
)
INSTRUCTIONS_CLI = (
    "This server serves one virtual file system through one tool, cli, which runs a line of bash inside it. "
    "Every call runs as the caller the server named for it, and that caller's access decides what the call may see "
    "and change. A path the caller may not see reads as not found."
)
INSTRUCTIONS_VERBS = (
    "This server serves one virtual file system, one tool for each verb. "
    "Every call runs as the caller the server named for it, and that caller's access decides what the call may see "
    "and change. A path the caller may not see reads as not found."
)

for milliseconds in (30_000, 1, 2**64):
    text = DESCRIPTION.format(seconds=f"{milliseconds / 1000:g}")
    print(f"deadline_ms={milliseconds}: {len(text)} characters, ends {text[-60:]!r}")
print("instructions:", len(INSTRUCTIONS_CLI), len(INSTRUCTIONS_VERBS))
