//! The manuals of the library's programs that find and edit.

use super::{Manual, STUB};

pub(super) const STUBS: usize = 5;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "find",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "grep",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "rg",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "sed",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "xargs",
        follows: "",
        text: STUB,
    },
];
