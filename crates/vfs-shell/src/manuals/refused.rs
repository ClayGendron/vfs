//! The manuals of the words this shell refuses, each saying why and what to type instead.

use super::Manual;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: ".",
        follows: "",
        text: r#"Usage: . [-p path] filename [arguments]
Refused by this shell: dynamic evaluation: a line is parsed whole before it
runs.

A line holding '.' is refused before any of it runs.
Run the lines in the line itself, or define the functions there.

Exit status: 2, and no part of the line runs.
"#,
        tail: "",
    },
    Manual {
        name: "alias",
        follows: "",
        text: r#"Usage: alias [-p] [name[=value] ... ]
Refused by this shell: aliases are not expanded in a non-interactive shell.

A line holding 'alias' is refused before any of it runs.
Define a function instead, which takes its arguments as "$@".

Exit status: 2, and no part of the line runs.

Example:
  ll() { ls -l "$@"; }; ll /w
"#,
        tail: "",
    },
    Manual {
        name: "bg",
        follows: "",
        text: r#"Usage: bg [job_spec ...]
Refused by this shell: job control past the call is not supported.

A line holding 'bg' is refused before any of it runs.
Start a command in the background with '&' and collect it with 'wait'
in the same line; '$!' is the process ID of the last one started.

Exit status: 2, and no part of the line runs.

Example:
  sort a.txt > s.txt & sort b.txt > t.txt & wait
"#,
        tail: "",
    },
    Manual {
        name: "bind",
        follows: "",
        text: r#"Usage: bind [OPTION]... [KEYSEQ:COMMAND]
Refused by this shell: not supported in this shell.

A line is not read through readline, so there is no key binding to
list or set.

Options:
      --help  print this manual and exit 2

  Any option not listed here is refused.

Exit status: 1, and the rest of the line runs.
"#,
        tail: "",
    },
    Manual {
        name: "compgen",
        follows: "",
        text: r#"Usage: compgen [OPTION]... [WORD]
Refused by this shell: not supported in this shell.

A line is not typed at a prompt, so there is no completion to
define, change or ask for. To list names, use 'declare -F' for
functions and '${!PREFIX@}' for variables.

Options:
      --help  print this manual and exit 2

  Any option not listed here is refused.

Exit status: 1, and the rest of the line runs.

Example:
  declare -F   # the functions of the line
"#,
        tail: "",
    },
    Manual {
        name: "complete",
        follows: "",
        text: r#"Usage: complete [OPTION]... [NAME ...]
Refused by this shell: not supported in this shell.

A line is not typed at a prompt, so there is no completion to
define, change or ask for.

Options:
      --help  print this manual and exit 2

  Any option not listed here is refused.

Exit status: 1, and the rest of the line runs.
"#,
        tail: "",
    },
    Manual {
        name: "compopt",
        follows: "",
        text: r#"Usage: compopt [-o|+o option] [-DEI] [name ...]
Refused by this shell: not supported in this shell.

A line is not typed at a prompt, so there is no completion to
define, change or ask for.

Options:
      --help  print this manual and exit 2

  Any option not listed here is refused.

Exit status: 1, and the rest of the line runs.
"#,
        tail: "",
    },
    Manual {
        name: "coproc",
        follows: "",
        text: r#"Usage: coproc [NAME] command [redirections]
Refused by this shell: coprocesses are job control past the call.

A line holding 'coproc' is refused before any of it runs.
Pipe into a command, or read its output with '< <(command)'.

Exit status: 2, and no part of the line runs.

Example:
  while read -r l; do echo "[$l]"; done < <(sort a.txt)
"#,
        tail: "",
    },
    Manual {
        name: "disown",
        follows: "",
        text: r#"Usage: disown [-h] [-ar] [jobspec ... | pid ...]
Refused by this shell: job control past the call is not supported.

A line holding 'disown' is refused before any of it runs.
Start a command in the background with '&' and collect it with 'wait'
in the same line; '$!' is the process ID of the last one started.

Exit status: 2, and no part of the line runs.

Example:
  sort a.txt > s.txt & sort b.txt > t.txt & wait
"#,
        tail: "",
    },
    Manual {
        name: "enable",
        follows: "",
        text: r#"Usage: enable [-a] [-dnps] [-f filename] [name ...]
Refused by this shell: not supported in this shell.

Every builtin is enabled, and none can be loaded or turned off. 'type
NAME' shows how a name runs.

Options:
      --help  print this manual and exit 2

  Any option not listed here is refused.

Exit status: 1, and the rest of the line runs.

Example:
  type -t cd   # builtin
"#,
        tail: "",
    },
    Manual {
        name: "eval",
        follows: "",
        text: r#"Usage: eval [arg ...]
Refused by this shell: dynamic evaluation: a line is parsed whole before it
runs.

A line holding 'eval' is refused before any of it runs.
Build the line whole: run a command held in an array with "${cmd[@]}",
read a variable named by another with ${!name} or declare -n, or
choose what to run with a function or case.

Exit status: 2, and no part of the line runs.

Example:
  cmd=(ls -l /w); "${cmd[@]}"
"#,
        tail: "",
    },
    Manual {
        name: "exec",
        follows: "",
        text: r#"Usage: exec [-cl] [-a name] [command [argument ...]] [redirection ...]
Refused by this shell: process replacement has no meaning inside one call.

A line holding 'exec' is refused before any of it runs.
Run the command itself. To redirect several commands, redirect a
'{ ...; }' group.

Exit status: 2, and no part of the line runs.

Example:
  { echo header; cat body.txt; } > out.txt
"#,
        tail: "",
    },
    Manual {
        name: "fc",
        follows: "",
        text: r#"Usage: fc [-e ename] [-lnr] [first] [last]
  or:  fc -s [pat=rep] [command]
Refused by this shell: not supported in this shell.

Each line runs alone, so there is no history to list, edit or run
again. Keep a result in a file to read it in a later line.

Options:
      --help  print this manual and exit 2

  Any option not listed here is refused.

Exit status: 1, and the rest of the line runs.
"#,
        tail: "",
    },
    Manual {
        name: "fg",
        follows: "",
        text: r#"Usage: fg [job_spec]
Refused by this shell: job control past the call is not supported.

A line holding 'fg' is refused before any of it runs.
Start a command in the background with '&' and collect it with 'wait'
in the same line; '$!' is the process ID of the last one started.

Exit status: 2, and no part of the line runs.

Example:
  sort a.txt > s.txt & sort b.txt > t.txt & wait
"#,
        tail: "",
    },
    Manual {
        name: "history",
        follows: "",
        text: r#"Usage: history [-c] [-d offset] [n]
  or:  history -anrw [filename]
  or:  history -ps arg [arg...]
Refused by this shell: not supported in this shell.

Each line runs alone, so there is no history to list, edit or run
again. Keep a result in a file to read it in a later line.

Options:
      --help  print this manual and exit 2

  Any option not listed here is refused.

Exit status: 1, and the rest of the line runs.
"#,
        tail: "",
    },
    Manual {
        name: "jobs",
        follows: "",
        text: r#"Usage: jobs [-lnprs] [jobspec ...]
  or:  jobs -x command [args]
Refused by this shell: job control past the call is not supported.

A line holding 'jobs' is refused before any of it runs.
Start a command in the background with '&' and collect it with 'wait'
in the same line; '$!' is the process ID of the last one started.

Exit status: 2, and no part of the line runs.

Example:
  sort a.txt > s.txt & sort b.txt > t.txt & wait
"#,
        tail: "",
    },
    Manual {
        name: "logout",
        follows: "",
        text: r#"Usage: logout [n]
Refused by this shell: not supported in this shell.

There is no login shell to leave. 'exit N' ends the line with status
N.

Options:
      --help  print this manual and exit 2

  Any option not listed here is refused.

Exit status: 1, and the rest of the line runs.

Example:
  exit 3
"#,
        tail: "",
    },
    Manual {
        name: "source",
        follows: "",
        text: r#"Usage: source [-p path] filename [arguments]
Refused by this shell: dynamic evaluation: a line is parsed whole before it
runs.

A line holding 'source' is refused before any of it runs.
Run the lines in the line itself, or define the functions there.

Exit status: 2, and no part of the line runs.
"#,
        tail: "",
    },
    Manual {
        name: "suspend",
        follows: "",
        text: r#"Usage: suspend [-f]
Refused by this shell: job control past the call is not supported.

A line holding 'suspend' is refused before any of it runs.
The line runs to its end in one call and cannot be stopped and resumed.

Exit status: 2, and no part of the line runs.
"#,
        tail: "",
    },
    Manual {
        name: "trap",
        follows: "",
        text: r#"Usage: trap [-Plp] [[action] signal_spec ...]
Refused by this shell: signals have no meaning inside one call.

A line holding 'trap' is refused before any of it runs.
To act on a failure, test the status, as in 'cmd || echo failed'. To
clean up, run the commands at the end of the line.

Exit status: 2, and no part of the line runs.

Example:
  sort a.txt > s.txt || echo "sort failed"
"#,
        tail: "",
    },
    Manual {
        name: "ulimit",
        follows: "",
        text: r#"Usage: ulimit [-SHabcdefiklmnpqrstuvxPRT] [limit]
Refused by this shell: not supported in this shell.

The host holds each line to its own budgets of instructions, memory
and time, which the line can neither read nor change.

Options:
      --help  print this manual and exit 2

  Any option not listed here is refused.

Exit status: 1, and the rest of the line runs.
"#,
        tail: "",
    },
    Manual {
        name: "unalias",
        follows: "",
        text: r#"Usage: unalias [-a] name [name ...]
Refused by this shell: aliases are not expanded in a non-interactive shell.

A line holding 'unalias' is refused before any of it runs.
Define a function instead, which takes its arguments as "$@".

Exit status: 2, and no part of the line runs.

Example:
  ll() { ls -l "$@"; }; ll /w
"#,
        tail: "",
    },
];
