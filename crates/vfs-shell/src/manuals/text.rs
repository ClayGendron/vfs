//! The manuals of the library's text programs.

use super::{Manual, STUB};

pub(super) const STUBS: usize = 14;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "basename",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "cat",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "cut",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "dirname",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "head",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "nl",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "printenv",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "seq",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "sort",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "tail",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "tee",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "tr",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "uniq",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "wc",
        follows: "",
        text: STUB,
    },
];
