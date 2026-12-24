//! Simple command, compound command, function call, and host-program dispatch.

use super::assign::*;
use super::redirect::*;
use super::*;

// ---------------------------------------------------------------------------
// Commands
// ---------------------------------------------------------------------------

pub fn exec_command<'b>(ctx: &'b Ctx<'_>, sh: &'b mut Shell, command: &'b Command) -> Exec<'b> {
    Box::pin(async move {
        // Taken here, so a compound command's body and a command's own words never see them.
        let staged = std::mem::take(&mut sh.exec.stage_input);
        let terminal_stage = std::mem::take(&mut sh.exec.terminal_stage);
        // After `set -n` the line is read and nothing more runs, as bash does.
        if sh.options.noexec {
            return Ok(0);
        }
        match command {
            Command::Simple(simple) => exec_simple(ctx, sh, simple, staged, terminal_stage).await,
            Command::Function(def) => {
                if sh.readonly_functions.contains(&def.name) {
                    sh.error_line(&format!("{}: readonly function", def.name))
                        .await?;
                    return Ok(1);
                }
                sh.functions.insert(def.name.clone(), Rc::clone(def));
                Ok(0)
            }
            Command::Compound(compound, redirects) => {
                let saved = match apply_redirects(ctx, sh, redirects).await? {
                    Ok(saved) => saved,
                    Err(status) => return Ok(status),
                };
                let result = exec_compound(ctx, sh, compound).await;
                let written = restore(sh, saved).await?;
                if written { result } else { result.map(|_| 1) }
            }
        }
    })
}

pub(super) fn exec_compound<'b>(
    ctx: &'b Ctx<'_>,
    sh: &'b mut Shell,
    compound: &'b CompoundCommand,
) -> Exec<'b> {
    Box::pin(async move {
        nest(ctx, sh)?;
        let status = exec_compound_inner(ctx, sh, compound).await;
        sh.nesting = sh.nesting.saturating_sub(1);
        status
    })
}

/// Open one more level of nesting, or end the line when the budget is spent.
pub fn nest(ctx: &Ctx<'_>, sh: &mut Shell) -> Result<(), Flow> {
    if sh.nesting >= ctx.limits.nesting {
        return Err(Flow::Fatal(Fatal::Budget(
            crate::syntax::BudgetKey::Nesting,
            u64::from(ctx.limits.nesting),
        )));
    }
    sh.nesting = sh.nesting.saturating_add(1);
    Ok(())
}

pub(super) fn exec_compound_inner<'b>(
    ctx: &'b Ctx<'_>,
    sh: &'b mut Shell,
    compound: &'b CompoundCommand,
) -> Exec<'b> {
    Box::pin(async move {
        match compound {
            CompoundCommand::Brace(list) => exec_list(ctx, sh, list).await,
            CompoundCommand::Subshell(list) => {
                let mut child = sh.fork();
                // A subshell is outside every loop of its parent: `break` there only says so.
                child.loop_depth = 0;
                let result = exec_list(ctx, &mut child, list).await;
                let status = match result {
                    Ok(status) => Ok(status),
                    Err(flow) => subshell_status(flow),
                };
                flush_all(&mut child).await?;
                child.fds.clear();
                let status = status?;
                sh.last_status = status;
                Ok(status)
            }
            CompoundCommand::If {
                branches,
                otherwise,
            } => {
                for (condition, body) in branches {
                    let outer = sh.in_condition;
                    sh.in_condition = true;
                    let tested = exec_list(ctx, sh, condition).await;
                    sh.in_condition = outer;
                    if tested? == 0 {
                        return exec_list(ctx, sh, body).await;
                    }
                }
                match otherwise {
                    Some(body) => exec_list(ctx, sh, body).await,
                    None => {
                        sh.last_status = 0;
                        Ok(0)
                    }
                }
            }
            CompoundCommand::While {
                until,
                condition,
                body,
            } => {
                let mut status = 0;
                sh.loop_depth = sh.loop_depth.saturating_add(1);
                let result: Status = async {
                    loop {
                        io::checkpoint(&sh.hub).await?;
                        let outer = sh.in_condition;
                        sh.in_condition = true;
                        let tested = exec_list(ctx, sh, condition).await;
                        sh.in_condition = outer;
                        let tested = match tested {
                            Ok(code) => code,
                            Err(Flow::Break(n)) => {
                                if n > 1 {
                                    return Err(Flow::Break(n.saturating_sub(1)));
                                }
                                // A break in the condition leaves the loop with 0, whatever its own status.
                                sh.exec.break_status = None;
                                break;
                            }
                            Err(Flow::Continue(n)) => {
                                if n > 1 {
                                    return Err(Flow::Continue(n.saturating_sub(1)));
                                }
                                continue;
                            }
                            Err(flow) => return Err(flow),
                        };
                        if (tested == 0) == *until {
                            break;
                        }
                        // An iteration is a run of the body; the last test that ends the loop is not one.
                        sh.hub.borrow_mut().count_iteration()?;
                        match exec_list(ctx, sh, body).await {
                            Ok(code) => status = code,
                            Err(Flow::Break(n)) => {
                                if n > 1 {
                                    return Err(Flow::Break(n.saturating_sub(1)));
                                }
                                status = sh.exec.break_status.take().unwrap_or(0);
                                break;
                            }
                            Err(Flow::Continue(n)) => {
                                if n > 1 {
                                    return Err(Flow::Continue(n.saturating_sub(1)));
                                }
                            }
                            Err(flow) => return Err(flow),
                        }
                    }
                    Ok(status)
                }
                .await;
                sh.loop_depth = sh.loop_depth.saturating_sub(1);
                let status = result?;
                sh.last_status = status;
                Ok(status)
            }
            CompoundCommand::For {
                name,
                words,
                body,
                span,
            } => {
                sh.lineno = ctx.line_of(span.start);
                let items = match words {
                    Some(words) => match expand::expand_words(ctx, sh, words).await {
                        Ok(items) => items,
                        Err(Flow::CommandFailed(code)) => return Ok(code),
                        Err(flow) => return Err(flow),
                    },
                    None => sh.positional.clone(),
                };
                if !is_name(name) {
                    sh.error_line(&format!("`{name}': not a valid identifier"))
                        .await?;
                    sh.last_status = 1;
                    return Ok(1);
                }
                run_for(ctx, sh, name, items, body).await
            }
            CompoundCommand::Select {
                name,
                words,
                body,
                span,
            } => {
                sh.lineno = ctx.line_of(span.start);
                let items = match words {
                    Some(words) => expand::expand_words(ctx, sh, words).await?,
                    None => sh.positional.clone(),
                };
                builtins::run_select(ctx, sh, name, items, body).await
            }
            CompoundCommand::ArithFor {
                init,
                test,
                step,
                body,
                span,
            } => {
                sh.lineno = ctx.line_of(span.start);
                if let Some(word) = init {
                    let text = expand_single(ctx, sh, word, Mode::Single).await?;
                    eval_arith(ctx, sh, &text).await?;
                }
                let mut status = 0;
                sh.loop_depth = sh.loop_depth.saturating_add(1);
                let result: Status = async {
                    loop {
                        io::checkpoint(&sh.hub).await?;
                        if let Some(word) = test {
                            let text = expand_single(ctx, sh, word, Mode::Single).await?;
                            if eval_arith(ctx, sh, &text).await? == 0 {
                                break;
                            }
                        }
                        sh.hub.borrow_mut().count_iteration()?;
                        match exec_list(ctx, sh, body).await {
                            Ok(code) => status = code,
                            Err(Flow::Break(n)) => {
                                if n > 1 {
                                    return Err(Flow::Break(n.saturating_sub(1)));
                                }
                                status = sh.exec.break_status.take().unwrap_or(0);
                                break;
                            }
                            Err(Flow::Continue(n)) => {
                                if n > 1 {
                                    return Err(Flow::Continue(n.saturating_sub(1)));
                                }
                            }
                            Err(flow) => return Err(flow),
                        }
                        if let Some(word) = step {
                            let text = expand_single(ctx, sh, word, Mode::Single).await?;
                            eval_arith(ctx, sh, &text).await?;
                        }
                    }
                    Ok(status)
                }
                .await;
                sh.loop_depth = sh.loop_depth.saturating_sub(1);
                let status = result?;
                sh.last_status = status;
                Ok(status)
            }
            CompoundCommand::Case { word, arms } => {
                let subject = expand_single(ctx, sh, word, Mode::Single).await?;
                let nocase = sh.options.shopt("nocasematch");
                let mut status = 0;
                let mut index = 0usize;
                let mut falling = false;
                while let Some(arm) = arms.get(index) {
                    let mut matched = falling;
                    if !matched {
                        for pattern in &arm.patterns {
                            let compiled = expand::compile_pattern(ctx, sh, pattern).await?;
                            let options = super::super::pattern::MatchOptions {
                                nocase,
                                ..Default::default()
                            };
                            if compiled.matches(&subject, options) {
                                matched = true;
                                break;
                            }
                        }
                    }
                    if matched {
                        // An empty arm runs nothing, and its status is 0.
                        status = if arm.body.items.is_empty() {
                            0
                        } else {
                            exec_list(ctx, sh, &arm.body).await?
                        };
                        match arm.end {
                            CaseEnd::Break => break,
                            CaseEnd::FallThrough => {
                                falling = true;
                            }
                            CaseEnd::Continue => {
                                falling = false;
                            }
                        }
                    } else {
                        falling = false;
                    }
                    index = index.saturating_add(1);
                }
                sh.last_status = status;
                Ok(status)
            }
            CompoundCommand::Arith(word, span) => {
                sh.lineno = ctx.line_of(span.start);
                let text = expand_single(ctx, sh, word, Mode::Single).await?;
                if sh.options.xtrace {
                    let line = format!("(({text}))");
                    trace(sh, &line).await?;
                }
                let value = match eval_arith(ctx, sh, &text).await {
                    Ok(value) => value,
                    Err(Flow::Discard(code)) => {
                        sh.last_status = code;
                        return Ok(code);
                    }
                    Err(flow) => return Err(flow),
                };
                let status = i32::from(value == 0);
                sh.last_status = status;
                Ok(status)
            }
            CompoundCommand::Cond(expr, span) => {
                sh.lineno = ctx.line_of(span.start);
                let status = super::super::test::eval_cond(ctx, sh, expr).await?;
                sh.last_status = status;
                Ok(status)
            }
        }
    })
}

pub(super) async fn run_for(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    items: Vec<String>,
    body: &List,
) -> Status {
    let mut status = 0;
    sh.loop_depth = sh.loop_depth.saturating_add(1);
    let result: Status = async {
        for item in items {
            sh.hub.borrow_mut().count_iteration()?;
            io::checkpoint(&sh.hub).await?;
            // A nameref loop variable is pointed at each word in turn.
            let assigned = if sh.vars.get(name).is_some_and(|v| v.has(vars::NAMEREF)) {
                set_value(sh, name, Value::Scalar(item))
            } else {
                assign_scalar(sh, name, item, false).await
            };
            if let Err(flow) = assigned {
                if let Flow::CommandFailed(code) = flow {
                    return Ok(code);
                }
                return Err(flow);
            }
            match exec_list(ctx, sh, body).await {
                Ok(code) => status = code,
                Err(Flow::Break(n)) => {
                    if n > 1 {
                        return Err(Flow::Break(n.saturating_sub(1)));
                    }
                    if let Some(code) = sh.exec.break_status.take() {
                        status = code;
                    }
                    break;
                }
                Err(Flow::Continue(n)) => {
                    if n > 1 {
                        return Err(Flow::Continue(n.saturating_sub(1)));
                    }
                }
                Err(flow) => return Err(flow),
            }
        }
        Ok(status)
    }
    .await;
    sh.loop_depth = sh.loop_depth.saturating_sub(1);
    let status = result?;
    sh.last_status = status;
    Ok(status)
}

// ---------------------------------------------------------------------------
// Simple commands
// ---------------------------------------------------------------------------

/// Run a simple command. `staged` says a pipeline gave it its input, as a stage after the first.
pub(super) async fn exec_simple(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    simple: &SimpleCommand,
    staged: bool,
    terminal_stage: bool,
) -> Status {
    sh.lineno = ctx.line_of(simple.span.start);
    sh.hub.borrow_mut().tick();
    match exec_simple_inner(ctx, sh, simple, staged, terminal_stage).await {
        Ok(status) => {
            sh.last_status = status;
            Ok(status)
        }
        Err(Flow::CommandFailed(status)) => {
            sh.last_status = status;
            Ok(status)
        }
        Err(flow) => Err(flow),
    }
}

/// An argument after expansion: plain fields, or an assignment for a declaration builtin.
pub enum Expanded {
    Field(String),
    Assign(Assignment),
}

pub(super) async fn exec_simple_inner(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    simple: &SimpleCommand,
    staged: bool,
    terminal_stage: bool,
) -> Status {
    sh.exec.last_sub_status = None;
    // Words first; assignments to declaration builtins are kept whole.
    let mut args: Vec<Expanded> = Vec::new();
    let mut declaration_name = None;
    for arg in &simple.words {
        match arg {
            Arg::Word(word) => {
                for field in expand_fields(ctx, sh, word).await? {
                    args.push(Expanded::Field(field));
                }
            }
            Arg::Assign(assignment) => {
                if declaration_name.is_none() {
                    declaration_name = first_field(&args);
                }
                args.push(Expanded::Assign(assignment.clone()));
            }
        }
    }
    let name = first_field(&args);
    let Some(name) = name else {
        return assignment_only(ctx, sh, simple).await;
    };
    // A declaration builtin's assignments only stay assignments if it is one.
    let words: Vec<String> = args
        .iter()
        .map(|arg| match arg {
            Expanded::Field(text) => text.clone(),
            Expanded::Assign(assignment) => assignment_text(assignment),
        })
        .collect();
    if let Some((construct, reason)) = crate::syntax::REFUSED
        .iter()
        .find(|(refused, _)| *refused == name)
    {
        sh.error_line(&format!("{construct}: refused: {reason}"))
            .await?;
        return Err(Flow::Exit(2));
    }
    // Redirections are expanded before the temporary assignments, as bash orders them.
    sh.exec.defer_writes = writes_nothing_else(sh, &name, &words, &simple.redirects);
    let applied = apply_redirects(ctx, sh, &simple.redirects).await;
    sh.exec.defer_writes = false;
    let saved = match applied {
        Ok(Ok(saved)) => saved,
        Ok(Err(status)) => return Ok(status),
        Err(flow) => return Err(flow),
    };
    // Temporary assignments, visible to this command only.
    let temporary = !simple.assignments.is_empty();
    if temporary {
        sh.vars.scopes.push(vars::Scope::default());
        for assignment in &simple.assignments {
            if let Err(flow) = perform_assignment(ctx, sh, assignment, true).await {
                sh.vars.scopes.pop();
                restore(sh, saved).await?;
                return Err(flow);
            }
        }
    }
    if sh.options.xtrace {
        let mut line: Vec<String> = Vec::new();
        for assignment in &simple.assignments {
            let value = sh.get_var(&assignment.name).unwrap_or_default();
            line.push(format!("{}={}", assignment.name, quote::trace(&value)));
        }
        line.extend(words.iter().map(|w| quote::trace(w)));
        trace(sh, &line.join(" ")).await?;
    }
    // The mark is this command's alone: whatever it runs sets its own, and the outer one returns.
    let piped = directly_connected(&saved, staged);
    let outer = std::mem::replace(&mut sh.exec.piped, piped);
    let terminal_capture = terminal_stage
        && !saved.previous.iter().any(|(fd, _)| *fd == 1)
        && matches!(sh.fds.get(&1), Some(Fd::Terminal(Stream::Stdout)))
        && !sh.functions.contains_key(&name)
        && sh.programs.get(&name) == Some(&ProgramKind::Library);
    let outer_capture = std::mem::replace(&mut sh.exec.terminal_capture, terminal_capture);
    let last_arg = words.last().cloned();
    let mut result = dispatch(ctx, sh, &name, words, args).await;
    sh.exec.terminal_capture = outer_capture;
    sh.exec.piped = outer;
    if !sh.exec.pending_outputs.is_empty()
        && let Err(flow) = run_pending_outputs(ctx, sh).await
    {
        result = Err(flow);
    }
    let restored = restore(sh, saved).await;
    if temporary && let Some(scope) = sh.vars.scopes.pop() {
        // In posix mode a special builtin's temporary assignments stay, as bash keeps them.
        if sh.options.posix && builtins::is_special(&name) {
            keep_assignments(sh, scope)?;
        }
    }
    // `$_` is the last argument of the command before.
    if let Some(last) = last_arg {
        set_value(sh, "_", Value::Scalar(last))?;
    }
    if restored? { result } else { result.map(|_| 1) }
}

/// A temporary scope's values, bound where plain assignments would bind them.
pub(super) fn keep_assignments(sh: &mut Shell, scope: vars::Scope) -> Result<(), Flow> {
    for (name, var) in scope.vars {
        if let Some(Var {
            value: Some(value), ..
        }) = var
        {
            set_value(sh, &name, value)?;
        }
    }
    Ok(())
}

/// Whether a simple command's standard input is directly connected: what its own redirections
/// made of descriptor 0 when they touched it, else the pipeline stage it is.
pub(super) fn directly_connected(saved: &Saved, staged: bool) -> bool {
    saved.input.unwrap_or(staged)
}

pub(super) fn first_field(args: &[Expanded]) -> Option<String> {
    args.first().map(|arg| match arg {
        Expanded::Field(text) => text.clone(),
        Expanded::Assign(assignment) => assignment_text(assignment),
    })
}

pub(super) fn assignment_text(assignment: &Assignment) -> String {
    let mut text = assignment.name.clone();
    if assignment.append {
        text.push('+');
    }
    text.push('=');
    if let AssignValue::Scalar(word) = &assignment.value {
        text.push_str(&word.static_text().unwrap_or_default());
    }
    text
}

pub(super) async fn dispatch(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    words: Vec<String>,
    args: Vec<Expanded>,
) -> Status {
    if let Some(def) = sh.functions.get(name).cloned()
        && (!builtins::is_special(name) || !sh.options.posix)
    {
        return call_function(ctx, sh, &def, words).await;
    }
    if sh.refused_builtins.contains(name) {
        return run_refused_builtin(ctx, sh, name, words).await;
    }
    if builtins::is_builtin(name) {
        return builtins::run(ctx, sh, name, words, args).await;
    }
    run_program(ctx, sh, name, words).await
}

/// The status a refused special builtin ends its shell with, whatever its lookup answered.
pub const REFUSED_SPECIAL_STATUS: i32 = 126;

/// A builtin its caller may not run: looked up on `PATH` as a word the caller lacks, `.` as `source`.
/// A special builtin then ends the shell that runs it, so no check it steers is passed.
pub async fn run_refused_builtin(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    words: Vec<String>,
) -> Status {
    let looked_up = if name == "." { "source" } else { name };
    let status = run_program(ctx, sh, looked_up, words).await?;
    if builtins::is_special(name) {
        return Err(Flow::Exit(REFUSED_SPECIAL_STATUS));
    }
    Ok(status)
}

/// Dispatch to the injected library program runner, if one was configured.
pub async fn run_library(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    words: Vec<String>,
) -> Result<Option<i32>, Flow> {
    match ctx.library {
        Some(runner) => runner(ctx, sh, name, words).await,
        None => Ok(None),
    }
}

/// Outcome of feeding a started host program or `Execute` request to completion.
pub enum HostOutcome {
    Ran(i32),
    Refused { status: i32, message: String },
    TimedOut,
}

/// Run a program the host runs: feed it standard input a chunk at a time, and write what it
/// writes, until it exits or is refused. A host that answers a feed with anything else ends it.
/// A program whose host says it reads no `input` is fed none: its input stays for the next reader.
/// One left before the host ended it is dropped, so the host holds nothing for it.
pub async fn run_host_outcome(
    sh: &mut Shell,
    name: &str,
    program: RequestKey,
    input: bool,
) -> Result<HostOutcome, Flow> {
    let mut ended = false;
    let outcome = feed_to_its_end(sh, name, &program, input, &mut ended).await;
    // A fatal end is the line's own, and the host lets go of every program with the line.
    if !ended && !matches!(outcome, Err(Flow::Fatal(_))) {
        let key = sh.key();
        io::host_call(&sh.hub, key, Request::Drop { program }).await?;
    }
    outcome
}

/// The loop of [`run_host_outcome`]. `ended` is set as soon as the host has answered the last of
/// the program, before its last bytes are written.
async fn feed_to_its_end(
    sh: &mut Shell,
    name: &str,
    program: &RequestKey,
    input: bool,
    ended: &mut bool,
) -> Result<HostOutcome, Flow> {
    let mut eof = !input;
    loop {
        let data = if eof {
            Vec::new()
        } else {
            match sh.read_fd_chunk(0).await? {
                Ok(Some(chunk)) => chunk,
                Ok(None) => {
                    eof = true;
                    Vec::new()
                }
                Err(error) => {
                    sh.error_text(&format!("{name}: -: {}\n", error.message()))
                        .await?;
                    return Ok(HostOutcome::Ran(1));
                }
            }
        };
        let key = sh.key();
        let feed = Request::Feed {
            program: program.clone(),
            data,
            eof,
        };
        let reply = io::host_call(&sh.hub, key, feed).await?;
        *ended = !matches!(reply, Reply::Output { status: None, .. });
        match reply {
            Reply::Output {
                stdout,
                stderr,
                status,
            } => {
                if !stdout.is_empty() {
                    write_or_die(sh, 1, &stdout).await?;
                    io::checkpoint(&sh.hub).await?;
                }
                if !stderr.is_empty() {
                    write_or_die(sh, 2, &stderr).await?;
                }
                if let Some(status) = status {
                    return Ok(HostOutcome::Ran(status));
                }
            }
            Reply::Refused { status, message } => {
                return Ok(HostOutcome::Refused { status, message });
            }
            Reply::TimedOut => {
                return Ok(HostOutcome::TimedOut);
            }
            _ => {
                sh.error_text(&format!("{name}: the host ended the program\n"))
                    .await?;
                return Ok(HostOutcome::Ran(1));
            }
        }
    }
}

pub async fn run_program(ctx: &Ctx<'_>, sh: &mut Shell, name: &str, words: Vec<String>) -> Status {
    run_program_with_path(ctx, sh, name, words, false).await
}

pub async fn run_program_with_path(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    words: Vec<String>,
    use_default_path: bool,
) -> Status {
    match super::lookup::resolve_and_execute(ctx, sh, name, words, use_default_path).await? {
        super::lookup::ExecOutcome::Ran(status) => Ok(status),
        super::lookup::ExecOutcome::Refused { status, message } => {
            sh.error_line(&format!("{name}: {message}")).await?;
            Ok(status)
        }
        super::lookup::ExecOutcome::NotRunnable(reason) => {
            sh.error_line(&format!("{name}: {}", reason.message()))
                .await?;
            Ok(126)
        }
        super::lookup::ExecOutcome::NotFound => {
            if name.contains('/') {
                sh.error_line(&format!("{name}: No such file or directory"))
                    .await?;
                Ok(127)
            } else {
                not_found(sh, name).await
            }
        }
    }
}

pub(super) async fn not_found(sh: &mut Shell, name: &str) -> Status {
    sh.error_line(&format!("{name}: command not found")).await?;
    Ok(127)
}

pub async fn call_function(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    def: &Rc<crate::syntax::ast::FunctionDef>,
    words: Vec<String>,
) -> Status {
    if sh.function_depth >= ctx.limits.function_depth {
        return Err(Flow::Fatal(Fatal::Budget(
            crate::syntax::BudgetKey::FunctionDepth,
            u64::from(ctx.limits.function_depth),
        )));
    }
    if let Some(limit) = sh
        .get_var("FUNCNEST")
        .and_then(|v| v.parse::<u32>().ok())
        .filter(|n| *n > 0)
        && sh.function_depth >= limit
    {
        sh.error_line(&format!(
            "{}: maximum function nesting level exceeded ({limit})",
            def.name
        ))
        .await?;
        return Err(Flow::Exit(1));
    }
    let mut args = words.into_iter();
    args.next();
    let saved_positional = std::mem::replace(&mut sh.positional, args.collect());
    let lineno = sh.lineno;
    sh.frames.push((def.name.clone(), lineno));
    publish_call_stack(sh);
    sh.vars.scopes.push(vars::Scope::default());
    sh.function_depth = sh.function_depth.saturating_add(1);
    let saved_loop = std::mem::replace(&mut sh.loop_depth, 0);
    let result = exec_command(ctx, sh, &def.body).await;
    let fn_depth = sh.function_depth;
    while let Some((_, saved)) = sh.local_options.pop_if(|(depth, _)| *depth == fn_depth) {
        for (name, on) in saved {
            if let Some(flag) = sh.options.set_option(name) {
                *flag = on;
            }
        }
    }
    sh.loop_depth = saved_loop;
    sh.function_depth = sh.function_depth.saturating_sub(1);
    sh.vars.scopes.pop();
    sh.frames.pop();
    publish_call_stack(sh);
    sh.positional = saved_positional;
    match result {
        Ok(status) => Ok(status),
        Err(Flow::Return(status)) => {
            sh.last_status = status;
            Ok(status)
        }
        Err(Flow::Break(_) | Flow::Continue(_)) => Ok(0),
        Err(flow) => Err(flow),
    }
}

/// `FUNCNAME` and `BASH_LINENO` as global arrays, innermost call first, unset at top level.
pub(super) fn publish_call_stack(sh: &mut Shell) {
    if sh.frames.is_empty() {
        sh.vars.global.remove("FUNCNAME");
        sh.vars.global.remove("BASH_LINENO");
        return;
    }
    let mut names = BTreeMap::new();
    let mut lines = BTreeMap::new();
    for (index, (name, line)) in (0_i64..).zip(sh.frames.iter().rev()) {
        names.insert(index, name.clone());
        lines.insert(index, line.to_string());
    }
    for (var, map) in [("FUNCNAME", names), ("BASH_LINENO", lines)] {
        sh.vars.global.insert(
            var.to_owned(),
            Var {
                value: Some(Value::Indexed(map)),
                attrs: vars::INDEXED,
            },
        );
    }
}

/// A command of assignments alone: they persist, and its status is the last substitution's.
pub(super) async fn assignment_only(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    simple: &SimpleCommand,
) -> Status {
    let mut failed = None;
    for assignment in &simple.assignments {
        if sh.options.xtrace {
            // Traced after the value is known.
        }
        let target = resolve_nameref(sh, &assignment.name);
        let readonly = sh.vars.get(&target).is_some_and(|v| v.has(vars::READONLY));
        match perform_assignment(ctx, sh, assignment, false).await {
            Ok(()) => {}
            // Bash abandons the rest of the line after an assignment to a read-only variable.
            Err(Flow::CommandFailed(_) | Flow::Return(_)) if readonly => {
                return Err(Flow::Discard(1));
            }
            Err(Flow::CommandFailed(code)) => {
                failed = Some(code);
                break;
            }
            Err(flow) => return Err(flow),
        }
        if sh.options.xtrace {
            let value = trace_value(sh, assignment);
            trace(
                sh,
                &format!(
                    "{}{}={}",
                    assignment.name,
                    if assignment.append { "+" } else { "" },
                    value
                ),
            )
            .await?;
        }
    }
    // A command with no name has no last argument, so bash leaves `$_` empty.
    set_value(sh, "_", Value::Scalar(String::new()))?;
    let saved = match apply_redirects(ctx, sh, &simple.redirects).await? {
        Ok(saved) => saved,
        Err(status) => return Ok(status),
    };
    restore(sh, saved).await?;
    if let Some(code) = failed {
        return Ok(code);
    }
    Ok(sh.exec.last_sub_status.unwrap_or(0))
}

pub(super) fn trace_value(sh: &Shell, assignment: &Assignment) -> String {
    match &assignment.value {
        AssignValue::Scalar(_) => quote::trace(&sh.get_var(&assignment.name).unwrap_or_default()),
        AssignValue::Array(_) => {
            let values = expand::array_values(sh, &assignment.name);
            format!(
                "({})",
                values
                    .iter()
                    .map(|v| quote::trace(v))
                    .collect::<Vec<_>>()
                    .join(" ")
            )
        }
    }
}

pub async fn trace(sh: &mut Shell, text: &str) -> Result<(), Flow> {
    let ps4 = sh.get_var("PS4").unwrap_or_else(|| "+ ".to_owned());
    let first = ps4.chars().next().map(String::from).unwrap_or_default();
    let mut prefix = String::new();
    for _ in 0..sh.subshell_trace_level() {
        prefix.push_str(&first);
    }
    prefix.push_str(&ps4);
    sh.error_text(&format!("{prefix}{text}\n")).await?;
    Ok(())
}

impl Shell {
    fn subshell_trace_level(&self) -> u32 {
        self.sub_depth
    }
}
