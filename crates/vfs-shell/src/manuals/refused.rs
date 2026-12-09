//! The manuals of the words this shell refuses, each saying why and what to type instead.

use super::{Manual, STUB};

pub(super) const STUBS: usize = 22;
pub(super) const FORMS_RUN: usize = 0;

pub(super) const MANUALS: &[Manual] = &[
    Manual {
        name: ".",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "alias",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "bg",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "bind",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "compgen",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "complete",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "compopt",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "coproc",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "disown",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "enable",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "eval",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "exec",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "fc",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "fg",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "history",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "jobs",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "logout",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "source",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "suspend",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "trap",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "ulimit",
        follows: "",
        text: STUB,
    },
    Manual {
        name: "unalias",
        follows: "",
        text: STUB,
    },
];
