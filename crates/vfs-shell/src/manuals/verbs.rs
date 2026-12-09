//! The manuals of the vfs host's verbs with no Unix name.

use super::{Manual, STUB};

pub(super) const STUBS: usize = 9;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: "edit",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "glob",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "grant",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "grants",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "mkedge",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "revoke",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "rmedge",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "search",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "traverse",
        follows: "",
        text: STUB,
    },
];
