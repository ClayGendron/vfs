//! Shell control, option, lookup, and job builtins: `shift`, `getopts`, `set`, `shopt`, `type`, `command`, `wait`, and `select`.

use super::*;

// ---------------------------------------------------------------------------
// Positional parameters and options
// ---------------------------------------------------------------------------

pub(super) async fn shift(sh: &mut Shell, args: &[String]) -> Status {
    let count = match args.first() {
        Some(text) => match text.parse::<i64>() {
            Ok(n) if n >= 0 => usize::try_from(n).unwrap_or(usize::MAX),
            Ok(_) => {
                err(sh, "shift", &format!("{text}: shift count out of range")).await?;
                return Ok(1);
            }
            Err(_) => {
                err(sh, "shift", &format!("{text}: numeric argument required")).await?;
                return Ok(2);
            }
        },
        None => 1,
    };
    if count > sh.positional.len() {
        if sh.options.shopt("shift_verbose") {
            err(sh, "shift", &format!("{count}: shift count out of range")).await?;
        }
        return Ok(1);
    }
    sh.positional.drain(..count);
    Ok(0)
}

pub(super) async fn getopts(sh: &mut Shell, args: &[String]) -> Status {
    let Some((mut args, operands)) = options(sh, "getopts", &GETOPTS_OPTIONS, args).await? else {
        return Ok(2);
    };
    args.extend(operands);
    let args = args.as_slice();
    let (Some(spec), Some(name)) = (args.first().cloned(), args.get(1).cloned()) else {
        err(sh, "getopts", "usage: getopts optstring name [arg ...]").await?;
        return Ok(2);
    };
    let params: Vec<String> = if args.len() > 2 {
        args.get(2..).unwrap_or_default().to_vec()
    } else {
        sh.positional.clone()
    };
    let silent = spec.starts_with(':');
    let spec_chars: Vec<char> = spec.trim_start_matches(':').chars().collect();
    let mut optind: usize = sh
        .get_var("OPTIND")
        .and_then(|v| v.parse().ok())
        .unwrap_or(1)
        .max(1);
    if sh.getopts_char > 0 && optind != sh.getopts_optind {
        sh.getopts_char = 0;
    }
    let finish = |sh: &mut Shell, optind: usize| {
        sh.getopts_optind = optind;
        sh.set_plain("OPTIND", &optind.to_string());
    };
    let Some(current) = params.get(optind.saturating_sub(1)).cloned() else {
        sh.getopts_char = 0;
        finish(sh, optind);
        assign_scalar(sh, &name, "?".to_owned(), false).await?;
        return Ok(1);
    };
    if sh.getopts_char == 0 {
        if current == "--" {
            sh.getopts_char = 0;
            finish(sh, optind.saturating_add(1));
            assign_scalar(sh, &name, "?".to_owned(), false).await?;
            return Ok(1);
        }
        if !current.starts_with('-') || current == "-" {
            finish(sh, optind);
            assign_scalar(sh, &name, "?".to_owned(), false).await?;
            return Ok(1);
        }
        sh.getopts_char = 1;
    }
    let chars: Vec<char> = current.chars().collect();
    let Some(&option) = chars.get(sh.getopts_char) else {
        sh.getopts_char = 0;
        finish(sh, optind.saturating_add(1));
        return Box::pin(getopts(sh, args)).await;
    };
    sh.getopts_char = sh.getopts_char.saturating_add(1);
    let at_end = sh.getopts_char >= chars.len();
    if at_end {
        sh.getopts_char = 0;
        optind = optind.saturating_add(1);
    }
    let position = spec_chars.iter().position(|c| *c == option && *c != ':');
    match position {
        None => {
            finish(sh, optind);
            if silent {
                assign_scalar(sh, &name, "?".to_owned(), false).await?;
                set_value(sh, "OPTARG", Value::Scalar(option.to_string()))?;
            } else {
                getopts_complain(sh, &format!("illegal option -- {}", option)).await?;
                assign_scalar(sh, &name, "?".to_owned(), false).await?;
                sh.vars.unset("OPTARG");
            }
            Ok(0)
        }
        Some(at) => {
            let takes_argument = spec_chars.get(at.saturating_add(1)) == Some(&':');
            if takes_argument {
                let argument = if !at_end {
                    let rest: String = chars
                        .get(sh.getopts_char..)
                        .unwrap_or_default()
                        .iter()
                        .collect();
                    sh.getopts_char = 0;
                    optind = optind.saturating_add(1);
                    Some(rest)
                } else {
                    let value = params.get(optind.saturating_sub(1)).cloned();
                    if value.is_some() {
                        optind = optind.saturating_add(1);
                    }
                    value
                };
                finish(sh, optind);
                match argument {
                    Some(argument) => {
                        set_value(sh, "OPTARG", Value::Scalar(argument))?;
                        assign_scalar(sh, &name, option.to_string(), false).await?;
                    }
                    None => {
                        if silent {
                            assign_scalar(sh, &name, ":".to_owned(), false).await?;
                            set_value(sh, "OPTARG", Value::Scalar(option.to_string()))?;
                        } else {
                            getopts_complain(
                                sh,
                                &format!("option requires an argument -- {}", option),
                            )
                            .await?;
                            assign_scalar(sh, &name, "?".to_owned(), false).await?;
                            sh.vars.unset("OPTARG");
                        }
                    }
                }
            } else {
                finish(sh, optind);
                assign_scalar(sh, &name, option.to_string(), false).await?;
                sh.vars.unset("OPTARG");
            }
            Ok(0)
        }
    }
}

/// A getopts diagnostic, named by `$0` as bash names it, and silenced by `OPTERR=0`.
pub(super) async fn getopts_complain(sh: &mut Shell, message: &str) -> Result<(), Flow> {
    if sh.get_var("OPTERR").is_some_and(|v| v.trim() == "0") {
        return Ok(());
    }
    let text = format!("{}: {message}\n", sh.arg0);
    sh.error_text(&text).await?;
    Ok(())
}

pub(super) async fn set(sh: &mut Shell, args: &[String]) -> Status {
    if args.is_empty() {
        let mut lines = String::new();
        for name in sh.vars.names() {
            if let Some(var) = sh.vars.get(&name)
                && let Some(Value::Scalar(text)) = &var.value
            {
                lines.push_str(&format!("{}={}\n", name, quote::trace(text)));
            }
        }
        out(sh, &lines).await?;
        return Ok(0);
    }
    let mut index = 0;
    while let Some(arg) = args.get(index) {
        index = index.saturating_add(1);
        if arg == "--" {
            sh.positional = args.get(index..).unwrap_or_default().to_vec();
            return Ok(0);
        }
        if arg == "-" {
            sh.options.xtrace = false;
            sh.options.verbose = false;
            if index < args.len() {
                sh.positional = args.get(index..).unwrap_or_default().to_vec();
            }
            return Ok(0);
        }
        let (on, flags) = match arg.strip_prefix('-') {
            Some(flags) => (true, flags),
            None => match arg.strip_prefix('+') {
                Some(flags) => (false, flags),
                None => {
                    sh.positional = args
                        .get(index.saturating_sub(1)..)
                        .unwrap_or_default()
                        .to_vec();
                    return Ok(0);
                }
            },
        };
        for flag in flags.chars() {
            if flag == 'o' {
                match args.get(index) {
                    Some(name) => {
                        index = index.saturating_add(1);
                        match sh.options.set_option(name) {
                            Some(slot) => *slot = on,
                            None => {
                                err(sh, "set", &format!("{name}: invalid option name")).await?;
                                return Ok(2);
                            }
                        }
                    }
                    None => {
                        list_set_options(sh, on).await?;
                    }
                }
                continue;
            }
            match Options::letter_name(flag).and_then(|name| sh.options.set_option(name)) {
                Some(slot) => *slot = on,
                None => {
                    if flag != 'H' {
                        err(sh, "set", &format!("-{flag}: invalid option")).await?;
                        return Ok(2);
                    }
                }
            }
        }
    }
    Ok(0)
}

pub(super) async fn list_set_options(sh: &mut Shell, verbose: bool) -> Result<(), Flow> {
    let mut lines = String::new();
    for name in Options::set_names() {
        let on = sh.options.get_set_option(name).unwrap_or(false);
        if verbose {
            lines.push_str(&format!(
                "{:<15}\t{}\n",
                name,
                if on { "on" } else { "off" }
            ));
        } else {
            lines.push_str(&format!("set {}o {}\n", if on { "-" } else { "+" }, name));
        }
    }
    out(sh, &lines).await
}

pub(super) async fn shopt(sh: &mut Shell, args: &[String]) -> Status {
    let Some((flags, names)) = options(sh, "shopt", &SHOPT_OPTIONS, args).await? else {
        return Ok(2);
    };
    let mut set_on = None;
    let mut quiet = false;
    let mut print = false;
    let mut set_style = false;
    for flag in &flags {
        match flag.as_str() {
            "-s" => set_on = Some(true),
            "-u" => set_on = Some(false),
            "-q" => quiet = true,
            "-p" => print = true,
            "-o" => set_style = true,
            _ => {}
        }
    }
    let mut status = 0;
    if set_style {
        for name in &names {
            match set_on {
                Some(on) => match sh.options.set_option(name) {
                    Some(slot) => *slot = on,
                    None => {
                        err(sh, "shopt", &format!("{name}: invalid option name")).await?;
                        status = 1;
                    }
                },
                None => {
                    let on = sh.options.get_set_option(name);
                    match on {
                        Some(on) => {
                            if !quiet {
                                let text = if print {
                                    format!("set {}o {}\n", if on { "-" } else { "+" }, name)
                                } else {
                                    format!("{:<20}\t{}\n", name, if on { "on" } else { "off" })
                                };
                                out(sh, &text).await?;
                            }
                            if !on {
                                status = 1;
                            }
                        }
                        None => {
                            err(sh, "shopt", &format!("{name}: invalid option name")).await?;
                            status = 1;
                        }
                    }
                }
            }
        }
        return Ok(status);
    }
    let all: Vec<&str> = SHOPT_DEFAULTS.iter().map(|(name, _)| *name).collect();
    let selected: Vec<String> = if names.is_empty() {
        all.iter().map(|s| (*s).to_owned()).collect()
    } else {
        names.clone()
    };
    for name in selected {
        let Some(known) = all.iter().find(|n| **n == name).copied() else {
            err(sh, "shopt", &format!("{name}: invalid shell option name")).await?;
            status = 1;
            continue;
        };
        match set_on {
            Some(on) => {
                if names.is_empty() {
                    continue;
                }
                sh.options.shopt.insert(known, on);
            }
            None => {
                let on = sh.options.shopt(known);
                if names.is_empty() && !print && quiet {
                    continue;
                }
                if !quiet {
                    let text = if print {
                        format!("shopt {} {}\n", if on { "-s" } else { "-u" }, known)
                    } else {
                        format!("{:<20}\t{}\n", known, if on { "on" } else { "off" })
                    };
                    out(sh, &text).await?;
                }
                if !on {
                    status = 1;
                }
            }
        }
    }
    if set_on.is_some() && names.is_empty() {
        // `shopt -s` alone lists the options that are on.
        for name in all {
            let on = sh.options.shopt(name);
            if Some(on) == set_on {
                out(
                    sh,
                    &format!("{:<20}\t{}\n", name, if on { "on" } else { "off" }),
                )
                .await?;
            }
        }
        return Ok(0);
    }
    Ok(status)
}

// ---------------------------------------------------------------------------
// type, command, wait
// ---------------------------------------------------------------------------

/// `type`: a keyword, a function, a builtin, or a runnable file on `PATH` (or at a slash path).
/// `-p` prints only a file's path (nothing and status 0 for a keyword/function/builtin) and `-P`
/// looks only for a file on `PATH`. As in bash, the last of `-t`, `-p` and `-P` decides what is
/// printed, and `-P` holds.
pub(super) async fn type_builtin(sh: &mut Shell, args: &[String]) -> Status {
    let mut terse = false;
    let mut all = false;
    let mut path_only = false;
    let mut path_forced = false;
    let mut no_functions = false;
    let mut names = Vec::new();
    // Options come first and a cluster is read flag by flag; `-type`, `-path`, `-all` are bash's.
    let mut rest = args.iter();
    for arg in rest.by_ref() {
        let letters = match arg.as_str() {
            "--" => "",
            "-type" => "t",
            "-path" => "p",
            "-all" => "a",
            word => match word.strip_prefix('-').filter(|l| !l.is_empty()) {
                Some(letters) => letters,
                None => {
                    names.push(word.to_owned());
                    break;
                }
            },
        };
        if letters.is_empty() {
            break;
        }
        for letter in letters.chars() {
            match letter {
                't' => (terse, path_only) = (true, false),
                'a' => all = true,
                'p' => (terse, path_only) = (false, true),
                'P' => (terse, path_only, path_forced) = (false, true, true),
                'f' => no_functions = true,
                other => {
                    err(sh, "type", &format!("-{other}: invalid option")).await?;
                    err_usage(sh, "type", "type [-afptP] name [name ...]").await?;
                    return Ok(2);
                }
            }
        }
    }
    names.extend(rest.cloned());
    let mut status = 0;
    for name in names {
        let mut found = false;
        if KEYWORDS.contains(&name.as_str()) && !path_forced {
            if !path_only {
                out(
                    sh,
                    &if terse {
                        "keyword\n".to_owned()
                    } else {
                        format!("{name} is a shell keyword\n")
                    },
                )
                .await?;
            }
            found = true;
            if !all {
                continue;
            }
        }
        if let Some(def) = sh.functions.get(&name).cloned()
            && !path_forced
            && !no_functions
        {
            if !path_only {
                let text = if terse {
                    "function\n".to_owned()
                } else {
                    format!(
                        "{name} is a function\n{}\n",
                        super::super::deparse::function(&def, &sh.source)
                    )
                };
                out(sh, &text).await?;
            }
            found = true;
            if !all {
                continue;
            }
        }
        if is_shell_builtin(sh, &name) && !path_forced {
            if !path_only {
                out(
                    sh,
                    &if terse {
                        "builtin\n".to_owned()
                    } else {
                        format!("{name} is a shell builtin\n")
                    },
                )
                .await?;
            }
            found = true;
            if !all {
                continue;
            }
        }
        let (files, refused) = match lookup_all_runnable(sh, &name, false).await? {
            Runnable::Found(files) => (files, None),
            Runnable::Refused(words) => (Vec::new(), Some(words)),
        };
        let to_print = if all {
            files
        } else {
            files.into_iter().take(1).collect()
        };
        for file in to_print {
            let line = if terse {
                "file\n".to_owned()
            } else if path_only {
                format!("{file}\n")
            } else {
                format!("{name} is {file}\n")
            };
            out(sh, &line).await?;
            found = true;
        }
        // A lookup that could not finish is said in every form, and answers what a miss answers.
        if let Some(words) = refused {
            err(sh, "type", &format!("{name}: {words}")).await?;
        } else if !found && !terse && !path_only {
            err(sh, "type", &format!("{name}: not found")).await?;
        }
        if !found {
            status = 1;
        }
    }
    Ok(status)
}

pub(super) async fn command(ctx: &Ctx<'_>, sh: &mut Shell, args: &[String]) -> Status {
    let Some((flags, rest)) = options(sh, "command", &COMMAND_OPTIONS, args).await? else {
        return Ok(2);
    };
    let mut describe = None;
    let mut use_default_path = false;
    for flag in &flags {
        match flag.as_str() {
            "-v" => describe = Some(false),
            "-V" => describe = Some(true),
            "-p" => use_default_path = true,
            _ => {}
        }
    }
    if let Some(verbose) = describe {
        let source = sh.source.clone();
        let mut found = rest.is_empty();
        for name in &rest {
            let line = if sh.functions.contains_key(name) {
                if verbose {
                    format!(
                        "{name} is a function\n{}\n",
                        sh.functions
                            .get(name)
                            .map(|d| super::super::deparse::function(d, &source))
                            .unwrap_or_default()
                    )
                } else {
                    format!("{name}\n")
                }
            } else if KEYWORDS.contains(&name.as_str()) {
                if verbose {
                    format!("{name} is a shell keyword\n")
                } else {
                    format!("{name}\n")
                }
            } else if is_shell_builtin(sh, name) {
                if verbose {
                    format!("{name} is a shell builtin\n")
                } else {
                    format!("{name}\n")
                }
            } else {
                match lookup_first_runnable(sh, name, use_default_path).await? {
                    Runnable::Found(Some(path)) if verbose => format!("{name} is {path}\n"),
                    Runnable::Found(Some(path)) => format!("{path}\n"),
                    Runnable::Found(None) => {
                        if verbose {
                            err(sh, "command", &format!("{name}: not found")).await?;
                        }
                        continue;
                    }
                    Runnable::Refused(words) => {
                        err(sh, "command", &format!("{name}: {words}")).await?;
                        continue;
                    }
                }
            };
            found = true;
            out(sh, &line).await?;
        }
        // One name found is success, as bash counts it.
        return Ok(i32::from(!found));
    }
    let Some(name) = rest.first().cloned() else {
        return Ok(0);
    };
    if sh.refused_builtins.contains(&name) {
        return run_refused_builtin(ctx, sh, &name, rest).await;
    }
    if is_builtin(&name) {
        let args = rest.iter().map(|w| Expanded::Field(w.clone())).collect();
        return Box::pin(run(ctx, sh, &name, rest, args)).await;
    }
    run_program_with_path(ctx, sh, &name, rest, use_default_path).await
}

pub(super) async fn wait(sh: &mut Shell, args: &[String]) -> Status {
    let Some((flags, targets)) = options(sh, "wait", &WAIT_OPTIONS, args).await? else {
        return Ok(2);
    };
    let args = flags.as_slice();
    let mut any = false;
    let mut store: Option<String> = None;
    let mut index = 0;
    while let Some(arg) = args.get(index) {
        index = index.saturating_add(1);
        match arg.as_str() {
            "-n" => any = true,
            "-f" => {}
            "-p" => {
                store = args.get(index).cloned();
                index = index.saturating_add(1);
            }
            _ => {}
        }
    }
    let jobs = sh.exec.jobs.clone();
    let pids: Vec<u32> = if targets.is_empty() {
        jobs.iter().map(|job| job.pid).collect()
    } else {
        let mut pids = Vec::new();
        for target in &targets {
            let pid = if let Some(number) = target.strip_prefix('%') {
                number
                    .parse::<usize>()
                    .ok()
                    .and_then(|n| jobs.iter().find(|j| j.id == n))
                    .map(|j| j.pid)
            } else if let Ok(pid) = target.parse::<u32>() {
                Some(pid)
            } else {
                err(
                    sh,
                    "wait",
                    &format!("`{target}': not a pid or valid job spec"),
                )
                .await?;
                return Ok(1);
            };
            match pid {
                Some(pid) if sh.hub.borrow().has_job(pid) => pids.push(pid),
                _ => {
                    err(
                        sh,
                        "wait",
                        &format!("pid {target} is not a child of this shell"),
                    )
                    .await?;
                    return Ok(127);
                }
            }
        }
        pids
    };
    let hub = sh.hub.clone();
    let mut status = 0;
    if any {
        let done = std::future::poll_fn(|_| {
            let hub = hub.borrow();
            match pids
                .iter()
                .find_map(|pid| hub.job_status(*pid).map(|s| (*pid, s)))
            {
                Some(found) => std::task::Poll::Ready(Some(found)),
                None if pids.is_empty() => std::task::Poll::Ready(None),
                None => std::task::Poll::Pending,
            }
        })
        .await;
        return match done {
            Some((pid, code)) => {
                if let Some(name) = store {
                    set_value(sh, &name, Value::Scalar(pid.to_string()))?;
                }
                sh.exec.jobs.retain(|job| job.pid != pid);
                Ok(code)
            }
            None => Ok(127),
        };
    }
    for pid in &pids {
        let code = std::future::poll_fn(|_| match hub.borrow().job_status(*pid) {
            Some(code) => std::task::Poll::Ready(code),
            None => std::task::Poll::Pending,
        })
        .await;
        status = code;
        if let Some(name) = &store {
            set_value(sh, name, Value::Scalar(pid.to_string()))?;
        }
    }
    if targets.is_empty() {
        sh.exec.jobs.clear();
        return Ok(0);
    }
    sh.exec.jobs.retain(|job| !pids.contains(&job.pid));
    Ok(status)
}

/// `select name in words; do list; done`: a menu on standard error, a choice from standard input.
pub async fn run_select(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    items: Vec<String>,
    body: &List,
) -> Status {
    let mut status = 0;
    loop {
        let mut menu = String::new();
        for (index, item) in items.iter().enumerate() {
            menu.push_str(&format!("{}) {}\n", index.saturating_add(1), item));
        }
        sh.error_text(&menu).await?;
        let prompt = sh.get_var("PS3").unwrap_or_else(|| "#? ".to_owned());
        sh.error_text(&prompt).await?;
        let record = match read_record(sh, 0, Some(b'\n'), None).await? {
            Ok(Some(record)) => record,
            Ok(None) => return Ok(1),
            Err(error) => {
                err(sh, "select", &format!("read error: 0: {}", error.message())).await?;
                return Ok(1);
            }
        };
        if record.eof && record.bytes.is_empty() {
            sh.error_text("\n").await?;
            return Ok(1);
        }
        let reply = String::from_utf8_lossy(&record.bytes).into_owned();
        set_value(sh, "REPLY", Value::Scalar(reply.clone()))?;
        let choice = reply
            .trim()
            .parse::<usize>()
            .ok()
            .and_then(|n| n.checked_sub(1))
            .and_then(|n| items.get(n))
            .cloned();
        assign_scalar(sh, name, choice.unwrap_or_default(), false).await?;
        match exec::exec_list(ctx, sh, body).await {
            Ok(code) => status = code,
            Err(Flow::Break(_)) => return Ok(status),
            Err(Flow::Continue(_)) => {}
            Err(flow) => return Err(flow),
        }
        if record.eof {
            return Ok(status);
        }
    }
}

/// Keep unused helpers referenced for future builtins.
#[allow(dead_code)]
pub(super) fn unused(ctx: &Ctx<'_>, sh: &mut Shell, word: &crate::syntax::ast::Word) {
    let _ = (ctx, sh, word, subscript);
}
