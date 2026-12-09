//! The manuals of the library's text programs.

use super::Manual;

pub(super) const STUBS: usize = 0;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "basename",
        follows: "GNU coreutils basename",
        text: r"Usage: basename NAME [SUFFIX]
  or:  basename OPTION... NAME...
Print each NAME with its leading directories removed.

A SUFFIX that ends NAME, and is not all of it, is removed too.

Options:
  -a, --multiple       read every operand as a NAME
  -s, --suffix=SUFFIX  remove SUFFIX from each NAME; implies -a
  -z, --zero           end each line with a NUL byte, not a newline
      --help           print this manual and exit
      --version        print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 a misuse, such as no NAME.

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

Options:
  -A, --show-all          the same as -vET
  -b, --number-nonblank   number the lines that are not empty
  -e                      the same as -vE
  -E, --show-ends         print $ at the end of each line
  -n, --number            number every line
  -s, --squeeze-blank     print one empty line for a run of them
  -t                      the same as -vT
  -T, --show-tabs         print each tab as ^I
  -u                      accepted and has no effect
  -v, --show-nonprinting  show control bytes as ^X and M-X, not tabs
      --help              print this manual and exit
      --version           print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 a FILE could not be read, or a misuse.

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

Options:
  -b, --bytes=LIST       select only these bytes
  -c, --characters=LIST  select only these characters
  -d, --delimiter=DELIM  separate fields by DELIM, not by a tab
  -f, --fields=LIST      select only these fields
  -n                     accepted and has no effect
  -s, --only-delimited   skip lines with no delimiter, with -f
      --complement       select what LIST does not name
      --output-delimiter=STRING
                         join the selected fields with STRING
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Not served: -z, --zero-terminated, --whitespace-delimited, --no-partial.

Exit status: 0 done; 1 a FILE could not be read, or a misuse.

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

Options:
  -z, --zero     end each line with a NUL byte, not a newline
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 a misuse, such as no NAME.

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

Options:
  -c, --bytes=[-]NUM     print the first NUM bytes; with -, all but the last
  -n, --lines=[-]NUM     print the first NUM lines; with -, all but the last
  -q, --quiet, --silent  never print the name headers
  -v, --verbose          always print the name headers
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Not served: -z, --zero-terminated.

Exit status: 0 done; 1 a FILE could not be read, or a misuse.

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

Options:
  -b, --body-numbering=STYLE     number body lines by STYLE
  -h, --header-numbering=STYLE   number header lines by STYLE
  -f, --footer-numbering=STYLE   number footer lines by STYLE
  -n, --number-format=FORMAT     place each number by FORMAT; rn by default
  -w, --number-width=N           make each number N columns wide; 6 by default
  -s, --number-separator=STRING  put STRING after each number, not a tab
  -v, --starting-line-number=N   number from N
  -i, --line-increment=N         add N to the number for each numbered line
  -p, --no-renumber              go on numbering across sections
      --help                     print this manual and exit
      --version                  print the shell's version and exit

  Any option not listed here is refused.

Not served: -d, -l, --join-blank-lines, --section-delimiter.

Exit status: 0 done; 1 a FILE could not be read, or a misuse.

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

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Not served: -0, --null.

Exit status: 0 done; 1 a VARIABLE is not exported; 2 a misuse.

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

Options:
  -s, --separator=STRING  separate the numbers by STRING, not a newline
  -w, --equal-width       pad the numbers with leading zeros to one width
      --help              print this manual and exit
      --version           print the shell's version and exit

  Any option not listed here is refused.

Not served: -f, --format.

Exit status: 0 done; 1 a number refused, or a misuse.

Example:
  seq -w 1 10
",
    },
    Manual {
        name: "sort",
        follows: "GNU coreutils sort",
        text: r"Usage: sort [OPTION]... [FILE]...
Sort the lines of each FILE, or of standard input, byte by byte.

Options:
  -b, --ignore-leading-blanks    skip the blanks at the start of each key
  -d, --dictionary-order         compare only blanks, letters and digits
  -f, --ignore-case              compare letters without regard to case
  -g, --general-numeric-sort     compare as general numbers
  -h, --human-numeric-sort       compare human numbers, such as 2K and 1G
  -M, --month-sort               compare month names, JAN to DEC
  -n, --numeric-sort             compare as numbers
  -r, --reverse                  reverse the order
  -V, --version-sort             compare as version numbers
  -c, -C                         check that the input is sorted
      --check[=WORD]             -c, or -C with quiet or silent
  -k, --key=KEYDEF               sort by a key: F[.C][OPTS][,F[.C][OPTS]]
  -o, --output=FILE              write to FILE, not to standard output
  -s, --stable                   keep lines with equal keys in their input order
  -S, --buffer-size=SIZE         accepted and has no effect
  -t, --field-separator=SEP      separate fields by SEP, not by blanks
  -T, --temporary-directory=DIR  accepted and has no effect
  -u, --unique                   print one line of each run of equal lines
  -z, --zero-terminated          end each line with a NUL byte, not a newline
      --help                     print this manual and exit
      --version                  print the shell's version and exit

  Any option not listed here is refused.

Not served: --compress-program, --debug, --files0-from, --ignore-nonprinting,
  --merge, --random-sort, --random-source, --sort, --batch-size, --parallel.

Exit status: 0 sorted, or in order with -c; 1 out of order; 2 trouble.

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

Options:
  -c, --bytes=[+]NUM     print the last NUM bytes; with +, from byte NUM
  -f, -F                 accepted and has no effect
      --follow[=HOW]     accepted and has no effect; HOW is name or descriptor
  -n, --lines=[+]NUM     print the last NUM lines; with +, from line NUM
  -q, --quiet, --silent  never print the name headers
  -v, --verbose          always print the name headers
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Not served: -z, --max-unchanged-stats, --pid, --retry, --sleep-interval,
  --zero-terminated, --debug.

Exit status: 0 done; 1 a FILE could not be read, or a misuse.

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

Options:
  -a, --append             append to each FILE, do not replace it
  -i, --ignore-interrupts  accepted and has no effect
  -p                       accepted and has no effect
      --output-error[=MODE]
                           accepted and has no effect; MODE is warn,
                           warn-nopipe, exit or exit-nopipe
      --help               print this manual and exit
      --version            print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 a FILE could not be written, or a misuse.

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

Options:
  -c, -C, --complement   use the bytes not in SET1
  -d, --delete           delete the bytes of SET1
  -s, --squeeze-repeats  replace each run of one byte of the last SET by one
  -t, --truncate-set1    cut SET1 to the length of SET2
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 a misuse, such as a missing SET.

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

Options:
  -c, --count                  print each line after the size of its run
  -d, --repeated               print only lines that repeat, once each
  -D                           print every line that repeats
      --all-repeated[=METHOD]  -D; METHOD prepend or separate prints an
                               empty line before or between runs; none is -D
  -i, --ignore-case            compare letters without regard to case
  -u, --unique                 print only lines that do not repeat
  -f, --skip-fields=N          skip the first N fields of each line
  -s, --skip-chars=N           skip the first N characters of each line
  -w, --check-chars=N          compare at most N characters
      --help                   print this manual and exit
      --version                print the shell's version and exit

  Any option not listed here is refused.

Not served: --group, --zero-terminated.

Exit status: 0 done; 1 a file could not be read or written, or a misuse.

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

Options:
  -c, --bytes            print the count of bytes
  -m, --chars            print the count of characters
  -l, --lines            print the count of newlines
  -L, --max-line-length  print the length of the longest line
  -w, --words            print the count of words
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Not served: --debug, --files0-from, --total.

Exit status: 0 done; 1 a FILE could not be read, or a misuse.

Example:
  wc -l *.txt
",
    },
];
