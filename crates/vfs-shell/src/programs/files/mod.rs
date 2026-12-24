//! The file programs: `ls`, `find`, `cp`, `mv`, `rm`, `mkdir`, `rmdir` and `touch`,
//! written against the machine's own requests, so any host that answers
//! them serves these programs unchanged.

use std::collections::BTreeMap;

use super::modes::{Mode, effect};
use super::{ARGUMENT_STATUS, Misuse, OptKey, Parsed, Prog, answer, argument, describe, usage};
use crate::machine::{Entry, EntryKind, Flow, HostError, Reply, Request};

async fn list(prog: &mut Prog<'_>, path: &str) -> Result<Result<Vec<Entry>, HostError>, Flow> {
    let absolute = prog.abs(path);
    prog.list_all(&absolute).await
}

fn join(base: &str, name: &str) -> String {
    if base.ends_with('/') {
        format!("{base}{name}")
    } else {
        format!("{base}/{name}")
    }
}

fn basename(path: &str) -> &str {
    path.trim_end_matches('/')
        .rsplit('/')
        .next()
        .unwrap_or(path)
}

/// The kind and size of what stands at `path`: `None` where nothing stands, and the host's error
/// where it could not look, which is never read as absence.
async fn lookup(
    prog: &mut Prog<'_>,
    path: &str,
) -> Result<Result<Option<(EntryKind, u64)>, HostError>, Flow> {
    let absolute = prog.abs(path);
    Ok(match prog.stat_raw(&absolute).await? {
        Reply::Stat { kind, size, .. } => Ok(Some((kind, size))),
        Reply::Error(HostError::NotFound) => Ok(None),
        Reply::Error(error) => Err(error),
        _ => Ok(None),
    })
}

async fn done_or(prog: &mut Prog<'_>, request: Request) -> Result<Result<(), HostError>, Flow> {
    Ok(match prog.request(request).await? {
        Reply::Error(error) => Err(error),
        _ => Ok(()),
    })
}

// ---------------------------------------------------------------------------
// ls
// ---------------------------------------------------------------------------

/// The words `--classify` and `--color` take.
const WHEN: &[&[&str]] = &[
    &["always", "yes", "force"],
    &["never", "no", "none"],
    &["auto", "tty", "if-tty"],
];

pub async fn ls(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let mut operands = parsed.operands;
    let (mut all, mut almost, mut recursive, mut directory, mut reverse, mut classify, mut slash) =
        (false, false, false, false, false, false, false);
    let mut long = false;
    for (key, value) in &parsed.options {
        let value = value.as_deref().unwrap_or("");
        // A captured listing is no terminal, so `auto` marks nothing, as GNU's does.
        let when = match (key, value) {
            (OptKey::Short('F') | OptKey::Long("color"), "") => Ok("always"),
            (OptKey::Short('F'), _) => argument("classify", value, WHEN),
            (OptKey::Long("color"), _) => argument("color", value, WHEN),
            _ => Ok("always"),
        };
        let when = match when {
            Ok(word) => word,
            Err(error) => return usage(prog, &error.text(), ARGUMENT_STATUS).await,
        };
        match key {
            OptKey::Short('a') => all = true,
            OptKey::Short('A') => almost = true,
            OptKey::Short('R') => recursive = true,
            OptKey::Short('d') => directory = true,
            OptKey::Short('r') => reverse = true,
            OptKey::Short('F') => classify = when == "always",
            OptKey::Short('p') => slash = true,
            OptKey::Short('l') => long = true,
            _ => {}
        }
    }
    if operands.is_empty() {
        operands.push(".".to_owned());
    }
    let mut status = 0;
    let mut files = Vec::new();
    let mut dirs = Vec::new();
    for operand in &operands {
        match prog.stat_mode(operand).await? {
            Ok(None) => {
                prog.err(&format!(
                    "cannot access '{}': {}",
                    operand,
                    describe(HostError::NotFound)
                ))
                .await?;
                status = 2;
            }
            Err(error) => {
                prog.err(&format!("cannot access '{}': {}", operand, describe(error)))
                    .await?;
                status = 2;
            }
            Ok(Some((mode, _))) if mode.kind == EntryKind::Directory && !directory => {
                dirs.push((operand.clone(), mode));
            }
            Ok(Some((mode, _))) => files.push((operand.clone(), mode)),
        }
    }
    let decorate = |name: &str, mode: Mode| -> String {
        let shown = match mode.kind {
            EntryKind::Directory if classify || slash => format!("{name}/"),
            EntryKind::File if classify && mode.executable => format!("{name}*"),
            _ => name.to_owned(),
        };
        if long {
            let (letters, kind) = (mode.letters(), kind_word(mode.kind));
            format!("{letters} {kind:<width$} {shown}", width = KIND_WIDTH)
        } else {
            shown
        }
    };
    let mut out = String::new();
    files.sort_by(|a, b| a.0.cmp(&b.0));
    if reverse {
        files.reverse();
    }
    for (name, mode) in &files {
        out.push_str(&decorate(name, *mode));
        out.push('\n');
    }
    dirs.sort_by(|a, b| a.0.cmp(&b.0));
    if reverse {
        dirs.reverse();
    }
    let headers = recursive || operands.len() > 1;
    let mut first = files.is_empty();
    let mut wrote = !out.is_empty();
    let mut queue: Vec<(String, Mode)> = dirs;
    while !queue.is_empty() {
        let (dir, here) = queue.remove(0);
        let absolute = prog.abs(&dir);
        // `.` and `..` are printed at their byte place among the names, which may come before them.
        let mut dots: Vec<(&str, Mode)> = if all {
            vec![
                (".", here),
                ("..", parent_mode(prog, &absolute, here, long).await?),
            ]
        } else {
            Vec::new()
        };
        let mut held = Vec::new();
        let mut held_bytes = 0usize;
        let mut subdirs = Vec::new();
        let mut after = None;
        let mut opened = false;
        loop {
            // Each page after the first is asked only when the reader asks for more.
            prog.out(out.as_bytes()).await?;
            out.clear();
            if wrote {
                prog.stdout_wanted().await?;
            }
            let (entries, next) = match prog.list_page(&absolute, after.take()).await? {
                Ok(page) => page,
                Err(error) => {
                    let what = if opened {
                        "reading directory"
                    } else {
                        "cannot open directory"
                    };
                    prog.err(&format!("{what} '{dir}': {}", describe(error)))
                        .await?;
                    status = 2;
                    break;
                }
            };
            if !opened {
                opened = true;
                if headers {
                    if !first {
                        out.push('\n');
                    }
                    out.push_str(&format!("{dir}:\n"));
                }
                first = false;
            }
            for entry in entries {
                if !(all || almost || !entry.name.starts_with('.')) {
                    continue;
                }
                let mode = Mode::of_entry(&entry);
                if recursive && entry.kind == EntryKind::Directory {
                    subdirs.push((join(&dir, &entry.name), mode));
                }
                if reverse {
                    held_bytes = held_bytes
                        .saturating_add(entry.name.len())
                        .saturating_add(std::mem::size_of::<(String, Mode)>());
                    prog.fits(held_bytes)?;
                    held.push((entry.name, mode));
                    continue;
                }
                while let Some((dot, dot_mode)) =
                    dots.first().filter(|(dot, _)| *dot < entry.name.as_str())
                {
                    out.push_str(&decorate(dot, *dot_mode));
                    out.push('\n');
                    dots.remove(0);
                }
                out.push_str(&decorate(&entry.name, mode));
                out.push('\n');
            }
            wrote = wrote || !out.is_empty();
            match next {
                Some(next) => after = Some(next),
                None => break,
            }
        }
        if !opened {
            continue;
        }
        // A reversed listing begins with its last name, so it holds the whole directory first.
        held.extend(dots.drain(..).map(|(dot, mode)| (dot.to_owned(), mode)));
        held.sort_by(|a, b| a.0.cmp(&b.0));
        if reverse {
            held.reverse();
        }
        for (name, mode) in &held {
            out.push_str(&decorate(name, *mode));
            out.push('\n');
        }
        wrote = wrote || !out.is_empty();
        if reverse {
            subdirs.reverse();
        }
        for (offset, subdir) in subdirs.into_iter().enumerate() {
            queue.insert(offset, subdir);
        }
    }
    prog.out(out.as_bytes()).await?;
    Ok(status)
}

/// The mode `ls` shows for `..` of the directory at `absolute`, whose own mode is `here`. Only a
/// long listing shows it, so only a long listing asks for the parent; the root is its own parent.
async fn parent_mode(
    prog: &mut Prog<'_>,
    absolute: &str,
    here: Mode,
    long: bool,
) -> Result<Mode, Flow> {
    let unshown = Mode {
        kind: EntryKind::Directory,
        executable: false,
        readable: false,
        writable: false,
    };
    if !long {
        return Ok(unshown);
    }
    let parent = match absolute.rsplit_once('/') {
        None => return Ok(here),
        Some(("", "")) => return Ok(here),
        Some(("", _)) => "/",
        Some((parent, _)) => parent,
    };
    Ok(prog
        .stat_mode(parent)
        .await?
        .ok()
        .flatten()
        .map_or(unshown, |(mode, _)| mode))
}

/// The width of `ls -l`'s kind column: the longer of its two words.
const KIND_WIDTH: usize = 9;

/// The word `ls -l` prints for a kind: the kind the host's `ls` rows carry.
fn kind_word(kind: EntryKind) -> &'static str {
    match kind {
        EntryKind::Directory => "directory",
        EntryKind::File => "file",
    }
}

mod find;
mod manage;

pub use find::{FindHostParse, FindHostTest, find, parse_find_host};
pub use manage::{cp, mkdir, mv, rm, rmdir, touch};
