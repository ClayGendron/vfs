//! The manuals of the vfs host's verbs with no Unix name. Each one's first line is the
//! usage line the host prints after a misuse.

use super::Manual;

pub(super) const STUBS: usize = 0;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "edit",
        follows: "",
        text: r"Usage: edit [-a] PATH OLD NEW
Replace the first OLD in PATH with NEW.

Options:
  -a, --all      replace every OLD
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  edit /docs/a.md 'teh' 'the'
",
    },
    Manual {
        name: "glob",
        follows: "",
        text: r"Usage: glob [-t f|d] [-n MAX] [--files-from=FILE] PATTERN [PATH]...
Print the paths whose names or paths match PATTERN.

The paths are looked for beneath each PATH, or every mount.

Options:
  -t, --type=f|d         only files, or only directories
  -n, --max-count=MAX    print at most MAX paths
      --files-from=FILE  read more PATHs from FILE, one a line; - is
                         standard input
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 found; 1 found nothing; 2 trouble.

Example:
  glob '**/*.md' /docs
",
    },
    Manual {
        name: "grant",
        follows: "",
        text: r"Usage: grant PATH PRINCIPAL LEVEL
Give PRINCIPAL the level LEVEL at PATH and beneath.

LEVEL is list, read, add, contribute or read_write.

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  grant /docs alice read
",
    },
    Manual {
        name: "grants",
        follows: "",
        text: r"Usage: grants PATH
Print PATH PRINCIPAL LEVEL for each grant deciding access at PATH.

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  grants /docs/a.md
",
    },
    Manual {
        name: "mkedge",
        follows: "",
        text: r"Usage: mkedge -t TYPE SOURCE TARGET
Make an edge of TYPE from SOURCE to TARGET, or refresh it.

Options:
  -t, --type=TYPE  the edge's type
      --help       print this manual and exit
      --version    print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  mkedge -t cites /docs/a.md /docs/b.md
",
    },
    Manual {
        name: "revoke",
        follows: "",
        text: r"Usage: revoke PATH PRINCIPAL
Remove the grant of PRINCIPAL at exactly PATH.

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  revoke /docs alice
",
    },
    Manual {
        name: "rmedge",
        follows: "",
        text: r"Usage: rmedge -t TYPE SOURCE TARGET
Remove the edge of TYPE from SOURCE to TARGET.

Options:
  -t, --type=TYPE  the edge's type
      --help       print this manual and exit
      --version    print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  rmedge -t cites /docs/a.md /docs/b.md
",
    },
    Manual {
        name: "search",
        follows: "",
        text: r"Usage: search [-n LIMIT] [--files-from=FILE] QUERY [PATH]...
Print the paths that best match QUERY, best first.

The paths are looked for beneath each PATH, or every mount.

Options:
  -n, --limit=LIMIT      print at most LIMIT paths (10)
      --files-from=FILE  read more PATHs from FILE, one a line; - is
                         standard input
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 found; 1 found nothing; 2 trouble.

Example:
  search 'token expiry' /docs
",
    },
    Manual {
        name: "traverse",
        follows: "",
        text: r"Usage: traverse [OPTION]... [--files-from=FILE] METHOD [START]...
Walk the edges from each START by METHOD.

METHOD is inbound, outbound, neighborhood or meet.

Options:
  -d, --depth=DEPTH         hops from the nearest start, or all (1)
  -t, --type=TYPE           follow edges of TYPE
  -T, --exclude-type=TYPE   leave edges of TYPE out
  -n, --limit=LIMIT         at most LIMIT nodes from each storage (128)
  -m, --minimal             a meet keeps only the nodes that hold the
                            starts together
  -e, --edges               print SOURCE TYPE TARGET for each edge, not
                            the nodes
      --files-from=FILE     read more STARTs from FILE, one a line; - is
                            standard input
      --help                print this manual and exit
      --version             print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 found; 1 found nothing; 2 trouble.

Example:
  traverse -d 2 outbound /docs/a.md
",
    },
];
