//! The manuals of the library's text programs.

use super::Manual;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "basename",
        follows: "GNU coreutils basename",
        text: r"Usage: basename NAME [SUFFIX]
  or:  basename OPTION... NAME...
Print each NAME with its leading directories removed.

A SUFFIX that ends NAME, and is not all of it, is removed too.
",
        tail: r"Exit status: 0 done; 1 a misuse, such as no NAME.

Example:
  basename /w/notes/todo.txt .txt   # todo
",
    },
    Manual {
        name: "cat",
        follows: "GNU coreutils cat",
        text: r"Usage: cat [OPTION]... [FILE]...
Write each FILE, or standard input, to standard output.

A FILE of - is standard input.
",
        tail: r"Exit status: 0 done; 1 a FILE could not be read, or a misuse.

Example:
  cat -n notes.txt
",
    },
    Manual {
        name: "cut",
        follows: "GNU coreutils cut",
        text: r"Usage: cut OPTION... [FILE]...
Print the selected parts of each line of each FILE.

LIST is numbers and ranges separated by commas, such as 1,3-5,7-.
One of -b, -c and -f is required.
",
        tail: r"Exit status: 0 done; 1 a FILE could not be read, or a misuse.

Example:
  cut -d, -f1,3 data.csv
",
    },
    Manual {
        name: "dirname",
        follows: "GNU coreutils dirname",
        text: r"Usage: dirname [OPTION]... NAME...
Print each NAME with its last component removed.

A NAME with no slash prints '.'; the root prints '/'.
",
        tail: r"Exit status: 0 done; 1 a misuse, such as no NAME.

Example:
  dirname /w/notes/todo.txt   # /w/notes
",
    },
    Manual {
        name: "head",
        follows: "GNU coreutils head",
        text: r"Usage: head [OPTION]... [FILE]...
Print the first 10 lines of each FILE, or of standard input.

NUM may end in a multiplier such as K or M. With more than one FILE,
each is headed by its name. -NUM alone is the same as -n NUM.
",
        tail: r"Exit status: 0 done; 1 a FILE could not be read, or a misuse.

Example:
  head -n 5 notes.txt
",
    },
    Manual {
        name: "nl",
        follows: "GNU coreutils nl",
        text: r"Usage: nl [OPTION]... [FILE]...
Number the lines of each FILE, or of standard input.

A line \:\:\:, \:\: or \: starts a header, a body or a footer, and
prints empty. STYLE is a, every line; t, lines not empty; or n, none.
By default only body lines are numbered, by t. A STYLE of pBRE is
refused. FORMAT is ln, left; rn, right; or rz, right with zeros.
",
        tail: r"Exit status: 0 done; 1 a FILE could not be read, or a misuse.

Example:
  nl -ba -w3 notes.txt
",
    },
    Manual {
        name: "printenv",
        follows: "GNU coreutils printenv",
        text: r"Usage: printenv [OPTION]... [VARIABLE]...
Print the value of each exported VARIABLE, or every exported one.

With no VARIABLE, printenv prints NAME=VALUE for each exported
variable, by name. A variable that is set and not exported is not
printed.
",
        tail: r"Exit status: 0 done; 1 a VARIABLE is not exported; 2 a misuse.

Example:
  printenv PWD
",
    },
    Manual {
        name: "seq",
        follows: "GNU coreutils seq",
        text: r"Usage: seq [OPTION]... LAST
  or:  seq [OPTION]... FIRST LAST
  or:  seq [OPTION]... FIRST INCREMENT LAST
Print the numbers from FIRST to LAST, by INCREMENT, one a line.

FIRST and INCREMENT are 1 when not given. Each number is a decimal
integer that fits in 64 bits; a fraction or a larger number is refused.
",
        tail: r"Exit status: 0 done; 1 a number refused, or a misuse.

Example:
  seq -w 1 10
",
    },
    Manual {
        name: "sort",
        follows: "GNU coreutils sort",
        text: r"Usage: sort [OPTION]... [FILE]...
Sort the lines of each FILE, or of standard input, byte by byte.
",
        tail: r"Exit status: 0 sorted, or in order with -c; 1 out of order; 2 trouble.

Example:
  sort -t, -k2,2n data.csv   # by the second field, as numbers
",
    },
    Manual {
        name: "tail",
        follows: "GNU coreutils tail",
        text: r"Usage: tail [OPTION]... [FILE]...
Print the last 10 lines of each FILE, or of standard input.

NUM may end in a multiplier such as K or M. With more than one FILE,
each is headed by its name. -NUM alone is the same as -n NUM. A file
does not grow while it is read, so -f, -F and --follow end at its end.
",
        tail: r"Exit status: 0 done; 1 a FILE could not be read, or a misuse.

Example:
  tail -n +2 data.csv   # every line but the first
",
    },
    Manual {
        name: "tee",
        follows: "GNU coreutils tee",
        text: r"Usage: tee [OPTION]... [FILE]...
Copy standard input to standard output and to each FILE.

A FILE of - is a file named -, not standard output.
",
        tail: r"Exit status: 0 done; 1 a FILE could not be written, or a misuse.

Example:
  sort data.txt | tee sorted.txt | head -n 3
",
    },
    Manual {
        name: "tr",
        follows: "GNU coreutils tr",
        text: r"Usage: tr [OPTION]... SET1 [SET2]
Translate, squeeze or delete the bytes of standard input.

A SET holds bytes, ranges such as a-z, classes such as [:digit:],
repeats such as [x*3], and escapes such as \n. Options end at SET1.
",
        tail: r"Exit status: 0 done; 1 a misuse, such as a missing SET.

Examples:
  tr a-z A-Z < notes.txt
  tr -d '\r' < dos.txt   # drop carriage returns
",
    },
    Manual {
        name: "uniq",
        follows: "GNU coreutils uniq",
        text: r"Usage: uniq [OPTION]... [INPUT [OUTPUT]]
Print one line of each run of equal adjacent lines.

Reads INPUT, or standard input, and writes OUTPUT, or standard output.
Only adjacent lines compare: sort the input first.
",
        tail: r"Exit status: 0 done; 1 a file could not be read or written, or a misuse.

Example:
  sort words.txt | uniq -c | sort -rn | head
",
    },
    Manual {
        name: "wc",
        follows: "GNU coreutils wc",
        text: r"Usage: wc [OPTION]... [FILE]...
Print the counts of lines, words and bytes of each FILE.

With no option, prints lines, words and bytes. With more than one
FILE, a last line holds the totals.
",
        tail: r"Exit status: 0 done; 1 a FILE could not be read, or a misuse.

Example:
  wc -l *.txt
",
    },
];
