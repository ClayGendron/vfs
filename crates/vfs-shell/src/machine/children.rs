//! The one way a program runs another: `xargs`, `timeout` and `env` hand the
//! machine an argument vector, and the machine runs it as a utility. The
//! vector is never parsed as shell text: its first word names a builtin, a
//! library program or a host program, never a function or an alias, and its
//! other words reach that command as they are.
//!
//! The child runs in a fork of the caller's shell, as a subshell does, with
//! the caller's descriptors, its budgets and its place in the walk below the
//! caller's. Only the line's fatal ends cross back; an `exit` in the child is
//! its status.

use super::exec::{Ctx, Expanded, Flow, absolute, flush_all, nest, run_program};
use super::io;
use super::shell::{Fd, Shell};
use super::{Reply, Request, builtins, vars};

/// How a child ended.
pub enum Child {
    /// It ran, and exited with this status.
    Ran(i32),
    /// No builtin and no program has its name; nothing ran.
    NotFound,
    /// Its name is a path to a file or a directory, which is no command here; nothing ran.
    NotACommand,
}

/// Run `words` as a utility in a fork of `sh`, with `stdin` as its input when given and the
/// variables of `exports` set and exported in it.
pub async fn run(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    words: Vec<String>,
    stdin: Option<Fd>,
    exports: &[(String, String)],
) -> Result<Child, Flow> {
    let Some(name) = words.first().cloned() else {
        return Ok(Child::Ran(0));
    };
    if name.contains('/') {
        let key = sh.key();
        let path = absolute(sh, &name);
        let reply = io::host_call(&sh.hub, key, Request::Stat { path }).await?;
        return Ok(match reply {
            Reply::Stat { .. } => Child::NotACommand,
            _ => Child::NotFound,
        });
    }
    if !(builtins::is_builtin(&name) || sh.programs.contains_key(&name)) {
        return Ok(Child::NotFound);
    }
    let mut child = sh.fork();
    nest(ctx, &mut child)?;
    if let Some(fd) = stdin {
        // Its own input is no stage of the caller's pipeline, so a host program is not fed it.
        child.fds.insert(0, fd);
        child.piped = false;
    }
    for (variable, value) in exports {
        child.set_plain(variable, value);
        child.vars.entry(variable).attrs |= vars::EXPORT;
    }
    let ran = Box::pin(async {
        let result = if builtins::is_builtin(&name) {
            let args = words.iter().cloned().map(Expanded::Field).collect();
            builtins::run(ctx, &mut child, &name, words, args).await
        } else {
            run_program(ctx, &mut child, &name, words).await
        };
        let status = match result {
            Ok(status) => Ok(status),
            Err(Flow::Exit(status) | Flow::Return(status)) => Ok(status),
            Err(Flow::Discard(status) | Flow::CommandFailed(status)) => Ok(status),
            Err(Flow::Break(_) | Flow::Continue(_)) => Ok(0),
            Err(Flow::ExpansionExit) => Ok(1),
            Err(Flow::Fatal(fatal)) => Err(Flow::Fatal(fatal)),
        };
        let flushed = flush_all(&mut child).await;
        child.fds.clear();
        flushed?;
        status
    });
    Ok(Child::Ran(ran.await?))
}
