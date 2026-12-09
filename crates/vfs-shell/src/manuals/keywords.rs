//! The manuals of the keywords that open a construct.

use super::{Manual, STUB};

pub(super) const STUBS: usize = 12;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "!",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "((",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "[[",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "case",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "for",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "function",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "if",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "select",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "time",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "until",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "while",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "{",
        follows: "",
        text: STUB,
    },
];
