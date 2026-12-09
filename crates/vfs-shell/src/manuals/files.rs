//! The manuals of the library's file programs.

use super::Manual;

pub(super) const STUBS: usize = 0;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "chmod",
        follows: "GNU coreutils chmod",
        text: r"Usage: chmod [OPTION]... MODE[,MODE]... FILE...
Change the mode of each FILE to MODE.

MODE is octal, such as 644, or symbolic, such as u+x or go-w. A MODE
that begins with - may come first, as in chmod -x FILE. A directory
is not walked: -R is not served.

Options:
  -f, --quiet, --silent  print no message for a FILE that cannot be changed
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Not served: -R, -c, -h, -v, --changes, --dereference, --recursive,
  --no-dereference, --no-preserve-root, --preserve-root, --reference, --verbose.

Exit status: 0 done; 1 a FILE could not be changed, or a misuse.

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

Options:
  -a, --archive               the same as -r
  -r, -R, --recursive         copy each directory and all it holds
  -n, --no-clobber            do not replace a file that exists
  -t, --target-directory=DIRECTORY
                              copy each SOURCE into DIRECTORY
      --update[=WHEN]         none is -n; none-fail refuses a DEST that exists
                              and exits 1; all and older have no effect
  -v, --verbose               print a line for each file copied
  -i, --interactive           prompt before replacing a file that exists
  -f, --force                 accepted and has no effect
  -d, -p, -u                  accepted and has no effect
  -L, --dereference           accepted and has no effect
  -P, --no-dereference        accepted and has no effect
      --preserve[=ATTR_LIST]  accepted and has no effect
      --help                  print this manual and exit
      --version               print the shell's version and exit

  Any option not listed here is refused.

Not served: -T, -l, --attributes-only, --backup, --copy-contents, --debug,
  --link, --no-preserve, --no-target-directory, --one-file-system, --parents,
  --keep-directory-symlink, --remove-destination, --sparse, --reflink,
  --strip-trailing-slashes, --suffix, --symbolic-link, --context.

Exit status: 0 done; 1 a SOURCE could not be copied, or a misuse.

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

Options:
  -b, --brief      print the kind alone, with no name before it
      --mime-type  print inode/directory, inode/x-empty, text/plain or
                   application/octet-stream
      --help       print this manual and exit
      --version    print the shell's version and exit

  Any option not listed here is refused.

Not served: -0, -c, -C, -d, -e, -E, -f, -F, -h, -i, -k, -l, -L, -m, -n, -N,
  -p, -P, -r, -s, -S, -z, -Z, --files-from, --mime, --mime-encoding,
  --separator.

Exit status: 0 done, even for a FILE that cannot be opened; 1 a misuse.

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

Options:
  -a, --all              list names that begin with ., and . and ..
  -A, --almost-all       list names that begin with ., but not . and ..
  -d, --directory        list a directory itself, not its entries
  -F                     mark directories with / and executable files with *
      --classify[=WHEN]  -F when WHEN is always; never and auto mark none
  -l                     print the mode and the kind before each name
  -p                     mark directories with /
  -r, --reverse          reverse the order
  -R, --recursive        list each directory below, too
  -1, -C, -f, -U, -x     accepted and has no effect
  -h, --human-readable   accepted and has no effect
  -N, --literal          accepted and has no effect
      --color[=WHEN]     accepted and has no effect
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Not served: -S, -t, --escape, --dired, --full-time, --group-directories-first,
  --inode, --kibibytes, --numeric-uid-gid, --no-group, --hide-control-chars,
  --size, --width, --ignore-backups, --file-type, --si,
  --dereference-command-line, --dereference-command-line-symlink-to-dir, --hide,
  --ignore, --indicator-style, --dereference, --quote-name, --quoting-style,
  --format, --show-control-chars, --sort, --tabsize, --time, --time-style,
  --zero, --hyperlink, --block-size, --context, --author.

Exit status: 0 done; 2 a FILE not found, or a misuse.

Example:
  ls -AF docs
",
    },
    Manual {
        name: "mkdir",
        follows: "GNU coreutils mkdir",
        text: r"Usage: mkdir [OPTION]... DIRECTORY...
Create each DIRECTORY.

Options:
  -m, --mode=MODE  refuse a MODE chmod would refuse; MODE is not applied
  -p, --parents    create missing parents; a DIRECTORY that exists is no error
  -v, --verbose    print a line for each directory created
      --help       print this manual and exit
      --version    print the shell's version and exit

  Any option not listed here is refused.

Not served: --context.

Exit status: 0 done; 1 a DIRECTORY could not be created, or a misuse.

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

Options:
  -n, --no-clobber     do not replace a file that exists
  -i, --interactive    prompt before replacing a file that exists
  -f, --force          do not prompt; overrides -i and -n
  -t, --target-directory=DIRECTORY
                       move each SOURCE into DIRECTORY
      --update[=WHEN]  none is -n; none-fail refuses a DEST that exists
                       and exits 1; all and older have no effect
  -v, --verbose        print a line for each file moved
  -u                   accepted and has no effect
      --help           print this manual and exit
      --version        print the shell's version and exit

  Any option not listed here is refused.

Not served: -T, --backup, --context, --debug, --exchange, --no-copy,
  --no-target-directory, --strip-trailing-slashes, --suffix.

Exit status: 0 done; 1 a SOURCE could not be moved, or a misuse.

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

Options:
  -d, --dir                 remove an empty directory
  -f, --force               ignore a FILE that does not exist; never ask
  -i                        ask before each removal
  -I                        ask once, before more than three FILEs or -r
      --interactive[=WHEN]  WHEN never, once (-I) or always (-i, the default)
  -r, -R, --recursive       remove each directory and all it holds
  -v, --verbose             print a line for each file removed
      --help                print this manual and exit
      --version             print the shell's version and exit

  Any option not listed here is refused.

Not served: --one-file-system, --no-preserve-root, --preserve-root.

Exit status: 0 done; 1 a FILE could not be removed, or a misuse.

Example:
  rm -r build
",
    },
    Manual {
        name: "rmdir",
        follows: "GNU coreutils rmdir",
        text: r"Usage: rmdir [OPTION]... DIRECTORY...
Remove each DIRECTORY, if it is empty.

Options:
      --ignore-fail-on-non-empty  say nothing of a DIRECTORY that is not empty
  -p, --parents                   remove each parent DIRECTORY names, in turn
  -v, --verbose                   print a line for each directory removed
      --help                      print this manual and exit
      --version                   print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 a DIRECTORY could not be removed, or a misuse.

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

Options:
  -c, --format=FORMAT  print FORMAT and a newline for each FILE
      --printf=FORMAT  print FORMAT for each FILE, reading \n, \t and \\
  -L, --dereference    accepted and has no effect
      --help           print this manual and exit
      --version        print the shell's version and exit

  Any option not listed here is refused.

Not served: -f, -t, --cached, --file-system, --terse.

Exit status: 0 done; 1 a FILE not found, or a misuse.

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

Options:
  -c, --no-create       create no FILE; set the time of those that exist
  -a, -f, -m            accepted and has no effect
  -h, --no-dereference  accepted and has no effect
      --help            print this manual and exit
      --version         print the shell's version and exit

  Any option not listed here is refused.

Not served: -d, -r, -t, --time, --date, --reference.

Exit status: 0 done; 1 a FILE could not be touched, or a misuse.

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

Options:
  -a              draw the names that begin with ., too
  -d              draw directories only
  -I PATTERN      leave out each name that matches PATTERN
  -L LEVEL        draw at most LEVEL levels below each DIRECTORY
  -P PATTERN      draw only the files that match PATTERN, and directories
      --noreport  leave out the last line
      --help      print this manual and exit
      --version   print the shell's version and exit

  Any option not listed here is refused.

Not served: -A, -c, -C, -D, -f, -F, -g, -h, -H, -i, -J, -l, -n, -N, -o, -p,
  -q, -Q, -r, -R, -s, -S, -t, -T, -u, -U, -v, -x, -X, --dirsfirst, --du,
  --filelimit.

Exit status: 0 done, even for a FILE named as a DIRECTORY; 1 a misuse;
2 a DIRECTORY not found.

Example:
  tree -L 2 docs
",
    },
];
