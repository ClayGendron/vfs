//! The manuals of the library's programs that find and edit.

use super::Manual;

pub(super) const STUBS: usize = 0;
pub(super) const FORMS_RUN: usize = 31;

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
  -path PATTERN, -wholename PATTERN  the path as printed matches PATTERN
  -ipath PATTERN                     the same, with no regard to case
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
    },
    Manual {
        name: "grep",
        follows: "GNU grep",
        text: r"Usage: grep [OPTION]... PATTERNS [FILE]...
Print each line of each FILE, or of standard input, that matches.

On vfs, --include, --exclude and --files-from are served with -r or -R
(--files-from implies -r), spelled with '=', when every FILE is a
directory, with no --include after an --exclude, with no -c beside
--include or --exclude, with every other option one of -EFGeiynlLcrRhHsq,
-vx, -m, -A, -B, -C and -NUM with a count in digits, -m above 0, their
long forms, --color and --line-buffered, and for a GLOB of characters,
'*', '?' and brackets with no '/', '**', '{' or '}'. Any other form of
them is refused as not supported.

Options:
  -E, --extended-regexp, -G, --basic-regexp  extended, or basic, regexps
  -F, --fixed-strings, --fixed-regexp        PATTERNS are strings, not regexps
  -e, --regexp=PATTERNS, -f, --file=FILE     PATTERNS given, or read from FILE
  -i, -y, --ignore-case, -v, --invert-match  ignore case; select non-matches
  -w, --word-regexp, -x, --line-regexp       match whole words, or whole lines
  -c, --count, -o, --only-matching           print counts, or only the matches
  -l, --files-with-matches, -L, --files-without-match
                                             print the names that match, or not
  -q, --quiet, --silent, -s, --no-messages   print nothing, or no error message
  -n, --line-number, -H, --with-filename     prefix the line number, or the name
  -h, --no-filename, -Z, --null              no name, or a NUL after each name
  -r, -R, --recursive, --dereference-recursive
                                             search each directory's files too
  -m, --max-count=NUM, --files-from[=FILE]   at most NUM lines; FILE: see On vfs
  -A, --after-context=NUM, -B, --before-context=NUM, -C, --context=NUM
                                             NUM lines after, before or around
  -0, -1, -2, -3, -4, -5, -6, -7, -8, -9     -NUM is the same as -C NUM
  -b, --byte-offset, -a, -I, -U, --text, --binary, --line-buffered
                                             -b: offsets; the rest: no effect
      --color[=WHEN], --colour[=WHEN]        accepted and has no effect
      --help                                 print this manual and exit
      --version                              print the shell's version and exit

  Any option not listed here is refused.

Not served: --perl-regexp, --binary-files, --devices, --directories, --exclude,
  --exclude-from, --exclude-dir, --group-separator, --include, --no-ignore-case,
  --initial-tab, --label, --no-group-separator, --null-data.

Exit status: 0 a line matched; 1 no line matched; 2 an error.
",
    },
    Manual {
        name: "rg",
        follows: "ripgrep",
        text: r"Usage: rg [OPTION]... PATTERN [PATH]...
Search each PATH, piped standard input, or '.', for PATTERN.

Options:
  -e, --regexp=PATTERN                     PATTERN; may be repeated
  -F, --fixed-strings, -v, --invert-match  fixed PATTERN; select non-matches
  -i, --ignore-case, -s, --case-sensitive  ignore case, or do not
  -S, --smart-case                         -i unless PATTERN has a capital
  -w, --word-regexp, -x, --line-regexp     match whole words, or lines
  -n, --line-number, -N, --no-line-number  print line numbers, or not
  -H, --with-filename, -I, --no-filename   print the path, or not
      --heading, --no-heading              group lines by path, or not
  -l, --files-with-matches, --files-without-match
                                           paths that match, or not
  -c, --count, -o, --only-matching         counts, or matches only
  -q, --quiet, --no-messages               print nothing, or no errors
  -m, --max-count=NUM, -d, --max-depth=NUM, --maxdepth=NUM
                                           -m lines a file, -d levels deep
  -A, --after-context=NUM, -B, --before-context=NUM, -C, --context=NUM
                                           NUM lines after, before, around
  -g, --glob=GLOB                          files GLOB matches; !GLOB skips
  -t, --type=TYPE, -T, --type-not=TYPE     only, or no, files of TYPE
  -., --hidden, --files                    search hidden names; list files
  -u, -L, -a, --unrestricted, --follow, --text, --no-ignore
                                           no effect, but -uu is --hidden
  -j, --threads=N, -M, --max-columns=N, --sort=HOW, --color=WHEN, --colour=WHEN
                                           accepted and has no effect
      --help                               print this manual and exit
      --version                            print the shell's version and exit

  Any option not listed here is refused.

Not served: -P, -r, -f, -U, -z, -0, -p, -b, --pcre2, --replace, --file,
  --multiline, --null, --pretty, --json, --type-list, --search-zip,
  --byte-offset.

Exit status: 0 a line matched; 1 no line matched; 2 an error.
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

Options:
  -n, --quiet, --silent              print only what SCRIPT prints
  -e, --expression=SCRIPT            add SCRIPT to the commands
  -f, --file=FILE                    add the commands in FILE
  -E, -r, --regexp-extended          read regexps as extended
  -i[SUFFIX], --in-place[=SUFFIX]    write each FILE back; with SUFFIX,
                                     keep the old one as FILE and SUFFIX
  -l, --line-length=N                wrap the l command at N columns
  -s, --separate                     read each FILE apart, not as one
  -z, --null-data, --zero-terminated
                                     lines end in a NUL byte, not a newline
      --sandbox                      refuse the e, r and w commands
  -b, -u, --binary, --unbuffered, --debug, --posix, --follow-symlinks
                                     accepted and has no effect
      --help                         print this manual and exit
      --version                      print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 a misuse or a bad SCRIPT; 2 a FILE not read;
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

Options:
  -n, --max-args=N       run COMMAND with at most N items
  -I R, --replace[=R]    run COMMAND once a line, R (or {}) replaced by it
  -0, --null             items end in a NUL byte
  -d, --delimiter=DELIM  items end in DELIM, one character
  -r, --no-run-if-empty  do not run COMMAND with no item
  -t, --verbose          print each command line before it runs
  -P, --max-procs=N      accepted; one command runs at a time
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Not served: -L, -s, -E, -e, -a, -p, -x, -i, -l.

Exit status: 0 done; 123 a command exited 1 to 254; 124 one exited 255;
  127 COMMAND not found; 1 a misuse or an unmatched quote.

Example:
  find . -name '*.tmp' -print0 | xargs -0 rm
"#,
    },
];
