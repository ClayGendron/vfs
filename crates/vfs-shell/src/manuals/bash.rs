//! The manuals of bash's builtins that the shell runs.

use super::{Manual, STUB};

pub(super) const STUBS: usize = 39;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: ":",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "[",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "break",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "builtin",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "caller",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "cd",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "command",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "continue",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "declare",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "dirs",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "echo",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "exit",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "export",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "false",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "getopts",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "hash",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "kill",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "let",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "local",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "mapfile",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "popd",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "printf",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "pushd",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "pwd",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "read",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "readarray",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "readonly",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "return",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "set",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "shift",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "shopt",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "test",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "times",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "true",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "type",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "typeset",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "umask",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "unset",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "wait",
        follows: "",
        text: STUB,
    },
];
