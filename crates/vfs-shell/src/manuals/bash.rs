//! The manuals of bash's builtins that the shell runs.

use super::Manual;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: ":",
        follows: "",
        text: r#"Usage: : [ARG]...
Do nothing and succeed; each ARG is expanded, then ignored.

Exit status: 0 always.

Examples:
  while :; do read -r line || break; echo "$line"; done < list.txt
  : "${OUT:=out.txt}"   # give OUT a value when it has none
"#,
        tail: "",
    },
    Manual {
        name: "[",
        follows: "",
        text: r#"Usage: [ EXPRESSION ]
Evaluate EXPRESSION as test does; the last argument must be ']'.

'help test' lists the operators.

Exit status: 0 true; 1 false; 2 a missing ']' or a bad expression.

Example:
  [ -f a.txt ] && echo present
"#,
        tail: "",
    },
    Manual {
        name: "bash",
        follows: "",
        text: r#"Usage: bash FILE [WORD]...
Run FILE as a bash script in a new shell, at read alone.

No executable bit and no #! line are required. FILE is resolved from
the current directory and PATH is not searched. -c and -s are refused.

Options:
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: the script's exit status; 127 when FILE is missing; 126
for a directory or binary body; 137 past source_bytes; 2 on misuse.

Example:
  bash notes.sh arg1
"#,
        tail: "",
    },
    Manual {
        name: "break",
        follows: "",
        text: r#"Usage: break [N]
Leave the innermost loop, or the N innermost loops.

Options:
      --help             print this manual and exit 2

Exit status: 0; 1 when N is below 1; a word that is not a number ends the
shell with status 2.

Example:
  for f in *.txt; do grep -q needle "$f" && break; done
"#,
        tail: "",
    },
    Manual {
        name: "builtin",
        follows: "",
        text: r#"Usage: builtin [NAME [ARG]...]
Run the builtin NAME with ARGs, even where a function has its name.

Options:
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: the status of NAME; 0 with no NAME; 1 when NAME is not a
builtin; 2 an invalid option.

Example:
  cd() { builtin cd "$@" && pwd; }
"#,
        tail: "",
    },
    Manual {
        name: "caller",
        follows: "",
        text: r#"Usage: caller [N]
Print where the running function was called from.

With no N, print the line number of the call and bash, or NULL for a
call from the top level. With N, print the line number, the name of
the calling function and bash, for the call N levels up.

Options:
      --help             print this manual and exit 2

Exit status: 0; 1 outside a function, or when the call N levels up was
made from the top level or is past the outermost call.

Example:
  die() { caller 0 >&2; exit 1; }
"#,
        tail: "",
    },
    Manual {
        name: "cd",
        follows: "",
        text: r#"Usage: cd [-LPe] [DIR]
Change the working directory to DIR, or to HOME with no DIR.

'cd -' changes to OLDPWD and prints it. A relative DIR is looked up
under each directory of CDPATH first. PWD and OLDPWD are set.

Options:
  -L, -P, -e             accepted and has no effect
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0 changed; 1 no such directory; 2 more than one DIR or an
invalid option.

Example:
  cd /w/src && ls
"#,
        tail: "",
    },
    Manual {
        name: "command",
        follows: "",
        text: r#"Usage: command [-pvV] NAME [ARG]...
Run NAME with ARGs as a builtin or file, never as a function.

Options:
  -v                     print each NAME or its runnable path on PATH
  -V                     say what each NAME is: function, keyword,
                         builtin or file
  -p                     search the default PATH instead of PATH
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: the status of NAME; 127 when it is not found; with -v or -V,
0 when any NAME is found and 1 when none is; 2 an invalid option.

Example:
  command -v deploy && deploy
"#,
        tail: "",
    },
    Manual {
        name: "continue",
        follows: "",
        text: r#"Usage: continue [N]
Start the next pass of the innermost loop, or of the N-th loop out.

Options:
      --help             print this manual and exit 2

Exit status: 0; 1 when N is below 1; a word that is not a number ends the
shell with status 2.

Example:
  for f in *; do [ -d "$f" ] && continue; wc -l "$f"; done
"#,
        tail: "",
    },
    Manual {
        name: "declare",
        follows: "",
        text: r#"Usage: declare [-aAcfFgiIlnprtux] [NAME[=VALUE]]...
Set the values and attributes of variables, or print them.

In a function, each NAME is local unless -g is given. A '+' in place
of '-' takes an attribute off: 'declare +x NAME'.

Options:
  -a                     make each NAME an indexed array
  -A                     make each NAME an associative array
  -i                     make each NAME an integer; a value is evaluated
  -l                     turn the value to lower case
  -u                     turn the value to upper case
  -c                     capitalize the value
  -n                     make each NAME refer to the variable its value names
  -r                     make each NAME read-only
  -x                     export each NAME
  -t                     give each NAME the trace attribute
  -p                     print each NAME, or every variable, as a declaration
  -f                     print each function NAME, or every function
  -F                     print only the names of functions
  -g                     make each NAME global inside a function
  -I                     accepted and has no effect
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 an invalid NAME, a read-only one or one not found;
2 an invalid option.

Example:
  declare -A size=([a]=1 [b]=2)
"#,
        tail: "",
    },
    Manual {
        name: "dirs",
        follows: "",
        text: r#"Usage: dirs [-clpv] [+N | -N]
Print the directory stack: the working directory, then the stack.

+N prints the N-th entry from the left, counting from 0, and -N the
N-th from the right. A directory under HOME is printed with '~'.

Options:
  -c                     clear the stack
  -l                     print each directory in full, without '~'
  -p                     print one directory to a line
  -v                     print one directory to a line, after its index
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 an index past the stack; 2 an invalid option.

Example:
  pushd /w/src >/dev/null; dirs
"#,
        tail: "",
    },
    Manual {
        name: "echo",
        follows: "",
        text: r#"Usage: echo [-neE] [ARG]...
Write the ARGs, separated by spaces, and a newline.

Leading words made only of '-' and the letters n, e and E are read as
options; any other word, --help among them, is written.

Options:
  -n                     do not write the newline at the end
  -e                     read backslash escapes, such as \n, \t and \c
  -E                     do not read backslash escapes, the default

Exit status: 0; 1 when standard output cannot be written.

Example:
  echo -e 'name\tsize'
"#,
        tail: "",
    },
    Manual {
        name: "exit",
        follows: "",
        text: r#"Usage: exit [N]
Leave the shell with status N, or with the last command's status.

Options:
      --help             print this manual and exit 2

Exit status: N, modulo 256; 1 with more than one N, and the shell ends;
2 when N is not a number, and the shell goes on.

Example:
  [ -f a.txt ] || exit 1
"#,
        tail: "",
    },
    Manual {
        name: "export",
        follows: "",
        text: r#"Usage: export [-fnp] [NAME[=VALUE]]...
Export each NAME, so that env and printenv see it, or list them.

Options:
  -n                     take the export off each NAME
  -p                     print each NAME, or every exported one
  -f                     print each function NAME, or every function
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 an invalid NAME or a read-only one; 2 an invalid option.

Example:
  export LC_ALL=C
"#,
        tail: "",
    },
    Manual {
        name: "false",
        follows: "",
        text: r#"Usage: false [ARG]...
Do nothing and fail; each ARG is ignored.

Exit status: 1 always.

Example:
  false || echo 'false failed'
"#,
        tail: "",
    },
    Manual {
        name: "getopts",
        follows: "",
        text: r#"Usage: getopts OPTSTRING NAME [ARG]...
Read the next option from the ARGs or the positional parameters.

Each letter of OPTSTRING is an option; one followed by ':' takes a
value, which is set in OPTARG. NAME is set to the letter, or to '?'
for an unknown one. OPTIND is the index of the next word to read. A
leading ':' in OPTSTRING sets OPTARG to the letter and prints nothing.

Options:
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0 an option was read; 1 no option is left; 2 misuse or an
invalid option.

Example:
  while getopts 'vo:' opt; do case $opt in o) out=$OPTARG;; esac; done
"#,
        tail: "",
    },
    Manual {
        name: "hash",
        follows: "",
        text: r#"Usage: hash [-dlrt] [-p FILE] [NAME]...
Look up each NAME on PATH without remembering paths.

Nothing is cached, so every lookup reads PATH fresh. Alone, prints
'hash: hash table empty' on standard output. Builtins and functions
are passed over with status 0.

Options:
  -t                     print the runnable path found for each NAME
  -r                     clear remembered paths (no effect, status 0)
  -d, -l                 accepted and has no effect
  -p FILE                accepted and has no effect
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0 every NAME found; 1 a NAME not found; 2 an invalid option.

Example:
  hash -t deploy
"#,
        tail: "",
    },
    Manual {
        name: "kill",
        follows: "",
        text: r#"Usage: kill [OPTION]... PID...
Send no signal: this shell has no signals to send.

Every form, -l and -s among them, prints 'signals are not supported'.
A background job ends on its own; 'wait' waits for it.

Options:
      --help             print this manual and exit 2

Exit status: 1.

Example:
  wait   # wait for the background jobs instead
"#,
        tail: "",
    },
    Manual {
        name: "let",
        follows: "",
        text: r#"Usage: let EXPRESSION...
Evaluate each arithmetic EXPRESSION, as $(( )) does.

Options:
      --help             print this manual and exit 2

Exit status: 0 when the last EXPRESSION is not 0; 1 when it is 0 or there
is none.

Example:
  let 'n = n + 1'
"#,
        tail: "",
    },
    Manual {
        name: "local",
        follows: "",
        text: r#"Usage: local [-aAcfFgiIlnprtux] [NAME[=VALUE]]...
Make each NAME a variable of the running function.

local reads the options of declare; it fails outside a function.

Options:
  -a                     make each NAME an indexed array
  -A                     make each NAME an associative array
  -i                     make each NAME an integer; a value is evaluated
  -l                     turn the value to lower case
  -u                     turn the value to upper case
  -c                     capitalize the value
  -n                     make each NAME refer to the variable its value names
  -r                     make each NAME read-only
  -x                     export each NAME
  -t                     give each NAME the trace attribute
  -p                     print each NAME, or every variable, as a declaration
  -f                     print each function NAME, or every function
  -F                     print only the names of functions
  -g                     make each NAME global, not local
  -I                     accepted and has no effect
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 outside a function, an invalid NAME or a read-only one;
2 an invalid option.

Example:
  f() { local IFS=, n=0; }
"#,
        tail: "",
    },
    Manual {
        name: "mapfile",
        follows: "",
        text: r#"Usage: mapfile [OPTION]... [ARRAY]
Read the lines of standard input into an indexed array, MAPFILE.

An option takes its value from the rest of its word or from the next
word; the first word that is not an option is the ARRAY.

Options:
  -d DELIM               end each line at the first character of DELIM
  -n N                   read at most N lines; 0 reads every line
  -O N                   store from index N and keep the elements there
  -s N                   skip the first N lines
  -t                     drop the delimiter from each line
  -u N                   read file descriptor N, not standard input
  -C NAME                call the function NAME with the index and the line
  -c N                   call it every N lines, every 5000 by default
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 when the file descriptor is not open; 2 an invalid
option.

Example:
  mapfile -t lines < list.txt; echo "${#lines[@]}"
"#,
        tail: "",
    },
    Manual {
        name: "popd",
        follows: "",
        text: r#"Usage: popd [-n] [+N | -N]
Take the top directory off the stack and change to the next one.

+N takes off the N-th entry from the left, counting from 0, and -N the
N-th from the right. The stack is printed after the change.

Options:
  -n                     take off the second entry and stay
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 when the stack is empty, the directory is gone or the
index is past the stack; 2 an invalid option.

Example:
  pushd /w/src >/dev/null; popd
"#,
        tail: "",
    },
    Manual {
        name: "printf",
        follows: "",
        text: r#"Usage: printf [-v VAR] FORMAT [ARG]...
Write the ARGs as FORMAT says, using FORMAT again while ARGs remain.

FORMAT reads %s %b %q %c %d %i %o %u %x %X %e %f %g %%, %(FMT)T for
a time, with flags, width and precision, and backslash escapes. The
hex floats %a and %A are not served: each is an invalid format character.

Options:
  -v VAR                 assign the output to VAR, not to standard output
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 an ARG that is not a number where one is needed;
2 misuse.

Example:
  printf '%-10s %5d\n' "$name" "$size"
"#,
        tail: "",
    },
    Manual {
        name: "pushd",
        follows: "",
        text: r#"Usage: pushd [-n] [DIR | +N | -N]
Put the working directory on the stack and change to DIR.

+N turns the stack until its N-th entry from the left, counting from 0,
is first, and changes to it; -N counts from the right. With no word the
first two entries swap. The stack is printed after the change.

Options:
  -n                     put DIR on the stack and stay
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 no other directory, no such directory, more than one
word or an index past the stack; 2 an invalid option.

Example:
  pushd /w/src >/dev/null; ls; popd >/dev/null
"#,
        tail: "",
    },
    Manual {
        name: "pwd",
        follows: "",
        text: r#"Usage: pwd [-LP]
Print the working directory.

Options:
  -L, -P                 accepted and has no effect
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 2 an invalid option.

Example:
  here=$(pwd)
"#,
        tail: "",
    },
    Manual {
        name: "read",
        follows: "",
        text: r#"Usage: read [OPTION]... [NAME]...
Read one line of standard input and split it into the NAMEs.

The line is split on IFS, and the last NAME takes the rest; with no
NAME the line goes to REPLY. Unless -r is given, a backslash escapes
the next character and joins a line to the next one.

Options:
  -r                     keep each backslash as it is
  -a ARRAY               split the line into the indexed ARRAY
  -d DELIM               end the line at the first character of DELIM
  -n N                   stop after N characters, or at the delimiter
  -N N                   read exactly N characters, with no splitting
  -p PROMPT              write PROMPT to standard error first
  -u N                   read file descriptor N, not standard input
  -s, -e, -E             accepted and has no effect
  -i STRING, -t TIME     accepted and has no effect
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 at the end of input, or a bad NAME, N or descriptor;
2 an invalid option.

Example:
  while IFS=, read -r name size; do echo "$name"; done < data.csv
"#,
        tail: "",
    },
    Manual {
        name: "readarray",
        follows: "",
        text: r#"Usage: readarray [OPTION]... [ARRAY]
Read the lines of standard input into an indexed array, as mapfile.

An option takes its value from the rest of its word or from the next
word; the first word that is not an option is the ARRAY, MAPFILE by
default.

Options:
  -d DELIM               end each line at the first character of DELIM
  -n N                   read at most N lines; 0 reads every line
  -O N                   store from index N and keep the elements there
  -s N                   skip the first N lines
  -t                     drop the delimiter from each line
  -u N                   read file descriptor N, not standard input
  -C NAME                call the function NAME with the index and the line
  -c N                   call it every N lines, every 5000 by default
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 when the file descriptor is not open; 2 an invalid
option.

Example:
  readarray -t lines < list.txt
"#,
        tail: "",
    },
    Manual {
        name: "readonly",
        follows: "",
        text: r#"Usage: readonly [-aAfnp] [NAME[=VALUE]]...
Make each NAME read-only, or list the read-only variables.

Options:
  -a                     make each NAME an indexed array
  -A                     make each NAME an associative array
  -n                     set each NAME without making it read-only
  -p                     print each NAME, or every read-only one
  -f                     print each function NAME, or every function
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 an invalid NAME or one already read-only; 2 an invalid
option.

Example:
  readonly LIMIT=100
"#,
        tail: "",
    },
    Manual {
        name: "return",
        follows: "",
        text: r#"Usage: return [N]
Leave the running function with status N, or the last status.

Options:
      --help             print this manual and exit 2

Exit status: N, modulo 256; 2 outside a function or when N is not a
number.

Example:
  is_dir() { [ -d "$1" ] || return 1; }
"#,
        tail: "",
    },
    Manual {
        name: "set",
        follows: "",
        text: r#"Usage: set [-abefhkmnptuvxBCEHPT] [-o OPTNAME] [--] [ARG]...
Turn shell options on or off, or set the positional parameters.

With no ARG, print every variable that holds a string. A '+' in place
of '-' turns an option off. A word that is not an option, and every
word after '--', sets the positional parameters.

Options:
  -e                     leave the shell when a command fails
  -u                     fail on the use of an unset variable
  -x                     print each command to standard error as it runs
  -f                     turn off file name globbing
  -C                     do not let '>' overwrite a file
  -a                     export each variable that is assigned
  -v                     print each line to standard error as it is read
  -n                     read commands and do not run them
  -B                     expand braces, on by default
  -m                     turn on job control, which turns lastpipe off
  -o OPTNAME             turn OPTNAME on, such as pipefail; alone, list them
  -b, -h, -k, -p, -t     accepted and has no effect
  -E, -H, -P, -T         accepted and has no effect
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 2 an invalid option or OPTNAME.

Example:
  set -euo pipefail
"#,
        tail: "",
    },
    Manual {
        name: "sh",
        follows: "",
        text: r#"Usage: sh FILE [WORD]...
Run FILE as a script in a new shell, at read alone, as bash does.

No executable bit and no #! line are required. FILE is resolved from
the current directory and PATH is not searched. -c and -s are refused.

Options:
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: the script's exit status; 127 when FILE is missing; 126
for a directory or binary body; 137 past source_bytes; 2 on misuse.

Example:
  sh notes.sh arg1
"#,
        tail: "",
    },
    Manual {
        name: "shift",
        follows: "",
        text: r#"Usage: shift [N]
Drop the first N positional parameters, or the first one.

Options:
      --help             print this manual and exit 2

Exit status: 0; 1 when N is below 0 or above $#; 2 when N is not a
number.

Example:
  while [ $# -gt 0 ]; do echo "$1"; shift; done
"#,
        tail: "",
    },
    Manual {
        name: "shopt",
        follows: "",
        text: r#"Usage: shopt [-pqsuo] [OPTNAME]...
Turn the shell's optional behaviours on or off, or print them.

With no OPTNAME, act on every one. The first word that is not an
option starts the OPTNAMEs.

Options:
  -s                     turn each OPTNAME on; alone, list those on
  -u                     turn each OPTNAME off; alone, list those off
  -q                     print nothing; the status says if all are on
  -p                     print each as a shopt line the shell can run
  -o                     act on the OPTNAMEs of 'set -o', such as pipefail
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 when an OPTNAME is off or unknown; 2 an invalid
option.

Example:
  shopt -s nullglob globstar
"#,
        tail: "",
    },
    Manual {
        name: "test",
        follows: "",
        text: r#"Usage: test EXPRESSION
Evaluate EXPRESSION and answer with the status; print nothing.

FILE: -e -f -d -s -r -w -x FILE; F1 -nt F2, F1 -ot F2, F1 -ef F2.
STRING: -z S, -n S, S1 = S2, S1 != S2, S1 < S2, S1 > S2, or S alone.
INTEGER: N1 -eq N2, and -ne, -lt, -le, -gt and -ge alike.
Other: -v VAR, -o OPTNAME, ! EXPR, EXPR -a EXPR, EXPR -o EXPR, ( EXPR ).
-h, -L, -p, -S, -b, -c, -g, -u, -k, -N and -t are never true here.
-r, -w and -x answer from what the caller may do, not from stored bits.

Exit status: 0 true; 1 false; 2 a bad expression.

Example:
  test -d /w/src && echo directory
"#,
        tail: "",
    },
    Manual {
        name: "times",
        follows: "",
        text: r#"Usage: times [ARG]...
Print the time the shell and its commands used: always zero here.

Every word that is not an option is ignored.

Options:
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 2 an invalid option.

Example:
  times
"#,
        tail: "",
    },
    Manual {
        name: "true",
        follows: "",
        text: r#"Usage: true [ARG]...
Do nothing and succeed; each ARG is ignored.

Exit status: 0 always.

Example:
  while true; do read -r line || break; done < list.txt
"#,
        tail: "",
    },
    Manual {
        name: "type",
        follows: "",
        text: r#"Usage: type [-afptP] NAME...
Report whether each NAME is a keyword, function, builtin or file.

Searches PATH (or a slash path) for runnable files when NAME is not a
keyword, function or builtin, or when -a or -P is given. The first word
that is not an option ends the options.

Options:
  -t, -type              print one word: keyword, function, builtin or file
  -a, -all               print every way NAME is run, not only the first
  -p, -path              print the path if NAME resolves to a file
  -P                     look for NAME only as a runnable file on PATH
  -f                     pass over functions
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0 every NAME found; 1 a NAME not found; 2 an invalid option.

Example:
  type -t deploy
"#,
        tail: "",
    },
    Manual {
        name: "typeset",
        follows: "",
        text: r#"Usage: typeset [-aAcfFgiIlnprtux] [NAME[=VALUE]]...
Set the values and attributes of variables, as declare does.

In a function, each NAME is local unless -g is given. A '+' in place
of '-' takes an attribute off: 'typeset +x NAME'.

Options:
  -a                     make each NAME an indexed array
  -A                     make each NAME an associative array
  -i                     make each NAME an integer; a value is evaluated
  -l                     turn the value to lower case
  -u                     turn the value to upper case
  -c                     capitalize the value
  -n                     make each NAME refer to the variable its value names
  -r                     make each NAME read-only
  -x                     export each NAME
  -t                     give each NAME the trace attribute
  -p                     print each NAME, or every variable, as a declaration
  -f                     print each function NAME, or every function
  -F                     print only the names of functions
  -g                     make each NAME global inside a function
  -I                     accepted and has no effect
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 an invalid NAME, a read-only one or one not found;
2 an invalid option.

Example:
  typeset -i n=1+2
"#,
        tail: "",
    },
    Manual {
        name: "umask",
        follows: "",
        text: r#"Usage: umask [-pS] [MODE]
Set the file creation mask from MODE, or print it; 0022 at start.

MODE is octal, as 077, or symbolic, as u=rwx,g=rx,o=. The shell keeps
the mask and prints it back; the file system gives each file its mode,
so the mask changes no file.

Options:
  -p                     print the mask as a umask command
  -S                     print the mask as u=...,g=...,o=..., after MODE too
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 a MODE that cannot be read; 2 an invalid option.

Example:
  umask
"#,
        tail: "",
    },
    Manual {
        name: "unset",
        follows: "",
        text: r#"Usage: unset [-f] [-v] [-n] [NAME]...
Remove each variable or function NAME.

Without -f or -v, a NAME that is no variable is tried as a function.
NAME[KEY] removes one element of an array.

Options:
  -f                     remove functions only
  -v                     remove variables only
  -n                     remove a reference variable, not what it refers to
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0; 1 a read-only variable, or an invalid NAME with -v;
2 an invalid option.

Example:
  unset 'size[a]' tmp
"#,
        tail: "",
    },
    Manual {
        name: "wait",
        follows: "",
        text: r#"Usage: wait [-n] [-f] [-p VAR] [ID]...
Wait for background jobs to end: every job, or each ID.

An ID is a process ID, as $! gives, or %N for job N.

Options:
  -n                     wait for the first of the jobs to end
  -p VAR                 set VAR to the process ID of the job waited for
  -f                     accepted and has no effect
      --help             print this manual and exit 2

  Any option not listed here is refused.

Exit status: that of the last ID; 0 with no ID; 127 for an ID that is
no job of this shell; 2 an invalid option.

Example:
  grep -r needle /w > hits.txt & wait $!
"#,
        tail: "",
    },
];
