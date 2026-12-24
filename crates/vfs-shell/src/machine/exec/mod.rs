//! Running a tree. Every command is an async function over the shell it
//! runs in; a pipeline's stages are forks joined in one future, so they run
//! side by side over bounded pipes; a job run with `&` is polled beside the
//! commands of the list that started it.

use std::collections::{BTreeMap, BTreeSet};
use std::future::Future;
use std::pin::Pin;
use std::rc::Rc;
use std::task::{Context, Poll};

use super::bounds::Bounds;
use super::expand::{self, Mode, eval_arith, expand_fields, expand_single};
use super::files::{self, FileReader, FileWriter, ReadBuffer};
use super::io::{self, HubRef, Stream, Task, join_all};
use super::shell::{Fd, JobRef, Options, Shell, WriteOutcome};
use super::vars::{self, AssocMap, Value, Var};
use super::{
    Config, Fatal, HostError, ProgramKind, Reply, Request, RequestKey, WriteMode, builtins, quote,
};
use crate::syntax::ast::{
    AndOr, Arg, AssignValue, Assignment, CaseEnd, Command, CompoundCommand, Connector, List,
    Pipeline, RedirFd, RedirOp, RedirTarget, Redirect, Script, SimpleCommand, Stage, Word,
};
use crate::syntax::is_name;

/// How control leaves a command other than by finishing.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Flow {
    Break(u32),
    Continue(u32),
    Return(i32),
    Exit(i32),
    /// An error that skips the rest of the current input line, as bash's arithmetic errors do.
    Discard(i32),
    /// The current simple command fails with this status and is not run.
    CommandFailed(i32),
    /// `${x:?}` or an unbound variable: the shell exits.
    ExpansionExit,
    Fatal(Fatal),
}

impl From<Fatal> for Flow {
    fn from(fatal: Fatal) -> Self {
        Flow::Fatal(fatal)
    }
}

pub type Status = Result<i32, Flow>;
type Exec<'b> = Pin<Box<dyn Future<Output = Status> + 'b>>;

/// Boxed future returned by an injected library program dispatcher.
pub type LibraryFuture<'a> = Pin<Box<dyn Future<Output = Result<Option<i32>, Flow>> + 'a>>;

/// Injected library program runner, wired at the crate root so `machine` stays below `programs`.
pub type LibraryRunner =
    for<'a> fn(&'a Ctx<'a>, &'a mut Shell, &'a str, Vec<String>) -> LibraryFuture<'a>;

/// What every command of a line shares.
pub struct Ctx<'a> {
    pub script: &'a Script,
    pub limits: super::Limits,
    pub library: Option<LibraryRunner>,
}

impl Ctx<'_> {
    pub fn line_of(&self, offset: u32) -> u32 {
        self.script.line_of(offset)
    }
}

/// The exit status a subshell ends with when control leaves it.
fn subshell_status(flow: Flow) -> Status {
    match flow {
        Flow::Exit(status) | Flow::Return(status) => Ok(status),
        Flow::Break(_) | Flow::Continue(_) => Ok(0),
        Flow::Discard(status) | Flow::CommandFailed(status) => Ok(status),
        Flow::ExpansionExit => Ok(1),
        Flow::Fatal(fatal) => Err(Flow::Fatal(fatal)),
    }
}

// ---------------------------------------------------------------------------
// The line
// ---------------------------------------------------------------------------

pub fn run_line(
    hub: HubRef,
    script: Rc<Script>,
    source: Rc<str>,
    config: Config,
    library: Option<LibraryRunner>,
) -> Pin<Box<dyn Future<Output = Result<i32, Fatal>>>> {
    Box::pin(async move {
        let script_ref: &Script = &script;
        let ctx = Ctx {
            script: script_ref,
            limits: config.limits,
            library,
        };
        let mut sh = new_shell(hub, source, &config)?;
        let outcome = run_top(&ctx, &mut sh, &script_ref.body).await;
        let status = match outcome {
            Ok(status) => status,
            Err(Flow::Exit(status) | Flow::Return(status)) => status,
            Err(Flow::ExpansionExit) => 127,
            Err(Flow::Discard(status) | Flow::CommandFailed(status)) => status,
            Err(Flow::Break(_) | Flow::Continue(_)) => sh.last_status,
            Err(Flow::Fatal(fatal)) => return Err(fatal),
        };
        flush_all(&mut sh).await?;
        // A write refused only as the line ends fails the line, once it has been said.
        let mut status = status;
        for (path, error) in files::unreported(&sh.hub) {
            let text = files::refusal_text(&sh.arg0, sh.lineno, &path, error);
            if sh.error_text(&text).await.is_err() {
                break;
            }
            status = 1;
        }
        let end = sh.end_state(super::ENV_BYTES);
        sh.hub.borrow_mut().set_end(end);
        Ok(status & 0xff)
    })
}

fn new_shell(hub: HubRef, source: Rc<str>, config: &Config) -> Result<Shell, Fatal> {
    let mut fds = BTreeMap::new();
    fds.insert(0, Fd::Buffer(ReadBuffer::new(&hub, config.stdin.clone())?));
    fds.insert(1, Fd::Terminal(Stream::Stdout));
    fds.insert(2, Fd::Terminal(Stream::Stderr));
    let programs = config.programs.iter().cloned().collect();
    let mut sh = Shell {
        state: super::shell::ShellState {
            vars: vars::Vars::default(),
            functions: BTreeMap::new(),
            readonly_functions: BTreeSet::new(),
            warned_heredocs: BTreeSet::new(),
            local_options: Vec::new(),
            positional: config.args.clone(),
            arg0: config.name.clone(),
            options: Options::new(),
            fds,
            cwd: config.cwd.clone(),
            last_status: 0,
            pipestatus: vec![0],
            published: (0, Vec::new()),
            lineno: 1,
            function_depth: 0,
            nesting: 0,
            in_background: false,
            loop_depth: 0,
            in_condition: false,
            subshell: 0,
            frames: Vec::new(),
            last_job_pid: None,
            pid: config.pid,
            bash_pid: config.pid,
            getopts_char: 0,
            getopts_optind: 1,
            programs: Rc::new(programs),
            brand: Rc::from(if config.brand.is_empty() {
                crate::manuals::DEFAULT_BRAND
            } else {
                config.brand.as_str()
            }),
            host_manuals: Rc::new(config.host_manuals.iter().cloned().collect()),
            host_spellings: Rc::new(config.host_spellings.iter().cloned().collect()),
            default_path: Rc::from(config.default_path.as_str()),
            refused_programs: Rc::new(config.refused_programs.iter().cloned().collect()),
            refused_builtins: Rc::new(config.refused_builtins.iter().cloned().collect()),
            hub,
            dir_stack: Vec::new(),
            umask: 0o022,
            next_fd: 10,
            source,
            bounds: Bounds::default(),
            sub_depth: 0,
        },
        exec: super::shell::ExecFrame {
            task: vec![0],
            top_level: true,
            ..super::shell::ExecFrame::default()
        },
    };
    for (name, value) in &config.env {
        if is_name(name) {
            let var = sh.vars.entry(name);
            var.value = Some(Value::Scalar(value.clone()));
            var.attrs |= vars::EXPORT;
        }
    }
    let cwd = config.cwd.clone();
    sh.set_plain("PWD", &cwd);
    for (name, value) in [
        ("IFS", " \t\n"),
        ("OPTIND", "1"),
        ("PS4", "+ "),
        ("PS2", "> "),
        ("SHLVL", "1"),
        ("BASH", "/bin/bash"),
        ("HOSTTYPE", "x86_64"),
        ("OSTYPE", "linux-gnu"),
        ("OPTERR", "1"),
        ("PPID", "1"),
        ("UID", "1000"),
        ("EUID", "1000"),
    ] {
        if !sh.has_var(name) {
            sh.set_plain(name, value);
        }
    }
    if let Some(var) = sh.vars.get_mut("PWD") {
        var.attrs |= vars::EXPORT;
    }
    Ok(sh)
}

/// The top level: an error that discards skips the rest of its input line.
async fn run_top<'a>(ctx: &'a Ctx<'_>, sh: &mut Shell, list: &'a List) -> Status {
    let mut status = 0;
    let mut skip_line: Option<u32> = None;
    let mut jobs: Vec<Task<'a, ()>> = Vec::new();
    for item in &list.items {
        let start_line = ctx.line_of(item.and_or.first.span.start);
        if skip_line == Some(start_line) {
            continue;
        }
        skip_line = None;
        let result = run_item(ctx, sh, item, &mut jobs).await;
        match result {
            Ok(code) => status = code,
            Err(Flow::Discard(code)) => {
                status = code;
                sh.last_status = code;
                let end = item
                    .and_or
                    .rest
                    .last()
                    .map_or(&item.and_or.first, |(_, p)| p)
                    .span
                    .end;
                skip_line = Some(ctx.line_of(end));
            }
            Err(Flow::CommandFailed(code)) => {
                status = code;
                sh.last_status = code;
            }
            Err(flow @ (Flow::Break(_) | Flow::Continue(_))) => {
                let _ = flow;
                status = sh.last_status;
            }
            Err(flow) => {
                drain_jobs(jobs).await;
                return Err(flow);
            }
        }
    }
    drain_jobs(jobs).await;
    Ok(status)
}

async fn drain_jobs(jobs: Vec<Task<'_, ()>>) {
    join_all(jobs).await;
}

/// Run one item of a list: in the foreground, or as a job beside what follows.
async fn run_item<'a>(
    ctx: &'a Ctx<'_>,
    sh: &mut Shell,
    item: &'a crate::syntax::ast::ListItem,
    jobs: &mut Vec<Task<'a, ()>>,
) -> Status {
    if item.background {
        let mut child = sh.fork();
        child.in_condition = false;
        // Bash reports a job of one negated pipeline without its `!`; any longer job keeps every `!`.
        child.in_background = item.and_or.rest.is_empty() && item.and_or.first.negated;
        let id = sh.exec.jobs.len().saturating_add(1);
        let pid = child.bash_pid;
        let hub = sh.hub.clone();
        hub.borrow_mut().register_job(pid);
        sh.exec.jobs.push(JobRef { id, pid });
        sh.last_job_pid = Some(pid);
        if !sh.options.monitor {
            // A job's standard input is the empty input when job control is off,
            // unless the line redirected it.
        }
        let and_or = &item.and_or;
        jobs.push(Box::pin(async move {
            let result = exec_and_or(ctx, &mut child, and_or).await;
            let status = match result.or_else(subshell_status) {
                Ok(status) => status,
                Err(flow) => {
                    // A fatal stop in a job is the line's: latched first-seen, with no final writes.
                    if let Flow::Fatal(fatal) = flow {
                        hub.borrow_mut().latch_fatal(fatal);
                    }
                    child.fds.clear();
                    return;
                }
            };
            let _ = flush_all(&mut child).await;
            child.fds.clear();
            hub.borrow_mut().finish_job(pid, status);
        }));
        sh.last_status = 0;
        return Ok(0);
    }
    let main = exec_and_or(ctx, sh, &item.and_or);
    WithJobs { main, jobs }.await
}

/// Poll a command and the jobs running beside it until the command is done.
struct WithJobs<'j, 'a> {
    main: Exec<'j>,
    jobs: &'j mut Vec<Task<'a, ()>>,
}

impl Future for WithJobs<'_, '_> {
    type Output = Status;

    fn poll(self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<Status> {
        let this = self.get_mut();
        this.jobs
            .retain_mut(|job| job.as_mut().poll(cx).is_pending());
        this.main.as_mut().poll(cx)
    }
}

pub fn exec_list<'b>(ctx: &'b Ctx<'_>, sh: &'b mut Shell, list: &'b List) -> Exec<'b> {
    Box::pin(async move {
        let mut status = sh.last_status;
        let mut jobs: Vec<Task<'b, ()>> = Vec::new();
        for item in &list.items {
            match run_item(ctx, sh, item, &mut jobs).await {
                Ok(code) => status = code,
                Err(flow) => {
                    drain_jobs(jobs).await;
                    return Err(flow);
                }
            }
        }
        drain_jobs(jobs).await;
        Ok(status)
    })
}

fn exec_and_or<'b>(ctx: &'b Ctx<'_>, sh: &'b mut Shell, and_or: &'b AndOr) -> Exec<'b> {
    Box::pin(async move {
        let outer_condition = sh.in_condition;
        let last_index = and_or.rest.len();
        let mut status;
        sh.in_condition = outer_condition || last_index > 0;
        let first = exec_pipeline(ctx, sh, &and_or.first).await;
        sh.in_condition = outer_condition;
        status = first?;
        let mut last_ran = 0usize;
        for (index, (connector, pipeline)) in and_or.rest.iter().enumerate() {
            let run = match connector {
                Connector::And => status == 0,
                Connector::Or => status != 0,
            };
            if !run {
                continue;
            }
            let is_last = index.saturating_add(1) == last_index;
            sh.in_condition = outer_condition || !is_last;
            let result = exec_pipeline(ctx, sh, pipeline).await;
            sh.in_condition = outer_condition;
            status = result?;
            last_ran = index.saturating_add(1);
        }
        let final_pipeline = if last_ran == 0 {
            &and_or.first
        } else {
            and_or
                .rest
                .get(last_ran.saturating_sub(1))
                .map_or(&and_or.first, |(_, p)| p)
        };
        if status != 0
            && sh.options.errexit
            && !sh.in_condition
            && last_ran == last_index
            && !final_pipeline.negated
        {
            return Err(Flow::Exit(status));
        }
        Ok(status)
    })
}

fn exec_pipeline<'b>(ctx: &'b Ctx<'_>, sh: &'b mut Shell, pipeline: &'b Pipeline) -> Exec<'b> {
    Box::pin(async move {
        let top = std::mem::take(&mut sh.exec.top_level);
        if top {
            sh.hub.borrow_mut().clear_terminal();
        }
        let before = sh.published.0;
        let result = run_pipeline(ctx, sh, pipeline, top).await;
        sh.exec.top_level = top;
        if top {
            report_statuses(sh, before, &result)?;
        }
        result
    })
}

/// Keep the statuses of a pipeline of the top level: the `PIPESTATUS` it set, or the status
/// the line stopped with inside it.
fn report_statuses(sh: &mut Shell, before: u64, result: &Status) -> Result<(), Flow> {
    let entry = match result {
        Ok(_) if sh.published.0 != before => sh.published.1.clone(),
        Ok(_) => return Ok(()),
        Err(
            Flow::Exit(status)
            | Flow::Return(status)
            | Flow::Discard(status)
            | Flow::CommandFailed(status),
        ) => vec![*status],
        Err(_) => return Ok(()),
    };
    let mut hub = sh.hub.borrow_mut();
    hub.charge(super::status_bytes(&entry))
        .map_err(Flow::Fatal)?;
    hub.push_status(entry);
    Ok(())
}

fn run_pipeline<'b>(
    ctx: &'b Ctx<'_>,
    sh: &'b mut Shell,
    pipeline: &'b Pipeline,
    top: bool,
) -> Exec<'b> {
    Box::pin(async move {
        io::checkpoint(&sh.hub).await?;
        let outer_condition = sh.in_condition;
        if pipeline.negated {
            sh.in_condition = true;
        }
        // Only the job's own pipeline drops its `!`; nothing nested inside the job sees the flag.
        let whole_job = std::mem::take(&mut sh.in_background);
        let result = run_stages(ctx, sh, pipeline, top).await;
        sh.in_condition = outer_condition;
        let mut status = result?;
        if pipeline.negated && !whole_job {
            status = i32::from(status == 0);
        }
        sh.last_status = status;
        // A compound command keeps the PIPESTATUS of the last pipeline inside it, and a function
        // definition keeps the one before it; `( )`, `[[ ]]` and `(( ))` set their own, as in bash.
        let keeps = matches!(
            pipeline.stages.as_slice(),
            [Stage { command: Command::Compound(compound, _), .. }]
                if !matches!(
                    **compound,
                    CompoundCommand::Subshell(_) | CompoundCommand::Cond(..) | CompoundCommand::Arith(..)
                )
        ) || matches!(
            pipeline.stages.as_slice(),
            [Stage {
                command: Command::Function(_),
                ..
            }]
        );
        // Bash records a negated `[[ ]]` or `(( ))` with its `!` applied, and any other command without.
        let test_alone = matches!(
            pipeline.stages.as_slice(),
            [Stage { command: Command::Compound(compound, _), .. }]
                if matches!(**compound, CompoundCommand::Cond(..) | CompoundCommand::Arith(..))
        );
        if test_alone && pipeline.negated && !whole_job {
            sh.pipestatus = vec![status];
        }
        if !keeps {
            let statuses: BTreeMap<i64, String> = (0i64..)
                .zip(sh.pipestatus.iter().map(i32::to_string))
                .collect();
            set_value(sh, "PIPESTATUS", Value::Indexed(statuses))?;
            sh.published = (sh.published.0.wrapping_add(1), sh.pipestatus.clone());
        }
        Ok(status)
    })
}

async fn run_stages(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    pipeline: &Pipeline,
    top_terminal: bool,
) -> Status {
    let stages = &pipeline.stages;
    if stages.len() == 1 {
        let Some(stage) = stages.first() else {
            return Ok(0);
        };
        sh.exec.terminal_stage = top_terminal;
        let status = exec_command(ctx, sh, &stage.command).await;
        sh.exec.terminal_stage = false;
        let status = status?;
        sh.pipestatus = vec![status];
        return Ok(status);
    }
    let count = stages.len();
    let lastpipe = sh.options.shopt("lastpipe") && !sh.options.monitor;
    let mut tasks: Vec<Task<'_, Status>> = Vec::new();
    let mut previous: Option<io::ReadEnd> = None;
    let mut last_input = None;
    for (index, stage) in stages.iter().enumerate() {
        let is_last = index.saturating_add(1) == count;
        let (reader, writer) = if is_last {
            (None, None)
        } else {
            let (r, w) = io::pipe(&sh.hub);
            (Some(r), Some(w))
        };
        let input = previous.take();
        if is_last && lastpipe {
            last_input = input;
            break;
        }
        let mut child = sh.fork();
        child.in_condition = sh.in_condition;
        if is_last {
            child.exec.terminal_stage = top_terminal;
        }
        if let Some(input) = input {
            child.fds.insert(0, Fd::PipeIn(input));
            child.exec.stage_input = true;
        }
        if let Some(writer) = writer {
            if stage.pipe_stderr {
                child.fds.insert(2, Fd::PipeOut(writer.clone()));
            }
            child.fds.insert(1, Fd::PipeOut(writer));
        }
        previous = reader;
        let command = &stage.command;
        tasks.push(Box::pin(async move {
            let result = exec_command(ctx, &mut child, command).await;
            let status = match result {
                Ok(status) => Ok(status),
                Err(flow) => subshell_status(flow),
            };
            let flushed = flush_all(&mut child).await;
            child.fds.clear();
            flushed?;
            status
        }));
    }
    let mut lastpipe_status = None;
    if lastpipe {
        let Some(stage) = stages.last() else {
            return Ok(0);
        };
        let saved = sh.fds.get(&0).cloned();
        if let Some(input) = last_input {
            sh.fds.insert(0, Fd::PipeIn(input));
            sh.exec.stage_input = true;
        }
        sh.exec.terminal_stage = top_terminal;
        let mut joined = join_all(tasks);
        let mut finished: Option<Vec<Status>> = None;
        let done = {
            let mut main = exec_command(ctx, sh, &stage.command);
            std::future::poll_fn(|cx| {
                if finished.is_none()
                    && let Poll::Ready(results) = Pin::new(&mut joined).poll(cx)
                {
                    finished = Some(results);
                }
                main.as_mut().poll(cx)
            })
            .await
        };
        sh.exec.terminal_stage = false;
        // The read end is dropped as the last stage ends, so a writer with more to write ends
        // with 141, as when the last stage is a child shell.
        match saved {
            Some(fd) => {
                sh.fds.insert(0, fd);
            }
            None => {
                sh.fds.remove(&0);
            }
        }
        let results = match finished {
            Some(results) => results,
            None => joined.await,
        };
        lastpipe_status = Some(done);
        return finish_pipeline(sh, results, lastpipe_status);
    }
    let results = join_all(tasks).await;
    finish_pipeline(sh, results, lastpipe_status.take())
}

fn finish_pipeline(sh: &mut Shell, results: Vec<Status>, last: Option<Status>) -> Status {
    let mut statuses = Vec::new();
    for result in results {
        statuses.push(result?);
    }
    if let Some(last) = last {
        statuses.push(last?);
    }
    let mut status = statuses.last().copied().unwrap_or(0);
    if sh.options.pipefail
        && let Some(failed) = statuses.iter().rev().find(|s| **s != 0)
    {
        status = *failed;
    }
    sh.pipestatus = statuses;
    Ok(status)
}

mod assign;
mod command;
pub mod lookup;
mod redirect;

pub use assign::{
    Index, assign_array, assign_element, assign_scalar, capture, function_sub, process_sub,
    resolve_nameref, set_value, split_element, subscript,
};
pub use command::{
    Expanded, HostOutcome, call_function, exec_command, nest, run_program, run_program_with_path,
    run_refused_builtin,
};
pub use lookup::{
    ExecOutcome, NotRunnableReason, Runnable, execute_request, lookup_all_runnable,
    lookup_first_runnable, resolve_and_execute,
};
pub use redirect::{
    BROKEN_PIPE, absolute, flush_all, normalize, read_whole, read_whole_terminal, sync_path,
    write_or_die,
};
