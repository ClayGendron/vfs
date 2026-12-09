//! The manuals of the library's programs that find and edit.

use super::Manual;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "find",
        follows: "GNU findutils find",
        text: r"Usage: find [STARTING-POINT]... [EXPRESSION]
Print each file below each STARTING-POINT that EXPRESSION holds for.

The start is '.' when none is given; a directory comes before its entries.
Tests join by -a, -and or nothing, -o or -or, ! or -not, and ( ). With no
-print or -print0, a file EXPRESSION is true of is printed. -maxdepth and
-mindepth apply wherever they stand. A PATTERN holds *, ? and brackets. TYPE
l, p, s, b and c match nothing. -size and -newer stat each entry.

Options:
  -name PATTERN                      the base name matches PATTERN
  -iname PATTERN                     the same, with no regard to case
  -path PATTERN, -wholename PATTERN    the path as printed matches PATTERN
  -ipath PATTERN, -iwholename PATTERN  the same, with no regard to case
  -type TYPE                         TYPE f is a file, d a directory
  -empty                             an empty file, or a directory with none
  -size SIZE                         [+-]N, in units of c, w, b, k, M or G
  -newer FILE                        modified later than FILE was
  -true, -false                      always true, or always false
  -print, -print0                    print the path, then a newline or a NUL
  -prune                             do not descend into it; true
  -quit, -depth, -d                  stop at once; each directory last
  -maxdepth DEPTH                    descend at most DEPTH levels
  -mindepth DEPTH                    test nothing above DEPTH levels
  -help, -version                    the same as --help and --version
      --help                         print this manual and exit
      --version                      print the shell's version and exit

  Any option not listed here is refused.

Not served: -exec, -execdir, -ok, -delete, -printf, -regex, -mtime.

Exit status: 0 done; 1 a STARTING-POINT not found, or a misuse.

Example:
  find . -name '*.md' -not -path './node_modules/*'
",
        tail: "",
    },
    Manual {
        name: "grep",
        follows: "GNU grep",
        text: r"Usage: grep [OPTION]... PATTERNS [FILE]...
Print each line of each FILE, or of standard input, that matches.
",
        tail: r"Exit status: 0 a line matched; 1 no line matched; 2 an error.
",
    },
    Manual {
        name: "sed",
        follows: "GNU sed",
        text: r"Usage: sed [OPTION]... SCRIPT [FILE]...
  or:  sed [OPTION]... -e SCRIPT... [-f FILE]... [FILE]...
Run SCRIPT on each line of each FILE, or of standard input.

SCRIPT is in GNU sed's language. The e command, the e flag of s and
the M flag are refused. A FILE of - is standard input.
",
        tail: r"Exit status: 0 done; 1 a misuse or a bad SCRIPT; 2 a FILE not read;
  4 a read error; or the status q or Q names.

Examples:
  sed -n '/TODO/p' notes.txt
  sed -i 's/old/new/g' notes.txt
",
    },
    Manual {
        name: "xargs",
        follows: "GNU findutils xargs",
        text: r#"Usage: xargs [OPTION]... [COMMAND [ARG]...]
Run COMMAND with the items of standard input as its last arguments.

COMMAND is echo when none is given. Items are split at blanks and
newlines, with ', " and \ quoting, unless -0 or -d names the one
delimiter. A batch holds at most 128 KiB of arguments. Each command
reads empty standard input.
"#,
        tail: r#"Exit status: 0 done; 123 a command exited 1 to 254; 124 one exited 255;
  127 COMMAND not found; 1 a misuse or an unmatched quote.

Example:
  find . -name '*.tmp' -print0 | xargs -0 rm
"#,
    },
];
