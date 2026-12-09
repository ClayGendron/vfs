//! The manuals of the library's programs that report on the shell and its host.

use super::{Manual, STUB};

pub(super) const STUBS: usize = 8;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "date",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "env",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "hostname",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "sleep",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "timeout",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "uname",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "which",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "whoami",
        follows: "",
        text: STUB,
    },
];
