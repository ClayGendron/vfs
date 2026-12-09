//! The manuals of the library's file programs.

use super::{Manual, STUB};

pub(super) const STUBS: usize = 10;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "chmod",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "cp",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "file",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "ls",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "mkdir",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "mv",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "rm",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "stat",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "touch",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "tree",
        follows: "",
        text: STUB,
    },
];
