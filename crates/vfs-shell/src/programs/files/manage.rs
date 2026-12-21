//! File management library programs: `cp`, `mv`, `rm`, `mkdir`, `rmdir`, `touch`, `chmod`, `tee`, `basename`, `dirname`, `realpath`, and `readlink`.

use super::*;

// ---------------------------------------------------------------------------
// cp and mv
// ---------------------------------------------------------------------------

/// The words `--update` takes; `all` and `older` copy as a plain `cp` does here.
const UPDATE: &[&[&str]] = &[&["all"], &["none"], &["none-fail"], &["older"]];

async fn copy_or_move(prog: &mut Prog<'_>, parsed: Parsed, moving: bool) -> Result<i32, Flow> {
    let operands = parsed.operands;
    let mut recursive = false;
    let mut no_clobber = false;
    let mut interactive = false;
    let mut refuse_existing = false;
    let mut verbose = false;
    let mut target_dir: Option<String> = None;
    for (key, value) in parsed.options {
        let value = value.unwrap_or_default();
        match key {
            OptKey::Short('r' | 'R' | 'a') => recursive = true,
            OptKey::Short('n') => (no_clobber, interactive) = (true, false),
            OptKey::Short('i') => (no_clobber, interactive) = (false, true),
            OptKey::Short('f') if moving => (no_clobber, interactive) = (false, false),
            OptKey::Short('v') => verbose = true,
            OptKey::Short('t') => target_dir = Some(value),
            OptKey::Short('u') if !value.is_empty() => match argument("update", &value, UPDATE) {
                Ok("none") => no_clobber = true,
                Ok("none-fail") => (no_clobber, refuse_existing) = (true, true),
                Ok(_) => {}
                Err(error) => return usage(prog, &error.text(), ARGUMENT_STATUS).await,
            },
            _ => {}
        }
    }
    let (sources, destination) = match target_dir {
        Some(dir) => {
            // An empty name is no directory; resolved, it would name the working directory.
            let reason = if dir.is_empty() {
                Some(HostError::NotFound)
            } else {
                match lookup(prog, &dir).await? {
                    Ok(Some((EntryKind::Directory, _))) => None,
                    Ok(Some(_)) => Some(HostError::NotADirectory),
                    Ok(None) => Some(HostError::NotFound),
                    Err(error) => Some(error),
                }
            };
            if let Some(reason) = reason {
                prog.err(&format!("target directory '{dir}': {}", describe(reason)))
                    .await?;
                return Ok(1);
            }
            (operands.clone(), dir)
        }
        None => {
            if operands.is_empty() {
                prog.err("missing file operand").await?;
                let name = prog.name.clone();
                prog.err_raw(&format!("Try '{name} --help' for more information.\n"))
                    .await?;
                return Ok(1);
            }
            if operands.len() == 1 {
                let only = operands.first().cloned().unwrap_or_default();
                prog.err(&format!("missing destination file operand after '{only}'"))
                    .await?;
                let name = prog.name.clone();
                prog.err_raw(&format!("Try '{name} --help' for more information.\n"))
                    .await?;
                return Ok(1);
            }
            let mut sources = operands.clone();
            let destination = sources.pop().unwrap_or_default();
            (sources, destination)
        }
    };
    // An empty destination names no file; resolved, it would name the working directory.
    let destination_kind = if destination.is_empty() {
        None
    } else {
        match lookup(prog, &destination).await? {
            Ok(found) => found.map(|(kind, _)| kind),
            Err(error) => {
                prog.err(&format!("cannot stat '{destination}': {}", describe(error)))
                    .await?;
                return Ok(1);
            }
        }
    };
    let into_dir = destination_kind == Some(EntryKind::Directory);
    // A name ending in `/` names a directory, so a file there is not looked through.
    if destination.ends_with('/') && destination_kind == Some(EntryKind::File) {
        let reason = describe(HostError::NotADirectory);
        prog.err(&format!("cannot stat '{destination}': {reason}"))
            .await?;
        return Ok(1);
    }
    if sources.len() > 1 && !into_dir {
        let message = match destination_kind {
            None => format!("target '{destination}': No such file or directory"),
            Some(_) => format!(
                "target '{destination}': {}",
                describe(HostError::NotADirectory)
            ),
        };
        prog.err(&message).await?;
        return Ok(1);
    }
    let mut status = 0;
    for source in sources {
        let target = if into_dir {
            join(&destination, basename(&source))
        } else {
            destination.clone()
        };
        if moving && (dot_or_dot_dot(&source).is_some() || prog.abs(&source) == "/") {
            prog.err(&format!(
                "cannot move '{source}' to '{target}': {}",
                describe(HostError::Busy)
            ))
            .await?;
            status = 1;
            continue;
        }
        let found = if source.is_empty() {
            Ok(None)
        } else {
            prog.stat(&source).await?
        };
        let (kind, _, _) = match found {
            Ok(Some(entry)) => entry,
            Ok(None) => {
                prog.err(&format!(
                    "cannot stat '{}': {}",
                    source,
                    describe(HostError::NotFound)
                ))
                .await?;
                status = 1;
                continue;
            }
            Err(error) => {
                prog.err(&format!("cannot stat '{}': {}", source, describe(error)))
                    .await?;
                status = 1;
                continue;
            }
        };
        if kind == EntryKind::Directory && !moving && !recursive {
            prog.err(&format!("-r not specified; omitting directory '{source}'"))
                .await?;
            status = 1;
            continue;
        }
        let occupant = if target.is_empty() {
            None
        } else {
            match lookup(prog, &target).await? {
                Ok(found) => found.map(|(kind, _)| kind),
                Err(error) => {
                    prog.err(&format!("cannot stat '{target}': {}", describe(error)))
                        .await?;
                    status = 1;
                    continue;
                }
            }
        };
        // `-n` passes over an occupant quietly, save a directory over a file under `cp`.
        let dir_over_file =
            !moving && kind == EntryKind::Directory && occupant == Some(EntryKind::File);
        let quiet = no_clobber && !dir_over_file;
        if quiet && (occupant.is_some() || (moving && target.is_empty())) {
            if refuse_existing {
                prog.err(&format!("not replacing '{target}'")).await?;
                status = 1;
            }
            continue;
        }
        if target.ends_with('/') && occupant.is_none() && kind == EntryKind::File {
            let reason = describe(HostError::NotADirectory);
            let message = if moving {
                format!("cannot move '{source}' to '{target}': {reason}")
            } else {
                format!("cannot create regular file '{target}': {reason}")
            };
            prog.err(&message).await?;
            status = 1;
            continue;
        }
        let refused = match occupant {
            Some(occupant) => clash(prog, &source, kind, &target, occupant, moving).await?,
            None => None,
        };
        let refused = match refused {
            Some(message) => Some(message),
            None => refused_target(prog, &source, kind, &target, moving),
        };
        if let Some(message) = refused {
            prog.err(&message).await?;
            status = 1;
            continue;
        }
        let (from, to) = (prog.abs(&source), prog.abs(&target));
        if from == to {
            prog.err(&format!("'{source}' and '{target}' are the same file"))
                .await?;
            status = 1;
            continue;
        }
        if interactive && !moving && occupant == Some(EntryKind::Directory) {
            if !merge(prog, source, target).await? {
                status = 1;
            }
            continue;
        }
        if interactive && occupant.is_some() {
            let question = format!("{}: overwrite '{target}'? ", prog.name);
            if !confirm(prog, &question).await? {
                status = 1;
                continue;
            }
        }
        // A replacement was accepted only of a file seen at the target; any other occupant is refused.
        let replace = kind == EntryKind::File && occupant == Some(EntryKind::File);
        let request = if moving {
            Request::Move { from, to, replace }
        } else {
            Request::Copy {
                from,
                to,
                recursive: kind == EntryKind::Directory,
                replace,
            }
        };
        match done_or(prog, request).await? {
            Ok(()) => {
                if verbose {
                    let line = if moving {
                        format!("renamed '{source}' -> '{target}'\n")
                    } else {
                        format!("'{source}' -> '{target}'\n")
                    };
                    prog.out(line.as_bytes()).await?;
                }
            }
            Err(error) => {
                let verb = if moving {
                    "cannot move"
                } else {
                    "cannot create regular file"
                };
                let message = if moving {
                    format!("{verb} '{}' to '{}': {}", source, target, describe(error))
                } else {
                    format!("{verb} '{}': {}", target, describe(error))
                };
                prog.err(&message).await?;
                status = 1;
            }
        }
    }
    Ok(status)
}

/// GNU's words for a target no transfer may reach whatever stands there: an empty name, which
/// would resolve to the working directory, and a directory's own subtree.
fn refused_target(
    prog: &Prog<'_>,
    source: &str,
    kind: EntryKind,
    target: &str,
    moving: bool,
) -> Option<String> {
    let directory = kind == EntryKind::Directory;
    if target.is_empty() {
        let busy = describe(HostError::Busy);
        let missing = describe(HostError::NotFound);
        return Some(match (moving, directory) {
            (true, true) => format!("cannot move '{source}' to '': {busy}"),
            (true, false) => format!("cannot overwrite directory '' with non-directory '{source}'"),
            (false, true) => format!("cannot create directory '': {missing}"),
            (false, false) => format!("cannot create regular file '': {missing}"),
        });
    }
    let (from, to) = (prog.abs(source), prog.abs(target));
    let inside = format!("{}/", from.trim_end_matches('/'));
    if !directory || from == to || !to.starts_with(&inside) {
        return None;
    }
    Some(if moving {
        format!("cannot move '{source}' to a subdirectory of itself, '{target}'")
    } else {
        format!("cannot copy a directory, '{source}', into itself, '{target}'")
    })
}

/// GNU's words for a target whose occupant this transfer may not replace: a directory and a
/// file never replace one another, and a moved directory replaces only an empty one.
async fn clash(
    prog: &mut Prog<'_>,
    source: &str,
    kind: EntryKind,
    target: &str,
    occupant: EntryKind,
    moving: bool,
) -> Result<Option<String>, Flow> {
    Ok(match (kind, occupant) {
        (EntryKind::Directory, EntryKind::File) => Some(format!(
            "cannot overwrite non-directory '{target}' with directory '{source}'"
        )),
        (EntryKind::File, EntryKind::Directory) => Some(format!(
            "cannot overwrite directory '{target}' with non-directory '{source}'"
        )),
        (EntryKind::Directory, EntryKind::Directory) if moving => {
            let absolute = prog.abs(target);
            match prog.list_page(&absolute, None).await? {
                Ok((entries, _)) if entries.is_empty() => None,
                Ok(_) => Some(HostError::NotEmpty),
                Err(error) => Some(error),
            }
            .map(|reason| format!("cannot overwrite '{target}': {}", describe(reason)))
        }
        _ => None,
    })
}

/// `cp -ri` onto a directory that exists: copy each entry into it, asking before a file that
/// exists there is replaced, as GNU cp merges. False when any entry was kept or failed.
fn merge<'a, 's: 'a>(
    prog: &'a mut Prog<'s>,
    source: String,
    target: String,
) -> crate::machine::io::Task<'a, Result<bool, Flow>> {
    Box::pin(async move {
        let entries = match list(prog, &source).await? {
            Ok(entries) => entries,
            Err(error) => {
                prog.err(&format!("cannot access '{source}': {}", describe(error)))
                    .await?;
                return Ok(false);
            }
        };
        let mut whole = true;
        for entry in entries {
            let (from, to) = (join(&source, &entry.name), join(&target, &entry.name));
            let occupant = match lookup(prog, &to).await? {
                Ok(found) => found.map(|(kind, _)| kind),
                Err(error) => {
                    prog.err(&format!("cannot stat '{to}': {}", describe(error)))
                        .await?;
                    whole = false;
                    continue;
                }
            };
            let refused = match occupant {
                Some(occupant) => clash(prog, &from, entry.kind, &to, occupant, false).await?,
                None => None,
            };
            if let Some(message) = refused {
                prog.err(&message).await?;
                whole = false;
                continue;
            }
            match (entry.kind, occupant) {
                (EntryKind::Directory, Some(_)) => whole &= merge(prog, from, to).await?,
                (_, Some(_)) if !confirm(prog, &format!("cp: overwrite '{to}'? ")).await? => {
                    whole = false;
                }
                _ => {
                    let request = Request::Copy {
                        from: prog.abs(&from),
                        to: prog.abs(&to),
                        recursive: entry.kind == EntryKind::Directory,
                        replace: occupant.is_some(),
                    };
                    if let Err(error) = done_or(prog, request).await? {
                        prog.err(&format!(
                            "cannot create regular file '{to}': {}",
                            describe(error)
                        ))
                        .await?;
                        whole = false;
                    }
                }
            }
        }
        Ok(whole)
    })
}

pub async fn cp(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    copy_or_move(prog, parsed, false).await
}

pub async fn mv(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    copy_or_move(prog, parsed, true).await
}

// ---------------------------------------------------------------------------
// rm, mkdir, touch
// ---------------------------------------------------------------------------

/// When `rm` asks before it removes: never, before each entry (`-i`), or once (`-I`).
#[derive(Clone, Copy, PartialEq, Eq)]
enum Ask {
    Never,
    Always,
    Once,
}

/// What an interactive walk did with one entry and what lies beneath it.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Walked {
    Removed,
    /// Kept because a question about it was declined.
    Kept,
    /// Kept because descent into it, or into a directory beneath it, was declined: GNU rm asks
    /// about no directory above it.
    Skipped,
    Failed,
}

pub async fn rm(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let operands = parsed.operands;
    let (mut force, mut recursive, mut verbose, mut empty_dirs) = (false, false, false, false);
    let mut ask = Ask::Never;
    for (key, value) in parsed.options {
        let value = value.unwrap_or_default();
        match key {
            OptKey::Short('f') => (force, ask) = (true, Ask::Never),
            OptKey::Short('r' | 'R') => recursive = true,
            OptKey::Short('v') => verbose = true,
            OptKey::Short('d') => empty_dirs = true,
            OptKey::Short('i') => (force, ask) = (false, Ask::Always),
            OptKey::Short('I') => (force, ask) = (false, Ask::Once),
            _ => match value.as_str() {
                "" | "always" | "yes" => (force, ask) = (false, Ask::Always),
                "once" => (force, ask) = (false, Ask::Once),
                "never" | "no" | "none" => ask = Ask::Never,
                _ => {
                    let message = format!("invalid argument '{value}' for '--interactive'");
                    return usage(prog, &message, 1).await;
                }
            },
        }
    }
    if operands.is_empty() {
        if force {
            return Ok(0);
        }
        prog.err("missing operand").await?;
        prog.err_raw("Try 'rm --help' for more information.\n")
            .await?;
        return Ok(1);
    }
    if ask == Ask::Once && (recursive || operands.len() > 3) {
        let count = operands.len();
        let plural = if count == 1 { "" } else { "s" };
        let how = if recursive { " recursively" } else { "" };
        if !confirm(prog, &format!("rm: remove {count} argument{plural}{how}? ")).await? {
            return Ok(0);
        }
    }
    let mut status = 0;
    for operand in operands {
        // An empty operand names no file; resolved, it would name the working directory.
        if operand.is_empty() {
            if !force {
                prog.err("cannot remove '': No such file or directory")
                    .await?;
                status = 1;
            }
            continue;
        }
        if let Some(shown) = dot_or_dot_dot(&operand) {
            prog.err(&format!(
                "refusing to remove '.' or '..' directory: skipping '{shown}'"
            ))
            .await?;
            status = 1;
            continue;
        }
        if recursive && prog.abs(&operand) == "/" {
            let shown = if operand == "//" {
                "'//' (same as '/')".to_owned()
            } else if operand.bytes().all(|byte| byte == b'/') {
                "'/'".to_owned()
            } else {
                format!("'{operand}' (same as '/')")
            };
            prog.err(&format!(
                "it is dangerous to operate recursively on {shown}"
            ))
            .await?;
            prog.err("use --no-preserve-root to override this failsafe")
                .await?;
            status = 1;
            continue;
        }
        let (kind, size) = match lookup(prog, &operand).await? {
            Ok(Some(found)) => found,
            Ok(None) => {
                if !force {
                    prog.err(&format!(
                        "cannot remove '{}': {}",
                        operand,
                        describe(HostError::NotFound)
                    ))
                    .await?;
                    status = 1;
                }
                continue;
            }
            Err(error) => {
                prog.err(&format!("cannot remove '{}': {}", operand, describe(error)))
                    .await?;
                status = 1;
                continue;
            }
        };
        if kind == EntryKind::Directory && recursive && ask == Ask::Always {
            if walk(prog, operand, verbose).await? == Walked::Failed {
                status = 1;
            }
            continue;
        }
        if kind == EntryKind::Directory && !recursive {
            let empty = matches!(list(prog, &operand).await?, Ok(entries) if entries.is_empty());
            if !(empty_dirs && empty) {
                prog.err(&format!("cannot remove '{operand}': Is a directory"))
                    .await?;
                status = 1;
                continue;
            }
        }
        if ask == Ask::Always && !confirm(prog, &prompt(&operand, kind, size)).await? {
            continue;
        }
        if remove(prog, &operand, kind, recursive, verbose).await? == Walked::Failed {
            status = 1;
        }
    }
    Ok(status)
}

/// The operand as GNU rm names it when its last component is `.` or `..`: trailing slashes
/// cut to one. `None` for any other operand.
fn dot_or_dot_dot(operand: &str) -> Option<String> {
    let trimmed = operand.trim_end_matches('/');
    let last = trimmed.rsplit('/').next().unwrap_or(trimmed);
    if trimmed.is_empty() || (last != "." && last != "..") {
        return None;
    }
    Some(if trimmed.len() == operand.len() {
        operand.to_owned()
    } else {
        format!("{trimmed}/")
    })
}

/// The question `rm -i` asks before it removes one entry.
fn prompt(shown: &str, kind: EntryKind, size: u64) -> String {
    match kind {
        EntryKind::Directory => format!("rm: remove directory '{shown}'? "),
        EntryKind::File if size == 0 => format!("rm: remove regular empty file '{shown}'? "),
        EntryKind::File => format!("rm: remove regular file '{shown}'? "),
    }
}

/// Ask on standard error and read one line of standard input: yes when it begins with `y`.
async fn confirm(prog: &mut Prog<'_>, question: &str) -> Result<bool, Flow> {
    prog.err_raw(question).await?;
    let answer = prog.read_answer().await?;
    Ok(answer.is_some_and(|line| matches!(line.first(), Some(b'y' | b'Y'))))
}

/// Remove one entry, reporting it under `-v` and its failure on standard error.
async fn remove(
    prog: &mut Prog<'_>,
    shown: &str,
    kind: EntryKind,
    recursive: bool,
    verbose: bool,
) -> Result<Walked, Flow> {
    let path = prog.abs(shown);
    match done_or(prog, Request::Remove { path, recursive }).await? {
        Ok(()) => {
            if verbose {
                let line = if kind == EntryKind::Directory {
                    format!("removed directory '{shown}'\n")
                } else {
                    format!("removed '{shown}'\n")
                };
                prog.out(line.as_bytes()).await?;
            }
            Ok(Walked::Removed)
        }
        Err(error) => {
            prog.err(&format!("cannot remove '{}': {}", shown, describe(error)))
                .await?;
            Ok(Walked::Failed)
        }
    }
}

/// `rm -ri` on one directory: ask to descend, ask for each entry beneath it, then ask for the
/// directory itself, removing each entry alone so a kept child keeps its parent. A directory
/// with a child that failed, or one it was not let descend into, is not asked about, as GNU rm
/// skips it.
fn walk<'a, 's: 'a>(
    prog: &'a mut Prog<'s>,
    shown: String,
    verbose: bool,
) -> crate::machine::io::Task<'a, Result<Walked, Flow>> {
    Box::pin(async move {
        let entries = match list(prog, &shown).await? {
            Ok(entries) => entries,
            Err(error) => {
                prog.err(&format!("cannot remove '{}': {}", shown, describe(error)))
                    .await?;
                return Ok(Walked::Failed);
            }
        };
        if !entries.is_empty() {
            if !confirm(prog, &format!("rm: descend into directory '{shown}'? ")).await? {
                return Ok(Walked::Skipped);
            }
            let (mut failed, mut skipped) = (false, false);
            for entry in entries {
                let child = join(&shown, &entry.name);
                let walked = match entry.kind {
                    EntryKind::Directory => walk(prog, child, verbose).await?,
                    EntryKind::File => match lookup(prog, &child).await? {
                        Ok(found) => {
                            let size = found.map_or(0, |(_, size)| size);
                            if confirm(prog, &prompt(&child, EntryKind::File, size)).await? {
                                remove(prog, &child, EntryKind::File, false, verbose).await?
                            } else {
                                Walked::Kept
                            }
                        }
                        Err(error) => {
                            prog.err(&format!("cannot remove '{}': {}", child, describe(error)))
                                .await?;
                            Walked::Failed
                        }
                    },
                };
                failed |= walked == Walked::Failed;
                skipped |= walked == Walked::Skipped;
            }
            if failed {
                return Ok(Walked::Failed);
            }
            if skipped {
                return Ok(Walked::Skipped);
            }
        }
        if !confirm(prog, &prompt(&shown, EntryKind::Directory, 0)).await? {
            return Ok(Walked::Kept);
        }
        remove(prog, &shown, EntryKind::Directory, false, verbose).await
    })
}

pub async fn mkdir(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    // The mode is checked as `chmod` reads it and not applied: a directory here keeps none.
    if let Some((_, Some(mode))) = parsed.options.iter().find(|(key, mode)| {
        *key == OptKey::Short('m') && mode.as_deref().is_some_and(|m| effect(m).is_none())
    }) {
        prog.err(&format!("invalid mode \u{2018}{mode}\u{2019}"))
            .await?;
        return Ok(1);
    }
    let parents = parsed.has_short('p');
    let verbose = parsed.has_short('v');
    let operands = parsed.operands;
    if operands.is_empty() {
        prog.err("missing operand").await?;
        prog.err_raw("Try 'mkdir --help' for more information.\n")
            .await?;
        return Ok(1);
    }
    let mut status = 0;
    for operand in operands {
        let path = prog.abs(&operand);
        match done_or(prog, Request::Mkdir { path, parents }).await? {
            Ok(()) => {
                if verbose {
                    prog.out(format!("mkdir: created directory '{operand}'\n").as_bytes())
                        .await?;
                }
            }
            Err(error) => {
                // GNU names the ancestor that is a file, where `-p` meets one.
                let shown = match error {
                    HostError::NotADirectory if parents => file_ancestor(prog, &operand)
                        .await?
                        .unwrap_or_else(|| operand.clone()),
                    _ => operand.clone(),
                };
                prog.err(&format!(
                    "cannot create directory ‘{}’: {}",
                    shown,
                    describe(error)
                ))
                .await?;
                status = 1;
            }
        }
    }
    Ok(status)
}

/// The first ancestor of `operand`, as written, that is a file.
async fn file_ancestor(prog: &mut Prog<'_>, operand: &str) -> Result<Option<String>, Flow> {
    for (index, _) in operand.match_indices('/') {
        let prefix = operand.get(..index).unwrap_or_default();
        if prefix.is_empty() {
            continue;
        }
        if let Ok(Some((EntryKind::File, _))) = lookup(prog, prefix).await? {
            return Ok(Some(prefix.to_owned()));
        }
    }
    Ok(None)
}

/// GNU `rmdir`: remove each empty directory, and under `-p` each ancestor named in turn.
pub async fn rmdir(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let parents = parsed.has_short('p');
    let verbose = parsed.has_short('v');
    let ignore = parsed.has_long("ignore-fail-on-non-empty");
    let operands = parsed.operands;
    if operands.is_empty() {
        return usage(prog, "missing operand", 1).await;
    }
    let mut status = 0;
    for operand in operands {
        let mut shown = operand.trim_end_matches('/').to_owned();
        if shown.is_empty() {
            shown = operand.clone();
        }
        let mut first = true;
        loop {
            let named = if first {
                operand.as_str()
            } else {
                shown.as_str()
            };
            if verbose {
                prog.out(format!("rmdir: removing directory, '{named}'\n").as_bytes())
                    .await?;
            }
            match remove_empty(prog, &shown).await? {
                Ok(()) => {}
                Err(HostError::NotEmpty) if ignore => break,
                Err(error) => {
                    let what = if first { "" } else { "directory " };
                    prog.err(&format!(
                        "failed to remove {what}'{named}': {}",
                        describe(error)
                    ))
                    .await?;
                    status = 1;
                    break;
                }
            }
            first = false;
            // `-p` removes `a/b/c`, then `a/b`, then `a`, as GNU cuts the last name each time.
            match shown.rfind('/') {
                Some(at) if parents && at > 0 => {
                    shown.truncate(at);
                    let kept = shown.trim_end_matches('/').len().max(1);
                    shown.truncate(kept);
                }
                // An absolute operand's last parent is the root, which GNU also tries.
                Some(0) if parents && shown.len() > 1 => shown.truncate(1),
                _ => break,
            }
        }
    }
    Ok(status)
}

/// Remove `path` when it is an empty directory, learned from one page of its listing.
async fn remove_empty(prog: &mut Prog<'_>, path: &str) -> Result<Result<(), HostError>, Flow> {
    // GNU's rmdir is refused `.` as invalid, and `..`, which holds the working directory, as full.
    match path.rsplit('/').next().unwrap_or(path) {
        "." => return Ok(Err(HostError::Invalid)),
        ".." => return Ok(Err(HostError::NotEmpty)),
        _ => {}
    }
    let absolute = prog.abs(path);
    if absolute == "/" {
        return Ok(Err(HostError::Busy));
    }
    match lookup(prog, path).await? {
        Err(error) => return Ok(Err(error)),
        Ok(None) => return Ok(Err(HostError::NotFound)),
        Ok(Some((EntryKind::File, _))) => return Ok(Err(HostError::NotADirectory)),
        Ok(Some((EntryKind::Directory, _))) => {}
    }
    match prog.list_page(&absolute, None).await? {
        Ok((entries, _)) if entries.is_empty() => {}
        Ok(_) => return Ok(Err(HostError::NotEmpty)),
        Err(error) => return Ok(Err(error)),
    }
    done_or(
        prog,
        Request::Remove {
            path: absolute,
            recursive: false,
        },
    )
    .await
}

pub async fn touch(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let no_create = parsed.has_short('c');
    let operands = parsed.operands;
    if operands.is_empty() {
        prog.err("missing file operand").await?;
        prog.err_raw("Try 'touch --help' for more information.\n")
            .await?;
        return Ok(1);
    }
    let mut status = 0;
    for operand in operands {
        if no_create {
            match prog.stat(&operand).await? {
                Ok(None) => continue,
                Ok(Some(_)) => {}
                Err(error) => {
                    prog.err(&format!("cannot touch '{}': {}", operand, describe(error)))
                        .await?;
                    status = 1;
                    continue;
                }
            }
        }
        let path = prog.abs(&operand);
        if let Err(error) = done_or(prog, Request::Touch { path }).await? {
            prog.err(&format!("cannot touch '{}': {}", operand, describe(error)))
                .await?;
            status = 1;
        }
    }
    Ok(status)
}
