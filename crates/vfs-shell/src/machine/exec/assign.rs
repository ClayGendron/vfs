//! Variable, array, and nameref assignment helpers used by command execution and builtins.

use super::command::*;
use super::redirect::*;
use super::*;

// ---------------------------------------------------------------------------
// Assignments
// ---------------------------------------------------------------------------

/// A parsed subscript: a number for an indexed array, a key for an associative one.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Index {
    Number(i64),
    Key(String),
}

pub fn resolve_nameref(sh: &Shell, name: &str) -> String {
    let mut current = name.to_owned();
    for _ in 0..10 {
        match sh.vars.get(&current) {
            Some(var) if var.has(vars::NAMEREF) => match &var.value {
                Some(Value::Scalar(target)) if !target.is_empty() => current = target.clone(),
                _ => return current,
            },
            _ => return current,
        }
    }
    current
}

/// `name[sub]` split, as a nameref's target may name one element.
pub fn split_element(text: &str) -> Option<(&str, &str)> {
    let (name, rest) = text.split_once('[')?;
    let sub = rest.strip_suffix(']')?;
    is_name(name).then_some((name, sub))
}

/// The subscript of `name[sub]`, evaluated as the array's kind asks.
pub async fn subscript(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    sub: &Word,
) -> Result<Index, Flow> {
    let is_assoc = sh.vars.get(name).is_some_and(Var::is_assoc);
    let text = expand_single(ctx, sh, sub, Mode::Single).await?;
    if is_assoc {
        return Ok(Index::Key(text));
    }
    Ok(Index::Number(eval_arith(ctx, sh, &text).await?))
}

pub(super) async fn perform_assignment(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    assignment: &Assignment,
    temporary: bool,
) -> Result<(), Flow> {
    let name = resolve_nameref(sh, &assignment.name);
    match &assignment.value {
        AssignValue::Scalar(word) => {
            let value = expand_single(ctx, sh, word, Mode::Assignment).await?;
            match &assignment.index {
                Some(sub) => {
                    let index = subscript(ctx, sh, &name, sub).await?;
                    if matches!(&index, Index::Key(key) if key.is_empty()) {
                        let (start, end) = (sub.span.start as usize, sub.span.end as usize);
                        let written = sh.source.get(start..end).unwrap_or_default().to_owned();
                        let line = sh.lineno;
                        let text =
                            format!("bash: line {line}: {name}[{written}]: bad array subscript\n");
                        sh.error_text(&text).await?;
                        return Err(Flow::Discard(1));
                    }
                    assign_element(sh, &name, index, value, assignment.append).await
                }
                None => {
                    if temporary {
                        if let Some(var) = sh.vars.get(&name)
                            && var.has(vars::READONLY)
                        {
                            sh.error_text(&format!(
                                "bash: line {}: {}: readonly variable\n",
                                sh.lineno, name
                            ))
                            .await?;
                            if sh.options.errexit {
                                return Err(Flow::Exit(1));
                            }
                            return Err(Flow::CommandFailed(0));
                        }
                        let current = sh.vars.get(&name).cloned();
                        let local = sh.vars.local(&name);
                        if let Some(local) = local {
                            if let Some(current) = current {
                                local.attrs = current.attrs;
                                if assignment.append {
                                    local.value = current.value;
                                }
                            }
                            local.attrs |= vars::EXPORT;
                        }
                    }
                    assign_scalar(sh, &name, value, assignment.append).await
                }
            }
        }
        AssignValue::Array(elements) => {
            if assignment.index.is_some() {
                sh.error_text(&format!(
                    "bash: line {}: {}[{}]: cannot assign list to array member\n",
                    sh.lineno,
                    name,
                    assignment
                        .index
                        .as_ref()
                        .and_then(Word::static_text)
                        .unwrap_or_default()
                ))
                .await?;
                return Err(Flow::CommandFailed(1));
            }
            assign_array(ctx, sh, &name, elements, assignment.append).await
        }
    }
}

pub async fn assign_array(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    elements: &[crate::syntax::ast::ArrayElement],
    append: bool,
) -> Result<(), Flow> {
    if readonly_error(sh, name).await? {
        return Err(Flow::CommandFailed(1));
    }
    let is_assoc = sh.vars.get(name).is_some_and(Var::is_assoc);
    if is_assoc {
        let assoc_attrs = sh.vars.get(name).map_or(0, |v| v.attrs);
        let mut map = match (append, sh.vars.get(name).and_then(|v| v.value.clone())) {
            (true, Some(Value::Assoc(map))) => map,
            _ => AssocMap::new(),
        };
        let mut pending_key: Option<String> = None;
        for element in elements {
            match &element.key {
                Some(key) => {
                    let key = expand_single(ctx, sh, key, Mode::Single).await?;
                    let value = expand_single(ctx, sh, &element.value, Mode::Assignment).await?;
                    let value = case_attr(assoc_attrs, value);
                    let value = if element.append {
                        format!("{}{}", map.get(&key).cloned().unwrap_or_default(), value)
                    } else {
                        value
                    };
                    map.insert(key, value);
                }
                None => {
                    for field in expand_fields(ctx, sh, &element.value).await? {
                        match pending_key.take() {
                            None => pending_key = Some(field),
                            Some(key) => map.insert(key, case_attr(assoc_attrs, field)),
                        }
                    }
                }
            }
        }
        if let Some(key) = pending_key {
            map.insert(key, String::new());
        }
        set_value(sh, name, Value::Assoc(map))?;
        return Ok(());
    }
    let mut map = match (append, sh.vars.get(name).and_then(|v| v.value.clone())) {
        (true, Some(Value::Indexed(map))) => map,
        (true, Some(Value::Scalar(text))) => BTreeMap::from([(0, text)]),
        _ => BTreeMap::new(),
    };
    let mut next = map.keys().next_back().map_or(0, |k| k.saturating_add(1));
    let attrs = sh.vars.get(name).map_or(0, |v| v.attrs);
    let mut bound: Vec<(i64, String, bool)> = Vec::new();
    for element in elements {
        match &element.key {
            Some(key) => {
                let text = expand_single(ctx, sh, key, Mode::Single).await?;
                let mut index = eval_arith(ctx, sh, &text).await?;
                if index < 0 {
                    index = next.saturating_add(index);
                }
                let value = expand_single(ctx, sh, &element.value, Mode::Assignment).await?;
                bound.push((index, value, element.append));
                next = index.saturating_add(1);
            }
            None => {
                for field in expand_fields(ctx, sh, &element.value).await? {
                    bound.push((next, field, false));
                    next = next.saturating_add(1);
                }
            }
        }
    }
    if attrs & vars::INTEGER != 0 {
        return bind_integers(ctx, sh, name, map, bound).await;
    }
    for (index, value, append) in bound {
        let mut value = case_attr(attrs, value);
        if append {
            value = format!("{}{}", map.get(&index).cloned().unwrap_or_default(), value);
        }
        map.insert(index, value);
    }
    set_value(sh, name, Value::Indexed(map))?;
    Ok(())
}

/// An integer array's elements, each evaluated once those before it are in place,
/// so `(1+1 'a[0]+10')` sees its own first element.
pub(super) async fn bind_integers(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    map: BTreeMap<i64, String>,
    bound: Vec<(i64, String, bool)>,
) -> Result<(), Flow> {
    let original = sh
        .vars
        .get_mut(name)
        .and_then(|var| var.value.replace(Value::Indexed(map)));
    let mut result = Ok(());
    for (index, text, append) in bound {
        let computed = match eval_arith(ctx, sh, &text).await {
            Ok(computed) => computed,
            Err(flow) => {
                result = Err(flow);
                break;
            }
        };
        if let Some(Value::Indexed(live)) = sh.vars.get_mut(name).and_then(|var| var.value.as_mut())
        {
            let value = integer_element(live.get(&index), computed, append);
            live.insert(index, value);
        }
    }
    let live = sh.vars.get_mut(name).and_then(|var| {
        let live = var.value.take();
        var.value = original;
        live
    });
    result?;
    set_value(sh, name, live.unwrap_or(Value::Indexed(BTreeMap::new())))
}

pub(super) async fn readonly_error(sh: &mut Shell, name: &str) -> Result<bool, Flow> {
    if sh.vars.get(name).is_some_and(|v| v.has(vars::READONLY)) {
        sh.error_text(&format!(
            "bash: line {}: {}: readonly variable\n",
            sh.lineno, name
        ))
        .await?;
        // Under `set -e` bash ends the shell here, in a condition too.
        if sh.options.errexit {
            return Err(Flow::Exit(1));
        }
        return Ok(true);
    }
    Ok(false)
}

/// Store a value, counting its bytes.
pub fn set_value(sh: &mut Shell, name: &str, value: Value) -> Result<(), Flow> {
    let new_bytes = value.footprint();
    let var = sh.vars.entry(name);
    let old_bytes = var.value.as_ref().map_or(0, Value::footprint);
    var.value = Some(value);
    let mut hub = sh.hub.borrow_mut();
    hub.release(old_bytes);
    hub.charge(new_bytes)?;
    Ok(())
}

/// Assign a scalar, honouring the variable's attributes.
pub async fn assign_scalar(
    sh: &mut Shell,
    name: &str,
    value: String,
    append: bool,
) -> Result<(), Flow> {
    let name = resolve_nameref(sh, name);
    if let Some((base, sub)) = split_element(&name) {
        let index = if sh.vars.get(base).is_some_and(Var::is_assoc) {
            Index::Key(sub.to_owned())
        } else {
            Index::Number(super::super::arith::evaluate(sh, sub).unwrap_or(0))
        };
        return assign_element(sh, base, index, value, append).await;
    }
    if !is_name(&name) {
        sh.error_text(&format!(
            "bash: line {}: `{}': not a valid identifier\n",
            sh.lineno, name
        ))
        .await?;
        return Err(Flow::CommandFailed(1));
    }
    if readonly_error(sh, &name).await? {
        return Err(if sh.function_depth > 0 {
            Flow::Return(1)
        } else {
            Flow::CommandFailed(1)
        });
    }
    let attrs = sh.vars.get(&name).map_or(0, |v| v.attrs);
    let mut value = value;
    if attrs & vars::INTEGER != 0 {
        let current = if append {
            sh.get_var(&name).unwrap_or_default()
        } else {
            String::new()
        };
        let computed = match super::super::arith::evaluate(sh, &value) {
            Ok(v) => v,
            Err(super::super::arith::ArithFailure::Error(message)) => {
                sh.error_text(&format!("bash: line {}: {}\n", sh.lineno, message))
                    .await?;
                return Err(Flow::Exit(1));
            }
            Err(super::super::arith::ArithFailure::Unbound(message)) => {
                sh.error_text(&format!("bash: line {}: {}\n", sh.lineno, message))
                    .await?;
                return Err(Flow::ExpansionExit);
            }
            Err(super::super::arith::ArithFailure::Flow(flow)) => return Err(flow),
        };
        value = if append {
            current
                .parse::<i64>()
                .unwrap_or(0)
                .wrapping_add(computed)
                .to_string()
        } else {
            computed.to_string()
        };
    } else if append {
        value = format!("{}{}", sh.get_var(&name).unwrap_or_default(), value);
    }
    value = case_attr(attrs, value);
    let existing = sh.vars.get(&name).and_then(|v| v.value.clone());
    match existing {
        Some(Value::Indexed(mut map)) => {
            map.insert(0, value);
            set_value(sh, &name, Value::Indexed(map))?;
        }
        Some(Value::Assoc(mut map)) => {
            map.insert("0".to_owned(), value);
            set_value(sh, &name, Value::Assoc(map))?;
        }
        _ => set_value(sh, &name, Value::Scalar(value))?,
    }
    if sh.options.allexport
        && let Some(var) = sh.vars.get_mut(&name)
    {
        var.attrs |= vars::EXPORT;
    }
    Ok(())
}

/// A value as the `-l`, `-u` and `-c` attributes keep it.
pub(super) fn case_attr(attrs: u16, value: String) -> String {
    if attrs & vars::LOWER != 0 {
        value.to_lowercase()
    } else if attrs & vars::UPPER != 0 {
        value.to_uppercase()
    } else if attrs & vars::CAPITALIZE != 0 {
        let mut chars = value.chars();
        match chars.next() {
            Some(first) => first
                .to_uppercase()
                .chain(chars.flat_map(char::to_lowercase))
                .collect(),
            None => String::new(),
        }
    } else {
        value
    }
}

/// An integer element's new text: its value, added to the current one for `+=`.
pub(super) fn integer_element(current: Option<&String>, computed: i64, append: bool) -> String {
    let base = if append {
        current
            .and_then(|text| text.parse::<i64>().ok())
            .unwrap_or(0)
    } else {
        0
    };
    base.wrapping_add(computed).to_string()
}

pub async fn assign_element(
    sh: &mut Shell,
    name: &str,
    index: Index,
    value: String,
    append: bool,
) -> Result<(), Flow> {
    if readonly_error(sh, name).await? {
        return Err(Flow::CommandFailed(1));
    }
    let attrs = sh.vars.get(name).map_or(0, |v| v.attrs);
    let existing = sh.vars.get(name).and_then(|v| v.value.clone());
    let mut value = value;
    let integer = attrs & vars::INTEGER != 0;
    let mut computed = 0;
    if integer {
        computed = match super::super::arith::evaluate(sh, &value) {
            Ok(v) => v,
            Err(super::super::arith::ArithFailure::Error(message)) => {
                sh.error_text(&format!("bash: line {}: {}\n", sh.lineno, message))
                    .await?;
                return Err(Flow::CommandFailed(1));
            }
            Err(super::super::arith::ArithFailure::Unbound(message)) => {
                sh.error_text(&format!("bash: line {}: {}\n", sh.lineno, message))
                    .await?;
                return Err(Flow::ExpansionExit);
            }
            Err(super::super::arith::ArithFailure::Flow(flow)) => return Err(flow),
        };
        value = computed.to_string();
    }
    value = case_attr(attrs, value);
    match (existing, index) {
        (Some(Value::Assoc(mut map)), Index::Key(key)) => {
            let value = if integer {
                integer_element(map.get(&key), computed, append)
            } else if append {
                format!("{}{}", map.get(&key).cloned().unwrap_or_default(), value)
            } else {
                value
            };
            map.insert(key, value);
            set_value(sh, name, Value::Assoc(map))
        }
        (existing, Index::Number(n)) => {
            let mut map = match existing {
                Some(Value::Indexed(map)) => map,
                Some(Value::Scalar(text)) => BTreeMap::from([(0, text)]),
                _ => BTreeMap::new(),
            };
            let key = if n < 0 {
                let top = map.keys().next_back().map_or(0, |k| k.saturating_add(1));
                let key = top.saturating_add(n);
                if key < 0 {
                    sh.error_text(&format!(
                        "bash: line {}: {}[{}]: bad array subscript\n",
                        sh.lineno, name, n
                    ))
                    .await?;
                    return Err(Flow::CommandFailed(1));
                }
                key
            } else {
                n
            };
            let value = if integer {
                integer_element(map.get(&key), computed, append)
            } else if append {
                format!("{}{}", map.get(&key).cloned().unwrap_or_default(), value)
            } else {
                value
            };
            map.insert(key, value);
            set_value(sh, name, Value::Indexed(map))
        }
        (_, Index::Key(key)) => {
            let mut map = AssocMap::new();
            map.insert(key, value);
            set_value(sh, name, Value::Assoc(map))
        }
    }
}

// ---------------------------------------------------------------------------
// Substitutions
// ---------------------------------------------------------------------------

/// Run `list` in a subshell and return what it printed, trailing newlines removed.
pub async fn capture(ctx: &Ctx<'_>, sh: &mut Shell, list: &List) -> Result<String, Flow> {
    // `$(<file)` reads the file without running anything.
    if let Some(path) = read_file_shortcut(list) {
        let path = expand_single(ctx, sh, path, Mode::Single).await?;
        let absolute = absolute(sh, &path);
        let read = read_whole(sh, &absolute).await?;
        let status = i32::from(read.is_err());
        sh.last_status = status;
        sh.exec.last_sub_status = Some(status);
        return match read {
            Ok(bytes) => Ok(trim_newlines(String::from_utf8_lossy(&bytes).into_owned())),
            Err(error) => {
                sh.error_text(&format!(
                    "bash: line {}: {}: {}\n",
                    sh.lineno,
                    path,
                    error.message()
                ))
                .await?;
                Ok(String::new())
            }
        };
    }
    let mut child = sh.fork();
    nest(ctx, &mut child)?;
    child.loop_depth = 0;
    child.sub_depth = sh.sub_depth.saturating_add(1);
    let (reader, writer) = io::pipe(&sh.hub);
    child.fds.insert(1, Fd::PipeOut(writer));
    if !sh.options.shopt("inherit_errexit") {
        child.options.errexit = false;
    }
    let hub = sh.hub.clone();
    let (status, bytes) = {
        let run = Box::pin(async {
            let result = exec_list(ctx, &mut child, list).await;
            let status = match result {
                Ok(status) => Ok(status),
                Err(flow) => subshell_status(flow),
            };
            let flushed = flush_all(&mut child).await;
            child.fds.clear();
            flushed?;
            status
        });
        let read = Box::pin(async {
            let mut bytes = Vec::new();
            loop {
                let chunk = reader.read(io::PIPE_CAPACITY).await;
                if chunk.is_empty() {
                    break;
                }
                hub.borrow_mut().charge(chunk.len())?;
                bytes.extend_from_slice(&chunk);
            }
            Ok::<Vec<u8>, Fatal>(bytes)
        });
        let mut run = Some(run);
        let mut read = Some(read);
        let mut status = None;
        let mut bytes = None;
        std::future::poll_fn(|cx| {
            if let Some(task) = run.as_mut()
                && let Poll::Ready(result) = task.as_mut().poll(cx)
            {
                status = Some(result);
                run = None;
            }
            if let Some(task) = read.as_mut()
                && let Poll::Ready(result) = task.as_mut().poll(cx)
            {
                bytes = Some(result);
                read = None;
            }
            if run.is_none() && read.is_none() {
                Poll::Ready(())
            } else {
                Poll::Pending
            }
        })
        .await;
        (status, bytes)
    };
    let status = status.unwrap_or(Ok(0))?;
    let bytes = bytes.unwrap_or(Ok(Vec::new()))?;
    sh.hub.borrow_mut().release(bytes.len());
    sh.last_status = status;
    sh.exec.last_sub_status = Some(status);
    let mut text = String::from_utf8_lossy(&bytes).into_owned();
    if text.contains('\0') {
        text.retain(|c| c != '\0');
        sh.error_text(&format!(
            "bash: line {}: warning: command substitution: ignored null byte in input\n",
            sh.lineno
        ))
        .await?;
    }
    Ok(trim_newlines(text))
}

/// `${ list; }` and `${| list; }`: `list` runs in this shell, as a function body runs, so its
/// assignments stay, `local` and `return` work, and its status becomes the status.
pub async fn function_sub(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    value: bool,
    list: &List,
) -> Result<String, Flow> {
    nest(ctx, sh)?;
    let mut scope = vars::Scope::default();
    if value {
        scope.vars.insert("REPLY".to_owned(), None);
    }
    sh.vars.scopes.push(scope);
    sh.function_depth = sh.function_depth.saturating_add(1);
    let outcome = if value {
        let status = exec_list(ctx, sh, list).await;
        let reply = sh.get_var("REPLY").unwrap_or_default();
        status.map(|status| (status, reply))
    } else {
        run_for_output(ctx, sh, list).await
    };
    sh.function_depth = sh.function_depth.saturating_sub(1);
    sh.vars.scopes.pop();
    sh.nesting = sh.nesting.saturating_sub(1);
    let (status, text) = match outcome {
        Ok(done) => done,
        Err(Flow::Return(status)) => (status, String::new()),
        Err(flow) => return Err(flow),
    };
    sh.last_status = status;
    sh.exec.last_sub_status = Some(status);
    Ok(if value { text } else { trim_newlines(text) })
}

/// Run `list` in this shell with its standard output read into the text it returns.
pub(super) async fn run_for_output(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    list: &List,
) -> Result<(i32, String), Flow> {
    let (reader, writer) = io::pipe(&sh.hub);
    let saved = sh.fds.insert(1, Fd::PipeOut(writer));
    let hub = sh.hub.clone();
    let (status, bytes) = {
        let run = Box::pin(async {
            let status = match exec_list(ctx, sh, list).await {
                Err(Flow::Return(status)) => Ok(status),
                other => other,
            };
            let flushed = flush_all(sh).await;
            match saved {
                Some(fd) => sh.fds.insert(1, fd),
                None => sh.fds.remove(&1),
            };
            flushed?;
            status
        });
        let read = Box::pin(async {
            let mut bytes = Vec::new();
            loop {
                let chunk = reader.read(io::PIPE_CAPACITY).await;
                if chunk.is_empty() {
                    break;
                }
                hub.borrow_mut().charge(chunk.len())?;
                bytes.extend_from_slice(&chunk);
            }
            Ok::<Vec<u8>, Fatal>(bytes)
        });
        join_two(run, read).await
    };
    let status = status.unwrap_or(Ok(0));
    let bytes = bytes.unwrap_or(Ok(Vec::new()))?;
    hub.borrow_mut().release(bytes.len());
    Ok((status?, String::from_utf8_lossy(&bytes).into_owned()))
}

/// Poll two futures to their ends together; each output is `Some` once it has ended.
pub(super) async fn join_two<A: Future, B: Future>(
    first: Pin<Box<A>>,
    second: Pin<Box<B>>,
) -> (Option<A::Output>, Option<B::Output>) {
    let mut first = Some(first);
    let mut second = Some(second);
    let mut a = None;
    let mut b = None;
    std::future::poll_fn(|cx| {
        if let Some(task) = first.as_mut()
            && let Poll::Ready(result) = task.as_mut().poll(cx)
        {
            a = Some(result);
            first = None;
        }
        if let Some(task) = second.as_mut()
            && let Poll::Ready(result) = task.as_mut().poll(cx)
        {
            b = Some(result);
            second = None;
        }
        if first.is_none() && second.is_none() {
            Poll::Ready(())
        } else {
            Poll::Pending
        }
    })
    .await;
    (a, b)
}

pub(super) fn trim_newlines(mut text: String) -> String {
    while text.ends_with('\n') {
        text.pop();
    }
    text
}

pub(super) fn read_file_shortcut(list: &List) -> Option<&Word> {
    let [item] = list.items.as_slice() else {
        return None;
    };
    if !item.and_or.rest.is_empty() || item.background {
        return None;
    }
    let [stage] = item.and_or.first.stages.as_slice() else {
        return None;
    };
    let Command::Simple(simple) = &stage.command else {
        return None;
    };
    if !simple.words.is_empty() || !simple.assignments.is_empty() {
        return None;
    }
    let [redirect] = simple.redirects.as_slice() else {
        return None;
    };
    match (&redirect.op, &redirect.target, &redirect.fd) {
        (RedirOp::Read, RedirTarget::Word(word), RedirFd::Default | RedirFd::Number(0)) => {
            Some(word)
        }
        _ => None,
    }
}

/// `<(list)` or `>(list)`: run it now and name a descriptor that holds its side.
pub async fn process_sub(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    input: bool,
    list: &List,
) -> Result<String, Flow> {
    let fd = sh.next_fd.max(60);
    let fd = (fd..).find(|n| !sh.fds.contains_key(n)).unwrap_or(fd);
    let fd = 63u32
        .saturating_sub(u32::try_from(sh.fds.keys().filter(|k| **k >= 60).count()).unwrap_or(0))
        .max(fd.min(63));
    if input {
        let text = capture_raw(ctx, sh, list).await?;
        let buffer = ReadBuffer::new(&sh.hub, text)?;
        sh.fds.insert(fd, Fd::Buffer(buffer));
    } else {
        // What is written to the descriptor is fed to the list when the command ends.
        let (reader, writer) = io::pipe(&sh.hub);
        sh.fds.insert(fd, Fd::PipeOut(writer));
        sh.exec.pending_outputs.push((fd, reader, list.clone()));
    }
    Ok(format!("/dev/fd/{fd}"))
}

/// What a list prints, untrimmed.
pub(super) async fn capture_raw(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    list: &List,
) -> Result<Vec<u8>, Flow> {
    let mut child = sh.fork();
    nest(ctx, &mut child)?;
    child.loop_depth = 0;
    let (reader, writer) = io::pipe(&sh.hub);
    child.fds.insert(1, Fd::PipeOut(writer));
    let (status, bytes) = {
        let run = Box::pin(async {
            let result = exec_list(ctx, &mut child, list).await;
            let flushed = flush_all(&mut child).await;
            child.fds.clear();
            flushed?;
            match result {
                Ok(status) => Ok(status),
                Err(flow) => subshell_status(flow),
            }
        });
        let read = Box::pin(async {
            let mut bytes = Vec::new();
            loop {
                let chunk = reader.read(io::PIPE_CAPACITY).await;
                if chunk.is_empty() {
                    break;
                }
                bytes.extend_from_slice(&chunk);
            }
            bytes
        });
        let mut run = Some(run);
        let mut read = Some(read);
        let mut status = None;
        let mut bytes = None;
        std::future::poll_fn(|cx| {
            if let Some(task) = run.as_mut()
                && let Poll::Ready(result) = task.as_mut().poll(cx)
            {
                status = Some(result);
                run = None;
            }
            if let Some(task) = read.as_mut()
                && let Poll::Ready(result) = task.as_mut().poll(cx)
            {
                bytes = Some(result);
                read = None;
            }
            if run.is_none() && read.is_none() {
                Poll::Ready(())
            } else {
                Poll::Pending
            }
        })
        .await;
        (status, bytes)
    };
    status.unwrap_or(Ok(0))?;
    Ok(bytes.unwrap_or_default())
}

/// Feed what was written to each `>(list)` to its list, now that the command is done.
pub async fn run_pending_outputs(ctx: &Ctx<'_>, sh: &mut Shell) -> Result<(), Flow> {
    let pending = std::mem::take(&mut sh.exec.pending_outputs);
    for (fd, reader, list) in pending {
        sh.fds.remove(&fd);
        let mut child = sh.fork();
        child.fds.insert(0, Fd::PipeIn(reader));
        let result = exec_list(ctx, &mut child, &list).await;
        flush_all(&mut child).await?;
        child.fds.clear();
        if let Err(Flow::Fatal(fatal)) = result {
            return Err(Flow::Fatal(fatal));
        }
    }
    Ok(())
}
