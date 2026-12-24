//! Command-word lookup over `PATH` and execution through `Lookup` and `Execute`.
//!
//! One path serves every caller that resolves a command word: `run_program`,
//! `children::run` (`xargs`, `env`, `timeout`), `type`, `command`, `which`, `hash`,
//! and `bash`/`sh`.

use std::collections::BTreeSet;

use super::command::{run_host_outcome, run_library};
use super::{Ctx, Flow, HostOutcome, absolute};
use crate::machine::io;
use crate::machine::shell::Shell;
use crate::machine::{
    EntryKind, Fatal, HostError, LookupEntry, ProgramKind, Reply, Request, ValueKind,
};

/// Why an existing path could not be executed (status 126).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum NotRunnableReason {
    IsDir,
    NotDir,
    PermissionDenied,
}

impl NotRunnableReason {
    /// The message bash prints for this 126 refusal.
    pub const fn message(self) -> &'static str {
        match self {
            NotRunnableReason::IsDir => "Is a directory",
            NotRunnableReason::NotDir => "Not a directory",
            NotRunnableReason::PermissionDenied => "Permission denied",
        }
    }
}

/// What resolving and running a command word produced.
pub enum ExecOutcome {
    /// A command ran and exited with this status.
    Ran(i32),
    /// The host or lookup refused with an explicit status and message.
    Refused { status: i32, message: String },
    /// No candidate was found (bare word -> 127 command not found; slash word -> 127 ENOENT).
    NotFound,
    /// A candidate was seen but could not be executed (126).
    NotRunnable(NotRunnableReason),
}

/// What a `Lookup` request returned.
pub enum LookupOutcome {
    Found {
        candidates: Vec<String>,
        entries: Vec<LookupEntry>,
    },
    /// The one path a word with a slash names goes through a file.
    NotADirectory,
    Refused {
        status: i32,
        message: String,
    },
}

/// What a lookup of runnable files answered: the files, or the host's words for a lookup it
/// could not finish, which is never a miss.
pub enum Runnable<T> {
    Found(T),
    Refused(String),
}

/// Form deduplicated candidate absolute paths for `name`, preserving first appearance order.
///
/// A word with a slash names one candidate resolved against `sh.cwd`. A bare word searches each
/// colon-separated component of `PATH` (or `sh.default_path` when `use_default_path` is true); an
/// empty component, or an empty/unset `PATH`, means `sh.cwd`.
///
/// The candidates' bytes are held against the line's memory budget as each one is formed, twice
/// over since each is held twice until the lookup is answered (in the list, and in the set that
/// drops repeats or the request that carries them), so a long `PATH` and a long name end the
/// line at that budget rather than build every candidate. The caller gives back their
/// `candidate_bytes` once the lookup is answered.
pub fn candidates_for(
    sh: &Shell,
    name: &str,
    use_default_path: bool,
) -> Result<Vec<String>, Fatal> {
    if name.is_empty() || name == "." || name == ".." {
        return Ok(Vec::new());
    }
    if name.contains('/') {
        let candidate = absolute(sh, name);
        sh.hub.borrow_mut().charge(candidate_cost(&candidate))?;
        return Ok(vec![candidate]);
    }
    let path_str = if use_default_path {
        sh.default_path.to_string()
    } else {
        sh.get_var("PATH").unwrap_or_default()
    };
    let mut seen = BTreeSet::new();
    let mut out = Vec::new();
    for component in path_str.split(':') {
        let candidate = if component.is_empty() {
            absolute(sh, name)
        } else if component.ends_with('/') {
            absolute(sh, &format!("{component}{name}"))
        } else {
            absolute(sh, &format!("{component}/{name}"))
        };
        if seen.contains(&candidate) {
            continue;
        }
        let charged = sh.hub.borrow_mut().charge(candidate_cost(&candidate));
        if let Err(fatal) = charged {
            sh.hub.borrow_mut().release(candidate_bytes(&out));
            return Err(fatal);
        }
        seen.insert(candidate.clone());
        out.push(candidate);
    }
    Ok(out)
}

/// Send one `Lookup` request for `candidates`.
pub async fn lookup_candidates(
    sh: &mut Shell,
    candidates: Vec<String>,
    command: Option<String>,
) -> Result<LookupOutcome, Flow> {
    if candidates.is_empty() {
        return Ok(LookupOutcome::Found {
            candidates,
            entries: Vec::new(),
        });
    }
    let key = sh.key();
    let request = Request::Lookup {
        candidates: candidates.clone(),
        command,
    };
    match io::host_call(&sh.hub, key, request).await? {
        Reply::Found { mut entries } => {
            entries.retain(|entry| entry.index < candidates.len());
            entries.sort_by_key(|entry| entry.index);
            Ok(LookupOutcome::Found {
                candidates,
                entries,
            })
        }
        Reply::Refused { status, message } => Ok(LookupOutcome::Refused { status, message }),
        Reply::Error(HostError::NotADirectory) => Ok(LookupOutcome::NotADirectory),
        Reply::Error(error) => Ok(LookupOutcome::Refused {
            status: 126,
            message: error.message().to_owned(),
        }),
        _ => Ok(LookupOutcome::Refused {
            status: 126,
            message: "lookup failed".to_owned(),
        }),
    }
}

/// Every runnable file path for `name` in `PATH` order (or `[name]` itself for a runnable slash
/// word); a lookup the host refused answers its words.
pub async fn lookup_all_runnable(
    sh: &mut Shell,
    name: &str,
    use_default_path: bool,
) -> Result<Runnable<Vec<String>>, Flow> {
    let has_slash = name.contains('/');
    if !has_slash && sh.refused_programs.contains(name) {
        return Ok(Runnable::Found(Vec::new()));
    }
    // A trailing slash demands a directory, so no regular file can be runnable there.
    if name.len() > 1 && name.ends_with('/') {
        return Ok(Runnable::Found(Vec::new()));
    }
    let candidates = candidates_for(sh, name, use_default_path)?;
    let held = candidate_bytes(&candidates);
    let looked = lookup_candidates(sh, candidates, None).await;
    sh.hub.borrow_mut().release(held);
    match looked? {
        LookupOutcome::Found {
            candidates,
            entries,
        } => {
            let mut found = Vec::new();
            let mut seen_indices = BTreeSet::new();
            for entry in entries {
                if !seen_indices.insert(entry.index) {
                    continue;
                }
                if entry.kind == EntryKind::File && entry.executable && entry.readable {
                    if has_slash {
                        found.push(name.to_owned());
                    } else if let Some(path) = candidates.get(entry.index) {
                        found.push(path.clone());
                    }
                }
            }
            Ok(Runnable::Found(found))
        }
        LookupOutcome::NotADirectory => Ok(Runnable::Found(Vec::new())),
        LookupOutcome::Refused { message, .. } => Ok(Runnable::Refused(message)),
    }
}

/// First runnable file path for `name`, if any; a lookup the host refused answers its words.
pub async fn lookup_first_runnable(
    sh: &mut Shell,
    name: &str,
    use_default_path: bool,
) -> Result<Runnable<Option<String>>, Flow> {
    Ok(
        match lookup_all_runnable(sh, name, use_default_path).await? {
            Runnable::Found(files) => Runnable::Found(files.into_iter().next()),
            Runnable::Refused(message) => Runnable::Refused(message),
        },
    )
}

/// Send one `Execute` request and drive its `Feed` loop to completion. What runs may read or
/// append to a file this line still writes, so the bytes held for every open file are written first.
pub async fn execute_request(
    sh: &mut Shell,
    label: &str,
    path: String,
    args: Vec<String>,
    interpreter: bool,
    arg0: Option<String>,
) -> Result<ExecOutcome, Flow> {
    sh.sync_path("/").await?;
    let timeout_ms = sh.bounds.min_left();
    let key = sh.key();
    let request = Request::Execute {
        path,
        args,
        cwd: sh.cwd.clone(),
        piped: sh.exec.piped,
        env: sh.exported(),
        interpreter,
        arg0,
        timeout_ms,
    };
    let began = match timeout_ms {
        Some(_) => host_clock(sh).await?,
        None => None,
    };
    let outcome = match io::host_call(&sh.hub, key.clone(), request).await? {
        Reply::Started { input } => match run_host_outcome(sh, label, key, input).await? {
            HostOutcome::Ran(status) => ExecOutcome::Ran(status),
            HostOutcome::Refused { status, message } => ExecOutcome::Refused { status, message },
            HostOutcome::TimedOut => return Ok(timed_out(sh, timeout_ms)),
        },
        Reply::TimedOut => return Ok(timed_out(sh, timeout_ms)),
        Reply::Refused { status, message } => ExecOutcome::Refused { status, message },
        Reply::Error(error) => ExecOutcome::Refused {
            status: 126,
            message: error.message().to_owned(),
        },
        _ => ExecOutcome::NotFound,
    };
    if let Some(began) = began
        && let Some(ended) = host_clock(sh).await?
    {
        sh.bounds.charge(ended.saturating_sub(began));
    }
    Ok(outcome)
}

/// Resolve a command word (outside functions and bash builtins) through library, `Start`,
/// `Lookup`, and `Execute`. Shared by `run_program` and `children::run`.
pub async fn resolve_and_execute(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    words: Vec<String>,
    use_default_path: bool,
) -> Result<ExecOutcome, Flow> {
    let has_slash = name.contains('/');
    if !has_slash {
        if sh.programs.get(name) == Some(&ProgramKind::Library) {
            return match run_library(ctx, sh, name, words).await? {
                Some(status) => Ok(ExecOutcome::Ran(status)),
                None => Ok(ExecOutcome::NotFound),
            };
        }
        let key = sh.key();
        let start = Request::Start {
            name: name.to_owned(),
            args: words.iter().skip(1).cloned().collect(),
            cwd: sh.cwd.clone(),
            piped: sh.exec.piped,
        };
        match io::host_call(&sh.hub, key.clone(), start).await? {
            Reply::Library => {
                return match run_library(ctx, sh, name, words).await? {
                    Some(status) => Ok(ExecOutcome::Ran(status)),
                    None => Ok(ExecOutcome::NotFound),
                };
            }
            Reply::Started { input } => {
                return match run_host_outcome(sh, name, key, input).await? {
                    HostOutcome::Ran(status) => Ok(ExecOutcome::Ran(status)),
                    HostOutcome::Refused { status, message } => {
                        Ok(ExecOutcome::Refused { status, message })
                    }
                    HostOutcome::TimedOut => Ok(ExecOutcome::Ran(124)),
                };
            }
            Reply::Refused { status, message } => {
                return Ok(ExecOutcome::Refused { status, message });
            }
            _ => {}
        }
    }

    let candidates = candidates_for(sh, name, use_default_path)?;
    let held = candidate_bytes(&candidates);
    let command = (!has_slash).then(|| name.to_owned());
    let looked = lookup_candidates(sh, candidates, command).await;
    sh.hub.borrow_mut().release(held);
    let (candidates, entries) = match looked? {
        LookupOutcome::Found {
            candidates,
            entries,
        } => (candidates, entries),
        LookupOutcome::NotADirectory => {
            return Ok(ExecOutcome::NotRunnable(NotRunnableReason::NotDir));
        }
        LookupOutcome::Refused { status, message } => {
            return Ok(ExecOutcome::Refused { status, message });
        }
    };

    if has_slash {
        let Some(entry) = entries.into_iter().find(|entry| entry.index == 0) else {
            return Ok(ExecOutcome::NotFound);
        };
        let wants_dir = name.len() > 1 && name.ends_with('/');
        return match entry.kind {
            EntryKind::Directory => Ok(ExecOutcome::NotRunnable(NotRunnableReason::IsDir)),
            EntryKind::File if wants_dir => Ok(ExecOutcome::NotRunnable(NotRunnableReason::NotDir)),
            EntryKind::File if entry.executable && entry.readable => {
                let path = candidates
                    .into_iter()
                    .next()
                    .unwrap_or_else(|| absolute(sh, name));
                let args = words.into_iter().skip(1).collect();
                execute_request(sh, name, path, args, false, None).await
            }
            EntryKind::File => Ok(ExecOutcome::NotRunnable(
                NotRunnableReason::PermissionDenied,
            )),
        };
    }

    let mut first_seen_file: Option<usize> = None;
    for entry in entries {
        if entry.kind != EntryKind::File {
            continue;
        }
        if entry.executable
            && entry.readable
            && let Some(path) = candidates.get(entry.index).cloned()
        {
            let args = words.into_iter().skip(1).collect();
            return execute_request(sh, name, path, args, false, None).await;
        }
        if first_seen_file.is_none() {
            first_seen_file = Some(entry.index);
        }
    }
    if first_seen_file.is_some() {
        return Ok(ExecOutcome::NotRunnable(
            NotRunnableReason::PermissionDenied,
        ));
    }
    Ok(ExecOutcome::NotFound)
}

/// The bytes [`candidates_for`] held against the memory budget for `candidates`.
fn candidate_bytes(candidates: &[String]) -> usize {
    candidates
        .iter()
        .map(|candidate| candidate_cost(candidate))
        .sum()
}

/// The bytes one candidate is held against the memory budget: its two copies.
fn candidate_cost(candidate: &str) -> usize {
    candidate.len().saturating_mul(2)
}

/// A call the host ended at its bound: the whole allowance it was handed is spent.
fn timed_out(sh: &Shell, timeout_ms: Option<u64>) -> ExecOutcome {
    if let Some(ms) = timeout_ms {
        sh.bounds.charge(ms);
    }
    ExecOutcome::Ran(124)
}

/// The host's clock in milliseconds, or `None` from a host that keeps none.
async fn host_clock(sh: &mut Shell) -> Result<Option<u64>, Flow> {
    let key = sh.key();
    let reply = io::host_call(
        &sh.hub,
        key,
        Request::Value {
            kind: ValueKind::Clock,
        },
    )
    .await?;
    Ok(match reply {
        Reply::Text(text) => text.trim().parse().ok(),
        _ => None,
    })
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::panic)]
mod tests {
    use std::cell::RefCell;
    use std::rc::Rc;

    use super::*;
    use crate::machine::io::Hub;
    use crate::machine::{BudgetKey, Config};

    fn shell(memory_limit: usize) -> Shell {
        let hub = Rc::new(RefCell::new(Hub::new(memory_limit, 1000, 1000)));
        let config = Config {
            cwd: "/w".to_owned(),
            default_path: "/a:/bb:/a:".to_owned(),
            ..Config::default()
        };
        super::super::new_shell(hub, Rc::from(""), &config).unwrap()
    }

    #[test]
    fn the_candidates_are_charged_their_bytes_and_given_back_whole_when_one_does_not_fit() {
        let sh = shell(1000);
        let before = sh.hub.borrow().memory_used();
        let candidates = candidates_for(&sh, "tool", true).unwrap();
        assert_eq!(candidates, ["/a/tool", "/bb/tool", "/w/tool"]);
        assert_eq!(sh.hub.borrow().memory_used() - before, 44);
        assert_eq!(candidate_bytes(&candidates), 44);
        assert!(candidates_for(&sh, "./tool", true).is_ok());
        assert_eq!(sh.hub.borrow().memory_used() - before, 58);

        let limit = before + 43;
        let tight = shell(limit);
        assert_eq!(tight.hub.borrow().memory_used(), before);
        match candidates_for(&tight, "tool", true) {
            Err(Fatal::Budget(BudgetKey::MemoryBytes, bound)) => {
                assert_eq!(bound, limit as u64);
            }
            _ => panic!("expected the memory budget to end the lookup"),
        }
        assert_eq!(tight.hub.borrow().memory_used(), before);
        assert!(candidates_for(&shell(before + 13), "./tool", true).is_err());
    }
}
