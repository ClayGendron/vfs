//! The manuals of `help` and `man`, the two names that print manuals.

use super::Manual;

pub(super) const STUBS: usize = 0;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "help",
        follows: "",
        text: r"Usage: help [-dms] [NAME]...
Print the manual of each NAME, or with no NAME list every name.

A NAME is matched exactly, never as a pattern. The list holds the
commands, bash's builtins, its keywords and the words this shell refuses.

Options:
  -d          print NAME - PURPOSE for each NAME, or for every name
  -m          print each manual whole, as with no option
  -s          print the synopsis of each NAME, after NAME and a colon
      --help  print this manual and exit 2

  Any option not listed here is refused.

Exit status: 0 a manual printed, or no NAME was given; 1 no NAME had a
manual; 2 an option refused, or --help.

Examples:
  help sort
  help -d cd test   # one line for each
",
    },
    Manual {
        name: "man",
        follows: "",
        text: r"Usage: man [SECTION] NAME...
Print the manual of each NAME, as 'help NAME' prints it.

A SECTION of digits only is read and ignored when a NAME follows it.

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 every manual printed; 1 no NAME, or an option refused;
16 a NAME with no manual.

Example:
  man sort
",
    },
];
