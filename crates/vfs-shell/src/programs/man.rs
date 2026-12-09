//! `man NAME...`: the manual of each NAME the line has, as `help NAME` prints it.
//!
//! A first operand of digits only, followed by a NAME, is a section and is ignored, so
//! `man 1 sort` prints `sort`'s manual. The messages and statuses are man-db's: a NAME with
//! no manual is 16, no NAME at all is 1.

use super::{CommandSpec, Parsed, Prog};
use crate::machine::Flow;
use crate::manuals;

/// The status when a NAME has no manual.
const NOT_FOUND: i32 = 16;

pub(super) const MAN: CommandSpec = CommandSpec {
    flags: "",
    valued: "",
    long: &[],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: true,
    status: 1,
};

pub async fn man(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let mut names: Vec<&str> = parsed.operands.iter().map(String::as_str).collect();
    if names.len() > 1 && names.first().is_some_and(|first| is_section(first)) {
        names.remove(0);
    }
    if names.is_empty() {
        prog.sh
            .error_text("What manual page do you want?\nFor example, try 'man man'.\n")
            .await?;
        return Ok(1);
    }
    let mut status = 0;
    for name in names {
        match manuals::manual_of(prog.sh, name) {
            Some(text) => prog.out(text.as_bytes()).await?,
            None => {
                prog.sh
                    .error_text(&format!("No manual entry for {name}\n"))
                    .await?;
                status = NOT_FOUND;
            }
        }
    }
    Ok(status)
}

/// A section number: digits only.
fn is_section(word: &str) -> bool {
    !word.is_empty() && word.bytes().all(|byte| byte.is_ascii_digit())
}
