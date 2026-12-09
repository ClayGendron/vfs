//! The manuals of the library's file programs.

use super::Manual;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "chmod",
        follows: "GNU coreutils chmod",
        text: r"Usage: chmod [OPTION]... MODE[,MODE]... FILE...
Change the mode of each FILE to MODE.

MODE is octal, such as 644, or symbolic, such as u+x or go-w. A MODE
that begins with - may come first, as in chmod -x FILE. A directory
is not walked: -R is not served.
",
        tail: r"Exit status: 0 done; 1 a FILE could not be changed, or a misuse.

Examples:
  chmod +x run.sh
  chmod 644 notes.txt
",
    },
    Manual {
        name: "cp",
        follows: "GNU coreutils cp",
        text: r"Usage: cp [OPTION]... SOURCE DEST
  or:  cp [OPTION]... SOURCE... DIRECTORY
  or:  cp [OPTION]... -t DIRECTORY SOURCE...
Copy SOURCE to DEST, or each SOURCE into DIRECTORY.

A directory is copied only with -r, -R or -a.
",
        tail: r"Exit status: 0 done; 1 a SOURCE could not be copied, or a misuse.

Example:
  cp -r docs backup
",
    },
    Manual {
        name: "file",
        follows: "",
        text: r"Usage: file [OPTION]... FILE...
Name the kind of each FILE from its bytes.

A kind is directory, empty, ASCII text, Unicode text, UTF-8 text, or
data for bytes that are not text; text may end in ', with CRLF line
terminators' or ', with no line terminators'. A FILE that cannot be
opened prints cannot open and the reason.
",
        tail: r"Exit status: 0 done, even for a FILE that cannot be opened; 1 a misuse.

Example:
  file -b notes.txt
",
    },
    Manual {
        name: "ls",
        follows: "GNU coreutils ls",
        text: r"Usage: ls [OPTION]... [FILE]...
List each FILE, or the entries of each directory FILE.

Names print one a line, in byte order; -l adds no size, owner or time.
",
        tail: r"Exit status: 0 done; 2 a FILE not found, or a misuse.

Example:
  ls -AF docs
",
    },
    Manual {
        name: "mkdir",
        follows: "GNU coreutils mkdir",
        text: r"Usage: mkdir [OPTION]... DIRECTORY...
Create each DIRECTORY.
",
        tail: r"Exit status: 0 done; 1 a DIRECTORY could not be created, or a misuse.

Example:
  mkdir -p out/2026/12
",
    },
    Manual {
        name: "mv",
        follows: "GNU coreutils mv",
        text: r"Usage: mv [OPTION]... SOURCE DEST
  or:  mv [OPTION]... SOURCE... DIRECTORY
  or:  mv [OPTION]... -t DIRECTORY SOURCE...
Move SOURCE to DEST, or each SOURCE into DIRECTORY.
",
        tail: r"Exit status: 0 done; 1 a SOURCE could not be moved, or a misuse.

Examples:
  mv draft.txt final.txt
  mv -t archive/ a.txt b.txt
",
    },
    Manual {
        name: "rm",
        follows: "GNU coreutils rm",
        text: r"Usage: rm [OPTION]... FILE...
Remove each FILE.

A directory is removed only with -r or -R, or with -d when empty.
A question is answered on standard input; no answer is no.
",
        tail: r"Exit status: 0 done; 1 a FILE could not be removed, or a misuse.

Example:
  rm -r build
",
    },
    Manual {
        name: "rmdir",
        follows: "GNU coreutils rmdir",
        text: r"Usage: rmdir [OPTION]... DIRECTORY...
Remove each DIRECTORY, if it is empty.
",
        tail: r"Exit status: 0 done; 1 a DIRECTORY could not be removed, or a misuse.

Example:
  rmdir -p out/2026/12
",
    },
    Manual {
        name: "stat",
        follows: "",
        text: r"Usage: stat [OPTION]... FILE...
Print the name, size and kind of each FILE.

FORMAT takes %n, the name; %N, the name quoted; %s, the size in bytes;
%F, the kind; %A, the mode ls -l prints; %a, its octal digits; %y and
%Y, the time it last changed, - and 0 where the host keeps none; and %%.
The host keeps no owners and no other time, so any other sequence, such
as %x or %U, is refused. A directory's size is the one the host gives.
",
        tail: r"Exit status: 0 done; 1 a FILE not found, or a misuse.

Example:
  stat -c '%s %n' notes.txt
",
    },
    Manual {
        name: "touch",
        follows: "GNU coreutils touch",
        text: r"Usage: touch [OPTION]... FILE...
Set the time of each FILE to now, creating it empty if missing.

A file here keeps one time, so -a and -m set the same time.
",
        tail: r"Exit status: 0 done; 1 a FILE could not be touched, or a misuse.

Example:
  touch notes.txt
",
    },
    Manual {
        name: "tree",
        follows: "",
        text: r"Usage: tree [OPTION]... [DIRECTORY]...
Draw each DIRECTORY, or ., and all it holds, as a tree of names.

Names are drawn in byte order; a name that begins with . is left out
unless -a. A last line counts the directories and the files below each
DIRECTORY. A PATTERN is a glob of names, with | between alternatives.
",
        tail: r"Exit status: 0 done, even for a FILE named as a DIRECTORY; 1 a misuse;
2 a DIRECTORY not found.

Example:
  tree -L 2 docs
",
    },
];
