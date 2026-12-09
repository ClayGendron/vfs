//! The manuals of `help` and `man`, the two names that print manuals.

use super::{Manual, STUB};

pub(super) const STUBS: usize = 2;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "help",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "man",
        follows: "",
        text: STUB,
    },
];
