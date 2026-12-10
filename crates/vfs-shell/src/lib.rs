//! A bash interpreter that does no IO.
//!
//! The crate is organized as a strict five-layer directed acyclic graph:
//!
//! - Layer 0 — [`syntax`] (pure bash parser and AST) and [`specs`] (option specs,
//!   GNU `getopt_long`, and option documentation tables).
//! - Layer 1 — [`manuals`] (manual lookup, formatting, and generated `Options:` / `Not served:`
//!   sections derived directly from [`specs`]).
//! - Layer 2 — [`machine`] (post-parse policy validation, shell state, expansion, builtins,
//!   redirections, pipelines, and the step/request state machine; knows nothing of any host
//!   and takes the library program runner as an injected hook).
//! - Layer 3 — [`programs`] (in-process UNIX utilities built over the machine's requests).
//! - Layer 4 — [`host`] (reference in-memory host [`host::MemoryHost`]).

pub mod host;
pub mod machine;
pub mod manuals;
pub mod programs;
pub mod specs;
pub mod syntax;

use std::rc::Rc;

impl machine::Machine {
    /// Parse `source` and make a machine wired to the crate's built-in [`programs`] library.
    pub fn new(
        source: &str,
        config: machine::Config,
    ) -> Result<machine::Machine, machine::StartError> {
        machine::Machine::with_library(source, config, Some(programs::run_boxed))
    }

    /// A machine over a line already parsed, wired to the crate's built-in [`programs`] library.
    pub fn from_script(
        script: Rc<syntax::ast::Script>,
        source: &str,
        config: machine::Config,
    ) -> Result<machine::Machine, machine::StartError> {
        machine::Machine::from_script_with_library(
            script,
            source,
            config,
            Some(programs::run_boxed),
        )
    }
}
