//! The manuals of the keywords that open a construct.

use super::Manual;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "!",
        follows: "",
        text: r#"Usage: ! PIPELINE
Run a pipeline and invert its exit status.

The mark applies to the whole pipeline and stands before its first
command; '!' after a '|' is a syntax error. Two marks cancel out. Under
set -e, an inverted pipeline that fails does not end the line.

Exit status: 0 when PIPELINE fails; 1 when it succeeds.

Example:
  if ! grep -q needle a.txt; then echo absent; fi
"#,
        tail: "",
    },
    Manual {
        name: "((",
        follows: "",
        text: r#"Usage: (( EXPRESSION ))
Evaluate an arithmetic expression and test whether it is not zero.

EXPRESSION holds 64-bit integers, which wrap on overflow, and C's
operators: + - * / % **, comparisons, && ||, ?: and assignments such as
n += 2 or i++. A name is read as a variable, with or without '$'.
Division by zero is an error. $(( EXPRESSION )) gives the value instead.

Exit status: 0 when EXPRESSION is not zero; 1 when it is zero or an error.

Examples:
  (( n > 10 )) && echo big
  (( count++ ))
"#,
        tail: "",
    },
    Manual {
        name: "[[",
        follows: "",
        text: r#"Usage: [[ EXPRESSION ]]
Test a condition, with patterns and regular expressions.

Words are neither split nor expanded as paths. '==' and '!=' match the
right side as a glob unless it is quoted; '=~' matches an extended regular
expression and puts the groups in BASH_REMATCH. '&&', '||', '!' and
parentheses combine tests. The tests of 'test' work too, such as -f, -d,
-n, -z, -v, -eq, -lt and -nt; '<' and '>' compare strings.

Exit status: 0 true; 1 false; 2 an invalid regular expression.

Examples:
  [[ -f $f && $f == *.txt ]] && echo text
  [[ $v =~ ^([0-9]+)$ ]] && echo "${BASH_REMATCH[1]}"
"#,
        tail: "",
    },
    Manual {
        name: "case",
        follows: "",
        text: r#"Usage: case WORD in [PATTERN [| PATTERN]...) COMMANDS ;;]... esac
Run the commands of the first pattern that matches a word.

Each PATTERN is a glob, with '*', '?' and brackets; a quoted pattern
matches itself. A '(' may open a pattern. An arm that ends in ';;' stops;
';&' runs the next arm's commands as well; ';;&' tests the patterns that
follow.

Exit status: the status of the last command run; 0 when no pattern matches.

Example:
  case $f in *.txt|*.md) echo doc;; *) echo other;; esac
"#,
        tail: "",
    },
    Manual {
        name: "for",
        follows: "",
        text: r#"Usage: for NAME [in WORDS ... ] ; do COMMANDS; done
  or:  for (( INIT; TEST; STEP )); do COMMANDS; done
Run commands once for each word, or while an arithmetic test holds.

With no 'in', the words are the positional parameters, as with "$@".
The words are expanded and split as a command's arguments are. In the
second form INIT runs once, TEST before each pass and STEP after it; an
empty TEST is true. 'break' leaves the loop; 'continue' starts the next.

Exit status: the status of the last command run; 0 when none ran.

Examples:
  for f in *.txt; do wc -l "$f"; done
  for ((i = 0; i < 3; i++)); do echo "$i"; done
"#,
        tail: "",
    },
    Manual {
        name: "function",
        follows: "",
        text: r#"Usage: function NAME { COMMANDS ; }
  or:  NAME () { COMMANDS ; }
Define a shell function.

A call of NAME runs COMMANDS in the current shell, with its arguments as
$1, $2 and so on. 'local' gives the function a variable of its own, and
'return N' ends it with status N. 'declare -f NAME' prints it and
'unset -f NAME' removes it. 'function NAME () { ...; }' is also read.

Exit status: 0 when defined; a call returns its last command's status.

Example:
  greet() { echo "hello $1"; }; greet world
"#,
        tail: "",
    },
    Manual {
        name: "if",
        follows: "",
        text: r#"Usage: if COMMANDS; then COMMANDS; [elif COMMANDS; then COMMANDS;]... fi
  or:  if COMMANDS; then COMMANDS; [elif ...]... else COMMANDS; fi
Run commands when a test command succeeds.

The COMMANDS after 'if' run first; when their status is 0, the part after
'then' runs. Otherwise each 'elif' is tried in turn, then 'else'. Any
command can be the test: [[ ]], (( )), grep -q and so on.

Exit status: the status of the part that ran; 0 when no part ran.

Example:
  if [[ -d $d ]]; then ls "$d"; else echo "no $d"; fi
"#,
        tail: "",
    },
    Manual {
        name: "select",
        follows: "",
        text: r#"Usage: select NAME [in WORDS ... ;] do COMMANDS; done
Print a numbered menu of words and run commands on each reply read.

The menu and the prompt, $PS3 or '#? ', go to standard error. Each line
read from standard input is put in REPLY, and NAME is set to the word of
that number, or to empty for any other reply. The loop runs until the
input ends. With no 'in', the words are the positional parameters.

Exit status: 1 when the input ends.

Example:
  printf '2\n' | { select c in red green; do echo "$c"; done; }
"#,
        tail: "",
    },
    Manual {
        name: "time",
        follows: "",
        text: r#"Usage: time [-p] [PIPELINE]
Run a pipeline; this shell does not print the time it took.

bash prints the real, user and system times on standard error. This
shell runs PIPELINE and prints no times. With no PIPELINE, it does
nothing.

Options:
  -p  accepted and has no effect

Exit status: the status of PIPELINE; 0 with no PIPELINE.

Example:
  time sort big.txt > sorted.txt
"#,
        tail: "",
    },
    Manual {
        name: "until",
        follows: "",
        text: r#"Usage: until COMMANDS; do COMMANDS-2; done
Run commands for as long as a test command fails.

COMMANDS run before each pass; the loop ends when their status is 0.
'break' leaves the loop and 'continue' starts the next pass. A
redirection after 'done' applies to the whole loop.

Exit status: the status of the last command of COMMANDS-2; 0 if none ran.

Example:
  i=0; until (( i >= 3 )); do echo "$i"; (( i++ )); done
"#,
        tail: "",
    },
    Manual {
        name: "while",
        follows: "",
        text: r#"Usage: while COMMANDS; do COMMANDS-2; done
Run commands for as long as a test command succeeds.

COMMANDS run before each pass; the loop ends when their status is not 0.
'break' leaves the loop and 'continue' starts the next pass. A
redirection after 'done' applies to the whole loop.

Exit status: the status of the last command of COMMANDS-2; 0 if none ran.

Example:
  while read -r line; do echo "[$line]"; done < list.txt
"#,
        tail: "",
    },
    Manual {
        name: "{",
        follows: "",
        text: r#"Usage: { COMMANDS ; }
Run commands as a group in the current shell.

Unlike ( ), a group's variables and its cd last after it. '{' and '}'
are words: a space follows '{', and a ';' or a newline comes before '}'.
A redirection after '}' applies to every command of the group.

Exit status: the status of the last command of the group.

Example:
  { echo header; cat body.txt; } > out.txt
"#,
        tail: "",
    },
];
