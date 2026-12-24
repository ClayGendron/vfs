//! Directory navigation and stack builtins: `cd`, `dirs`, `pushd`, and `popd`.

use super::*;

// ---------------------------------------------------------------------------
// The directory stack
// ---------------------------------------------------------------------------

/// The directory stack as bash numbers it: the working directory, then the saved ones.
pub(super) fn stack_of(sh: &Shell) -> Vec<String> {
    let mut stack = vec![sh.cwd.clone()];
    stack.extend(sh.dir_stack.iter().rev().cloned());
    stack
}

/// Keep every entry of `stack` but the first, which is the working directory.
pub(super) fn keep_stack(sh: &mut Shell, stack: &[String]) {
    sh.dir_stack = stack.iter().skip(1).rev().cloned().collect();
}

/// The words of a stack builtin: its flags, its one `+N` or `-N` with the number, and its
/// other words.
pub(super) struct StackWords {
    flags: Vec<String>,
    index: Option<(String, usize)>,
    operands: Vec<String>,
}

/// Read the words of `dirs`, `pushd` or `popd` as bash does: `--` ends the options, and
/// `pushd` ends them at its first operand too. A word that begins with `-` or `+` and is
/// neither a served flag nor `+N`, `-N` of a number that fits, is refused as an invalid number.
pub(super) async fn stack_words(
    sh: &mut Shell,
    name: &str,
    args: &[String],
    served: &[&str],
    usage: &str,
) -> Result<Option<StackWords>, Flow> {
    let mut words = StackWords {
        flags: Vec::new(),
        index: None,
        operands: Vec::new(),
    };
    let mut rest = args.iter();
    for word in rest.by_ref() {
        if word == "--" {
            break;
        }
        if served.contains(&word.as_str()) {
            words.flags.push(word.clone());
            continue;
        }
        let signed = (word.starts_with('-') || word.starts_with('+')) && word.len() > 1;
        if !signed {
            words.operands.push(word.clone());
            if name == "pushd" {
                break;
            }
            continue;
        }
        match word.get(1..).unwrap_or_default().parse::<usize>() {
            Ok(n) if word.bytes().skip(1).all(|b| b.is_ascii_digit()) => {
                words.index = Some((word.clone(), n));
            }
            _ => {
                err(sh, name, &format!("{word}: invalid number")).await?;
                err_usage(sh, name, &format!("{name} {usage}")).await?;
                return Ok(None);
            }
        }
        if name == "pushd" {
            break;
        }
    }
    // After `--` the words of `pushd` and `popd` are operands; `dirs` reads none.
    if name != "dirs" {
        words.operands.extend(rest.cloned());
    }
    Ok(Some(words))
}

/// The entry `+N` counts from the left and `-N` from the right, or `None` past the stack.
pub(super) fn stack_index(word: &str, n: usize, len: usize) -> Option<usize> {
    let n = Some(n).filter(|n| *n < len)?;
    if word.starts_with('-') {
        len.checked_sub(n)?.checked_sub(1)
    } else {
        Some(n)
    }
}

pub(super) async fn print_stack(sh: &mut Shell) -> Result<(), Flow> {
    let shown: Vec<String> = stack_of(sh).iter().map(|d| tilde(sh, d)).collect();
    out(sh, &format!("{}\n", shown.join(" "))).await
}

/// An index past the stack: bash says the stack is empty when it holds only the working
/// directory, and names the index otherwise.
pub(super) async fn stack_range(sh: &mut Shell, name: &str, word: &str) -> Status {
    let message = if sh.dir_stack.is_empty() {
        "directory stack empty".to_owned()
    } else {
        format!("{word}: directory stack index out of range")
    };
    err(sh, name, &message).await?;
    Ok(1)
}

/// `dirs [-clpv] [+N | -N]`: print the stack, one entry of it, or clear it.
pub(super) async fn dirs(sh: &mut Shell, args: &[String]) -> Status {
    let served = ["-c", "-l", "-p", "-v"];
    let Some(words) = stack_words(sh, "dirs", args, &served, "[-clpv] [+N] [-N]").await? else {
        return Ok(2);
    };
    let has = |flag: &str| words.flags.iter().any(|a| a == flag);
    if has("-c") {
        sh.dir_stack.clear();
        return Ok(0);
    }
    let stack = stack_of(sh);
    let long = has("-l");
    let show = |sh: &Shell, dir: &String| if long { dir.clone() } else { tilde(sh, dir) };
    let numbered: Vec<(usize, String)> = match &words.index {
        Some((word, n)) => match stack_index(word, *n, stack.len()) {
            Some(i) => vec![(i, show(sh, stack.get(i).unwrap_or(&sh.cwd)))],
            None => {
                let bare = word.get(1..).unwrap_or_default().to_owned();
                return stack_range(sh, "dirs", &bare).await;
            }
        },
        None => (0..).zip(stack.iter().map(|d| show(sh, d))).collect(),
    };
    let text = if has("-v") {
        numbered
            .iter()
            .map(|(i, d)| format!("{i:2}  {d}\n"))
            .collect()
    } else if has("-p") || words.index.is_some() {
        numbered.iter().map(|(_, d)| format!("{d}\n")).collect()
    } else {
        let shown: Vec<&str> = numbered.iter().map(|(_, d)| d.as_str()).collect();
        format!("{}\n", shown.join(" "))
    };
    out(sh, &text).await?;
    Ok(0)
}

/// `pushd [-n] [DIR | +N | -N]`: save the working directory and change to DIR, rotate the
/// stack to its N-th entry, or with no word swap the first two entries.
pub(super) async fn pushd(sh: &mut Shell, args: &[String]) -> Status {
    let Some(words) = stack_words(sh, "pushd", args, &["-n"], "[-n] [+N | -N | dir]").await? else {
        return Ok(2);
    };
    let no_cd = !words.flags.is_empty();
    let operand_count = words
        .operands
        .len()
        .saturating_add(usize::from(words.index.is_some()));
    if operand_count > 1 {
        err(sh, "pushd", "too many arguments").await?;
        return Ok(1);
    }
    let mut stack = stack_of(sh);
    let index = match &words.index {
        Some((word, n)) => match stack_index(word, *n, stack.len()) {
            Some(index) => Some(index),
            None => return stack_range(sh, "pushd", word).await,
        },
        None if words.operands.is_empty() && stack.len() < 2 => {
            err(sh, "pushd", "no other directory").await?;
            return Ok(1);
        }
        None if words.operands.is_empty() => {
            stack.swap(0, 1);
            Some(0)
        }
        None => None,
    };
    let dir = words.operands.first().cloned();
    let status = match (index, dir) {
        (Some(index), _) => {
            stack.rotate_left(index);
            let top = stack.first().cloned().unwrap_or_default();
            let status = cd(sh, &["--".to_owned(), top]).await?;
            if status == 0 {
                keep_stack(sh, &stack);
            }
            status
        }
        (None, Some(dir)) if no_cd => {
            sh.dir_stack.push(dir);
            0
        }
        (None, Some(dir)) => {
            let previous = sh.cwd.clone();
            let status = cd(sh, &["--".to_owned(), dir]).await?;
            if status == 0 {
                sh.dir_stack.push(previous);
            }
            status
        }
        (None, None) => 1,
    };
    if status == 0 {
        print_stack(sh).await?;
    }
    Ok(status)
}

/// `popd [-n] [+N | -N]`: take the first entry off the stack and change to the next, or take
/// off the N-th entry; `-n` takes off the second and stays.
pub(super) async fn popd(sh: &mut Shell, args: &[String]) -> Status {
    let Some(words) = stack_words(sh, "popd", args, &["-n"], "[-n] [+N | -N]").await? else {
        return Ok(2);
    };
    if sh.dir_stack.is_empty() {
        err(sh, "popd", "directory stack empty").await?;
        return Ok(1);
    }
    let mut stack = stack_of(sh);
    let no_cd = !words.flags.is_empty();
    let index = match &words.index {
        Some((word, n)) => match stack_index(word, *n, stack.len()) {
            Some(index) => index,
            None => return stack_range(sh, "popd", word).await,
        },
        None => usize::from(no_cd),
    };
    let mut status = 0;
    if index == 0 {
        stack.remove(0);
        let top = stack.first().cloned().unwrap_or_default();
        status = cd(sh, &["--".to_owned(), top]).await?;
    } else {
        stack.remove(index);
    }
    keep_stack(sh, &stack);
    print_stack(sh).await?;
    Ok(status)
}

pub(super) async fn is_directory(
    sh: &mut Shell,
    path: &str,
) -> Result<Result<Option<bool>, HostError>, Flow> {
    let reply = sh.stat_path(path).await?;
    Ok(match reply {
        Reply::Stat { kind, .. } => Ok(Some(kind == EntryKind::Directory)),
        Reply::Error(HostError::NotFound) => Ok(None),
        Reply::Error(error) => Err(error),
        _ => Ok(None),
    })
}

pub(super) async fn cd(sh: &mut Shell, args: &[String]) -> Status {
    let Some((_, operands)) = options(sh, "cd", &CD_OPTIONS, args).await? else {
        return Ok(2);
    };
    let rest: Vec<&String> = operands.iter().collect();
    if rest.len() > 1 {
        err(sh, "cd", "too many arguments").await?;
        return Ok(2);
    }
    let mut print = false;
    let target = match rest.first() {
        None => match sh.get_var("HOME") {
            Some(home) => home,
            None => {
                err(sh, "cd", "HOME not set").await?;
                return Ok(1);
            }
        },
        Some(arg) if arg.as_str() == "-" => match sh.get_var("OLDPWD") {
            Some(old) => {
                print = true;
                old
            }
            None => {
                err(sh, "cd", "OLDPWD not set").await?;
                return Ok(1);
            }
        },
        Some(arg) => (*arg).clone(),
    };
    if target.is_empty() {
        err(sh, "cd", "null directory").await?;
        return Ok(1);
    }
    let mut destination = None;
    if !target.starts_with('/')
        && !target.starts_with("./")
        && !target.starts_with("../")
        && target != "."
        && target != ".."
        && let Some(cdpath) = sh.get_var("CDPATH")
    {
        for entry in cdpath.split(':') {
            let candidate = if entry.is_empty() {
                format!("{}/{}", sh.cwd, target)
            } else {
                format!("{entry}/{target}")
            };
            let full = absolute(sh, &candidate);
            match is_directory(sh, &full).await? {
                Ok(Some(true)) => {
                    if !entry.is_empty() {
                        print = true;
                    }
                    destination = Some(full);
                    break;
                }
                Ok(Some(false) | None) | Err(HostError::NotADirectory) => {}
                Err(error) => {
                    err(sh, "cd", &format!("{target}: {}", error.message())).await?;
                    return Ok(1);
                }
            }
        }
    }
    let full = match destination {
        Some(full) => full,
        None => {
            let logical = if target.starts_with('/') {
                if target.starts_with("//") && !target.starts_with("///") {
                    format!("/{}", exec::normalize(&target))
                } else {
                    exec::normalize(&target)
                }
            } else {
                absolute(sh, &target)
            };
            match is_directory(sh, &exec::normalize(&logical)).await? {
                Ok(Some(true)) => logical,
                Ok(Some(false)) => {
                    err(sh, "cd", &format!("{target}: Not a directory")).await?;
                    return Ok(1);
                }
                Err(error) => {
                    err(sh, "cd", &format!("{target}: {}", error.message())).await?;
                    return Ok(1);
                }
                Ok(None) => {
                    // With `cdable_vars`, a name that is no directory names a variable holding one.
                    if sh.options.shopt("cdable_vars")
                        && is_name(&target)
                        && let Some(value) = sh.get_var(&target)
                    {
                        // The value names a directory as written: no `CDPATH`, no `-`.
                        let path = if value.starts_with('/') {
                            value.clone()
                        } else {
                            absolute(sh, &value)
                        };
                        match is_directory(sh, &exec::normalize(&path)).await? {
                            Ok(Some(true)) => {
                                let status = Box::pin(cd(sh, &[path])).await?;
                                if status == 0 {
                                    out(sh, &format!("{value}\n")).await?;
                                }
                                return Ok(status);
                            }
                            Ok(Some(false) | None) | Err(HostError::NotADirectory) => {}
                            Err(error) => {
                                err(sh, "cd", &format!("{value}: {}", error.message())).await?;
                                return Ok(1);
                            }
                        }
                    }
                    err(sh, "cd", &format!("{target}: No such file or directory")).await?;
                    return Ok(1);
                }
            }
        }
    };
    let old = sh.cwd.clone();
    sh.cwd = full.trim_start_matches("//").to_owned();
    if !sh.cwd.starts_with('/') {
        sh.cwd = full.clone();
    }
    let shown = full.replace("///", "/");
    sh.cwd = exec::normalize(&shown);
    let pwd = if shown.starts_with("//") && !shown.starts_with("///") {
        format!("/{}", sh.cwd)
    } else {
        sh.cwd.clone()
    };
    set_value(sh, "OLDPWD", Value::Scalar(old))?;
    set_value(sh, "PWD", Value::Scalar(pwd.clone()))?;
    if print {
        out(sh, &format!("{pwd}\n")).await?;
    }
    Ok(0)
}
