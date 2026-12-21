//! The text programs: `cat`, `head`, `tail`, `wc`, `cut`, `sort`, `uniq`,
//! `tr` and `tee`, each a transform of its input that prints what GNU
//! coreutils prints.

use std::cmp::Ordering;

use super::{
    ARGUMENT_STATUS, Misuse, OptKey, Parsed, Prog, argument, describe, getopt, misuse, usage,
};
use crate::machine::{EntryKind, Flow, HostError};
use crate::specs::{HEAD, TAIL};

/// The operands, or standard input when there are none.
fn operands_or_stdin(operands: Vec<String>) -> Vec<String> {
    if operands.is_empty() {
        vec!["-".to_owned()]
    } else {
        operands
    }
}

/// Read one operand; a directory is an error, as reading one is.
async fn read_operand(prog: &mut Prog<'_>, name: &str) -> Result<Result<Vec<u8>, HostError>, Flow> {
    if name != "-"
        && !name.starts_with("/dev/")
        && let Ok(Some((EntryKind::Directory, _, _))) = prog.stat(name).await?
    {
        return Ok(Err(HostError::IsADirectory));
    }
    prog.file(name).await
}

/// Lines of `bytes`, each with its newline if it had one.
fn lines(bytes: &[u8]) -> Vec<&[u8]> {
    bytes.split_inclusive(|b| *b == b'\n').collect()
}

fn strip_newline(line: &[u8]) -> &[u8] {
    line.strip_suffix(b"\n").unwrap_or(line)
}

mod columns;
mod lines;
mod sort;

pub use columns::{cut, tr, uniq};
pub use lines::{cat, head, tail, tee, wc};
pub use sort::sort;
