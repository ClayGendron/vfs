//! The manuals of the library's programs that report on the shell and its host.

use super::Manual;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "date",
        follows: "GNU coreutils date",
        text: r"Usage: date [OPTION]... [+FORMAT]
Print the time the host gives, or the time a STRING names.

Every time is UTC. FORMAT takes %a %A %b %B %c %C %d %D %e %F %h %H %I
%j %k %l %m %M %n %N %p %P %q %r %R %s %S %t %T %u %w %x %X %y %Y %z
%:z %Z %%.
A STRING is @SECONDS, now, today, yesterday, tomorrow, midnight,
YYYY-MM-DD with HH:MM[:SS] after a space or T, or N UNIT [ago] with
UNIT seconds, minutes, hours, days or weeks.
",
        tail: r"Exit status: 0 done; 1 an invalid date, or a misuse.

Examples:
  date +%F
  date -d '2 days ago' +%s
",
    },
    Manual {
        name: "env",
        follows: "GNU coreutils env",
        text: r"Usage: env [--] [NAME=VALUE]... [COMMAND [ARG]...]
Run COMMAND with each NAME set to VALUE, or print the variables.

Each NAME is exported at VALUE to COMMAND alone. COMMAND is a builtin,
a program, or a file on PATH, never a function. With no COMMAND, env
prints exported variables and assignments, NAME=VALUE one a line.
",
        tail: r"Exit status: COMMAND's status, or 0 when none ran; 125 a misuse; 127
COMMAND not found.

Example:
  env LC_ALL=C sort words.txt
",
    },
    Manual {
        name: "hostname",
        follows: "",
        text: r"Usage: hostname [OPTION]...
Print the name of the host the shell runs on.

The name is the one the host gives, never the server's; with none it
is localhost. A NAME operand, which would set the name, is refused.
",
        tail: r"Exit status: 0 done; 1 a NAME given, or a misuse.

Example:
  hostname
",
    },
    Manual {
        name: "sleep",
        follows: "GNU coreutils sleep",
        text: r"Usage: sleep NUMBER[SUFFIX]...
Wait for the sum of the intervals, on the host's clock.

SUFFIX is s, the default, m, h or d; NUMBER may be a fraction, and inf
waits for ever. A wait that would pass the line's deadline ends there,
and the line ends with status 124. Inside timeout, a wait ends where
the timeout's DURATION does.
",
        tail: r"Exit status: 0 waited; 1 a misuse, such as an invalid interval.

Example:
  sleep 1.5
",
    },
    Manual {
        name: "timeout",
        follows: "GNU coreutils timeout",
        text: r"Usage: timeout [OPTION]... DURATION COMMAND [ARG]...
Run COMMAND, and stop it where it would wait past DURATION.

DURATION is an interval as sleep reads it; 0 runs COMMAND unbounded.
It bounds each sleep and each exec call COMMAND starts; other verb
calls stay bounded by the line's deadline. COMMAND is a builtin, a
program, or a file on PATH, never a function.
",
        tail: r"Exit status: COMMAND's status; 124 DURATION passed; 125 a misuse; 127
COMMAND not found.

Example:
  timeout 5 sleep 10; echo $?   # 124
",
    },
    Manual {
        name: "uname",
        follows: "GNU coreutils uname",
        text: r"Usage: uname [OPTION]...
Print facts about the system the shell runs in.

The system and host names are the ones the host gives, never the
server's; a name it does not give prints unknown. The release is the
shell's version and the machine is wasm32. With no option, uname
prints the system name. Fields print in the order of this list.
",
        tail: r"Exit status: 0 done; 1 a misuse, such as an operand.

Example:
  uname -sr
",
    },
    Manual {
        name: "which",
        follows: "",
        text: r"Usage: which [NAME]...
Print the runnable file each NAME resolves to on PATH.

A NAME with a slash is checked at that path. A builtin prints the file
of its name on PATH, such as /bin/cd, where there is one, though the
shell runs the builtin. Keywords and functions print nothing. type NAME
says what a NAME is.
",
        tail: r"Exit status: 0 every NAME resolved to a runnable file; 1 any did not
or no NAME was given; 2 a misuse.

Example:
  which deploy
",
    },
    Manual {
        name: "whoami",
        follows: "GNU coreutils whoami",
        text: r"Usage: whoami [OPTION]...
Print the name of the user the line runs as.

The name is the principal the host gives, never a user of the server.
",
        tail: r"Exit status: 0 done; 1 the host gives no name, or a misuse.

Example:
  whoami
",
    },
];
