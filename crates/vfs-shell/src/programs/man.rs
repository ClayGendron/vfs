//! `man NAME...`: the manual of each NAME the line has, as `help NAME` prints it.
//!
//! A first operand of digits only, followed by a NAME, is a section and is ignored, so
//! `man 1 sort` prints `sort`'s manual. The messages and statuses are man-db's: a NAME with
//! no manual is 16, no NAME at all is 1.

use super::{Misuse, Prog, answer};
use crate::machine::Flow;
use crate::manuals;

/// The status when a NAME has no manual.
const NOT_FOUND: i32 = 16;

pub async fn man(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let mut names: Vec<&str> = Vec::new();
    let mut words = args.iter();
    while let Some(word) = words.next() {
        if word == "--" {
            names.extend(words.by_ref().map(String::as_str));
            break;
        }
        if let Some(asked) = answered(word) {
            return answer(prog, &asked).await;
        }
        if word.starts_with('-') && word != "-" {
            prog.err(&format!("option '{word}' is not supported"))
                .await?;
            return Ok(1);
        }
        names.push(word);
    }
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

/// `--help` or `--version`, whole or by a prefix of at least `--h` or `--v`.
fn answered(word: &str) -> Option<Misuse> {
    let asked = word.strip_prefix("--").filter(|rest| !rest.is_empty())?;
    if "help".starts_with(asked) {
        Some(Misuse::Help)
    } else if "version".starts_with(asked) {
        Some(Misuse::Version)
    } else {
        None
    }
}

/// A section number: digits only.
fn is_section(word: &str) -> bool {
    !word.is_empty() && word.bytes().all(|byte| byte.is_ascii_digit())
}
