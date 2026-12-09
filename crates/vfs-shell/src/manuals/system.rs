//! The manuals of the library's programs that report on the shell and its host.

use super::Manual;

pub(super) const STUBS: usize = 0;
pub(super) const FORMS_RUN: usize = 0;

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

Options:
  -d, --date=STRING          print the time STRING names, not now
  -r, --reference=FILE       print the time FILE was last modified
  -I[FMT], --iso-8601[=FMT]  print in ISO 8601; FMT is date, the default,
                             hours, minutes, seconds or ns
  -R, --rfc-email, --rfc-2822, --rfc-822
                             print as Tue, 14 Nov 2023 22:13:20 +0000
  -u, --utc, --universal, --uct
                             accepted and has no effect
      --help                 print this manual and exit
      --version              print the shell's version and exit

  Any option not listed here is refused.

Not served: -f, -s, --debug, --file, --resolution, --rfc-3339, --set.

Exit status: 0 done; 1 an invalid date, or a misuse.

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

Each NAME is exported at VALUE to COMMAND alone. COMMAND is a builtin
or a program, never a function. With no COMMAND, env prints the
exported variables and the assignments, NAME=VALUE one a line, by name.

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Not served: -0, -C, -i, -S, -u, -v, --chdir, --debug, --ignore-environment,
  --null, --split-string, --unset.

Exit status: COMMAND's status, or 0 when none ran; 125 a misuse; 127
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

Options:
  -f, --fqdn, --long  accepted and has no effect
  -s, --short         accepted and has no effect
      --help          print this manual and exit
      --version       print the shell's version and exit

  Any option not listed here is refused.

Not served: -a, -A, -b, -d, -F, -h, -i, -I, -V, -y, --alias, --all-fqdns,
  --all-ip-addresses, --boot, --domain, --file, --ip-address, --nis.

Exit status: 0 done; 1 a NAME given, or a misuse.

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

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 waited; 1 a misuse, such as an invalid interval.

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
It bounds what COMMAND waits on the host's clock, each sleep in it.
COMMAND's verb calls are bounded by the line's deadline, not by
DURATION. COMMAND is a builtin or a program, never a function.

Options:
      --preserve-status      exit 128 and SIGNAL's number when DURATION passes
  -k, --kill-after=DURATION  accepted and has no effect
  -s, --signal=SIGNAL        the signal -v names; KILL exits 137, not 124
      --foreground           accepted and has no effect
  -v, --verbose              say when DURATION passes
      --help                 print this manual and exit
      --version              print the shell's version and exit

  Any option not listed here is refused.

Exit status: COMMAND's status; 124 DURATION passed; 125 a misuse; 127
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

Options:
  -a, --all                print every field, but -p and -i
  -s, --kernel-name        print the system name
  -n, --nodename           print the host name
  -r, --kernel-release     print the shell's version
  -v, --kernel-version     print shell
  -m, --machine            print wasm32
  -p, --processor          print unknown
  -i, --hardware-platform  print unknown
  -o, --operating-system   print the system name
      --help               print this manual and exit
      --version            print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 a misuse, such as an operand.

Example:
  uname -sr
",
    },
    Manual {
        name: "which",
        follows: "",
        text: r"Usage: which [NAME]...
Print the file each NAME runs; here no NAME has one.

Every command word of this shell is a builtin, at no path, so which
prints nothing. type NAME says what a NAME is.

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Not served: -a, -s.

Exit status: 1 always, as no NAME has a file; 2 a misuse.

Example:
  type grep   # grep is a shell builtin
",
    },
    Manual {
        name: "whoami",
        follows: "GNU coreutils whoami",
        text: r"Usage: whoami [OPTION]...
Print the name of the user the line runs as.

The name is the principal the host gives, never a user of the server.

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 the host gives no name, or a misuse.

Example:
  whoami
",
    },
];
