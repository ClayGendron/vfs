//! Variable and function declaration builtins: `declare`, `local`, `export`, `readonly`, `typeset`, and `unset`.

use super::*;

// ---------------------------------------------------------------------------
// Declarations
// ---------------------------------------------------------------------------

pub(super) async fn declare(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    args: Vec<Expanded>,
) -> Status {
    let mut args = args.into_iter();
    args.next();
    let mut set_attrs: u16 = 0;
    let mut clear_attrs: u16 = 0;
    let mut print = false;
    let mut functions = false;
    let mut function_names = false;
    let mut global = false;
    let mut operands: Vec<Expanded> = Vec::new();
    let mut options_done = false;
    match name {
        "export" => set_attrs |= vars::EXPORT,
        "readonly" => set_attrs |= vars::READONLY,
        _ => {}
    }
    // Export and readonly serve only their own letters of declare's, as bash's do.
    let served = match name {
        "export" => Some(("fnp", "[-fn] [name[=value] ...] or export -p [-f]")),
        "readonly" => Some(("aAfnp", "[-aAf] [name[=value] ...] or readonly -p")),
        _ => None,
    };
    for arg in args {
        if let Expanded::Field(text) = &arg {
            if !options_done && text == "--" {
                options_done = true;
                continue;
            }
            if !options_done && (text.starts_with('-') || text.starts_with('+')) && text.len() > 1 {
                let adding = text.starts_with('-');
                for flag in text.chars().skip(1) {
                    if let Some((letters, usage)) = served
                        && !letters.contains(flag)
                    {
                        err(sh, name, &format!("-{flag}: invalid option")).await?;
                        err_usage(sh, name, &format!("{name} {usage}")).await?;
                        return Ok(2);
                    }
                    let bit = match flag {
                        'a' => vars::INDEXED,
                        'A' => vars::ASSOC,
                        'i' => vars::INTEGER,
                        'l' => vars::LOWER,
                        'u' => vars::UPPER,
                        'r' => vars::READONLY,
                        'x' => vars::EXPORT,
                        'n' if name == "export" => vars::EXPORT,
                        'n' if name == "readonly" => vars::READONLY,
                        'n' => vars::NAMEREF,
                        't' => vars::TRACE,
                        'c' => vars::CAPITALIZE,
                        'p' => {
                            print = true;
                            0
                        }
                        'f' => {
                            functions = true;
                            0
                        }
                        'F' => {
                            function_names = true;
                            0
                        }
                        'g' => {
                            global = true;
                            0
                        }
                        'I' => 0,
                        other => {
                            err(sh, name, &format!("-{other}: invalid option")).await?;
                            return Ok(2);
                        }
                    };
                    // `export -n` takes the export away; `readonly -n` only sets no read-only flag.
                    if name == "readonly" && flag == 'n' {
                        set_attrs &= !bit;
                    } else if adding && !(name == "export" && flag == 'n') {
                        set_attrs |= bit;
                    } else {
                        set_attrs &= !bit;
                        clear_attrs |= bit;
                    }
                }
                continue;
            }
        }
        options_done = true;
        operands.push(arg);
    }
    if name == "local" && sh.function_depth == 0 {
        err(sh, "local", "can only be used in a function").await?;
        return Ok(1);
    }
    // `local -` saves the set options, and the function's return restores them.
    if name == "local"
        && operands
            .iter()
            .any(|op| matches!(op, Expanded::Field(t) if t == "-"))
    {
        operands.retain(|op| !matches!(op, Expanded::Field(t) if t == "-"));
        let depth = sh.function_depth;
        if !sh.local_options.iter().any(|(d, _)| *d == depth) {
            let saved = Options::set_names()
                .iter()
                .filter_map(|name| Some((*name, sh.options.get_set_option(name)?)))
                .collect();
            sh.local_options.push((depth, saved));
        }
        if operands.is_empty() {
            return Ok(0);
        }
    }
    // With names, `export -p` and `readonly -p` act on them and print nothing.
    if print && matches!(name, "export" | "readonly") && !operands.is_empty() {
        print = false;
    }
    if (functions || function_names) && !print && set_attrs != 0 && !operands.is_empty() {
        return freeze_functions(sh, name, &operands, set_attrs).await;
    }
    if functions || function_names {
        let names_only = function_names && !print && !operands.is_empty();
        return print_functions(sh, &operands, function_names, names_only).await;
    }
    if operands.is_empty() {
        if print || set_attrs != 0 || matches!(name, "export" | "readonly") {
            return list_declarations(sh, name, set_attrs).await;
        }
        return list_declarations(sh, name, 0).await;
    }
    let local = (name == "local"
        || (sh.function_depth > 0 && matches!(name, "declare" | "typeset")))
        && !global;
    let flags = DeclareFlags {
        set_attrs,
        clear_attrs,
        print,
        local,
        global,
    };
    let mut status = 0;
    for operand in operands {
        let written = match &operand {
            Expanded::Field(text) => text.clone(),
            Expanded::Assign(assignment) => assignment.name.clone(),
        };
        let (var_name, value): (String, Option<Pending>) = match operand {
            Expanded::Assign(assignment) => {
                let pending = match &assignment.value {
                    AssignValue::Scalar(word) => Pending::Scalar(
                        expand_single(ctx, sh, word, Mode::Assignment).await?,
                        assignment.append,
                        assignment.index.clone(),
                    ),
                    AssignValue::Array(elements) => {
                        Pending::Array(elements.clone(), assignment.append)
                    }
                };
                (assignment.name.clone(), Some(pending))
            }
            Expanded::Field(text) => match text.split_once('=') {
                Some((lhs, rhs)) => {
                    let (lhs, append) = match lhs.strip_suffix('+') {
                        Some(base) => (base.to_owned(), true),
                        None => (lhs.to_owned(), false),
                    };
                    (lhs, Some(Pending::Scalar(rhs.to_owned(), append, None)))
                }
                None => (text, None),
            },
        };
        let hidden = flags.global.then(|| std::mem::take(&mut sh.vars.scopes));
        let outcome = declare_one(ctx, sh, name, &flags, &written, &var_name, value).await;
        // `declare -g` sees past every local, so its scopes are hidden while it binds.
        if let Some(scopes) = hidden {
            sh.vars.scopes = scopes;
        }
        let code = outcome?;
        if code != 0 {
            status = code;
        }
    }
    Ok(status)
}

/// How a `declare` binds each operand.
pub(super) struct DeclareFlags {
    set_attrs: u16,
    clear_attrs: u16,
    print: bool,
    local: bool,
    global: bool,
}

/// One operand of `declare`, its value already expanded: its status.
pub(super) async fn declare_one(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    flags: &DeclareFlags,
    written: &str,
    var_name: &str,
    value: Option<Pending>,
) -> Status {
    let DeclareFlags {
        set_attrs,
        clear_attrs,
        print,
        local,
        global,
    } = *flags;
    let mut status = 0;
    let (base, sub) = match parse_target(var_name) {
        Some(parts) => parts,
        None => {
            err(sh, name, &format!("`{written}': not a valid identifier")).await?;
            status = 1;
            return Ok(status);
        }
    };
    if print {
        match sh.vars.get(&base) {
            Some(var) => {
                let text = quote::declaration(&base, var);
                out(sh, &format!("{text}\n")).await?;
            }
            None => {
                err(sh, name, &format!("{base}: not found")).await?;
                status = 1;
            }
        }
        return Ok(status);
    }
    let existing = sh.vars.get(&base).cloned();
    if existing.as_ref().is_some_and(|v| v.has(vars::READONLY))
        && (value.is_some() || clear_attrs & vars::READONLY != 0)
    {
        err(sh, name, &format!("{base}: readonly variable")).await?;
        status = 1;
        return Ok(status);
    }
    if set_attrs & vars::ASSOC != 0
        && existing
            .as_ref()
            .is_some_and(|v| v.is_array() && !v.is_assoc())
    {
        err(
            sh,
            name,
            &format!("{base}: cannot convert indexed to associative array"),
        )
        .await?;
        status = 1;
        return Ok(status);
    }
    if set_attrs & vars::INDEXED != 0 && existing.as_ref().is_some_and(Var::is_assoc) {
        err(
            sh,
            name,
            &format!("{base}: cannot convert associative to indexed array"),
        )
        .await?;
        status = 1;
        return Ok(status);
    }
    // Make the variable where it belongs.
    if local {
        let current = sh.vars.get(&base).cloned();
        let here = sh.vars.is_local_here(&base);
        let inherit = sh.options.shopt("localvar_inherit");
        if let Some(var) = sh.vars.local(&base)
            && !here
            && let Some(current) = current
        {
            if inherit {
                *var = current;
            } else {
                var.attrs = current.attrs & (vars::EXPORT);
            }
        }
    } else if global && sh.vars.get(&base).is_none() {
        sh.vars.global.entry(base.clone()).or_insert(Var {
            value: None,
            attrs: 0,
        });
    } else {
        sh.vars.entry(&base);
    }
    let var = if global {
        sh.vars.global.get_mut(&base)
    } else {
        sh.vars.get_mut(&base)
    };
    if let Some(var) = var {
        var.attrs |= set_attrs & !vars::READONLY;
        var.attrs &= !(clear_attrs & !vars::INDEXED & !vars::ASSOC);
        if set_attrs & vars::LOWER != 0 {
            var.attrs &= !vars::UPPER;
        }
        if set_attrs & vars::UPPER != 0 {
            var.attrs &= !vars::LOWER;
        }
        if set_attrs & vars::ASSOC != 0 && var.value.is_none() {
            var.value = None;
        }
        if set_attrs & vars::INDEXED != 0
            && let Some(Value::Scalar(text)) = var.value.clone()
        {
            var.value = Some(Value::Indexed(BTreeMap::from([(0, text)])));
        }
    }
    match value {
        Some(Pending::Scalar(text, _, _)) if set_attrs & vars::NAMEREF != 0 && text == base => {
            let message = format!("{base}: nameref variable self references not allowed");
            err(sh, name, &message).await?;
            status = 1;
        }
        Some(Pending::Scalar(text, append, index)) => {
            if set_attrs & vars::NAMEREF != 0 {
                set_value(sh, &base, Value::Scalar(text))?;
            } else if let Some(sub) = sub.or_else(|| index.and_then(|w| w.static_text())) {
                let index = if sh.vars.get(&base).is_some_and(Var::is_assoc) {
                    Index::Key(sub)
                } else {
                    Index::Number(super::super::arith::evaluate(sh, &sub).unwrap_or(0))
                };
                assign_element(sh, &base, index, text, append).await?;
            } else if sh.vars.get(&base).is_some_and(|v| v.has(vars::ASSOC))
                && text.starts_with('(')
            {
                status = 1;
            } else {
                match assign_scalar(sh, &base, text, append).await {
                    Ok(()) => {}
                    Err(Flow::CommandFailed(code)) => status = code,
                    Err(Flow::Return(code)) => status = code,
                    Err(flow) => return Err(flow),
                }
            }
        }
        Some(Pending::Array(elements, append)) => {
            if sh.vars.get(&base).is_some_and(|v| v.has(vars::ASSOC))
                && sh.vars.get(&base).is_some_and(|v| v.value.is_none())
            {
                set_value(sh, &base, Value::Assoc(AssocMap::new()))?;
            }
            assign_array(ctx, sh, &base, &elements, append).await?;
        }
        None => {
            if set_attrs & vars::ASSOC != 0 && sh.vars.get(&base).is_some_and(|v| v.value.is_none())
            {
                // Declared, still unset.
            }
        }
    }
    if set_attrs & vars::READONLY != 0
        && let Some(var) = sh.vars.get_mut(&base)
    {
        var.attrs |= vars::READONLY;
    }
    Ok(status)
}

pub(super) enum Pending {
    Scalar(String, bool, Option<crate::syntax::ast::Word>),
    Array(Vec<crate::syntax::ast::ArrayElement>, bool),
}

pub(super) async fn list_declarations(sh: &mut Shell, name: &str, attrs: u16) -> Status {
    let mut lines = String::new();
    for var_name in sh.vars.names() {
        let Some(var) = sh.vars.get(&var_name) else {
            continue;
        };
        if attrs != 0 && var.attrs & attrs == 0 {
            continue;
        }
        if name == "export" && var.value.is_none() && !var.has(vars::EXPORT) {
            continue;
        }
        lines.push_str(&quote::declaration(&var_name, var));
        lines.push('\n');
    }
    out(sh, &lines).await?;
    Ok(0)
}

/// `readonly -f name`: the function can no longer be redefined or unset.
pub(super) async fn freeze_functions(
    sh: &mut Shell,
    name: &str,
    operands: &[Expanded],
    attrs: u16,
) -> Status {
    let mut status = 0;
    for operand in operands {
        let Expanded::Field(function) = operand else {
            continue;
        };
        if !sh.functions.contains_key(function) {
            err(sh, name, &format!("{function}: not a function")).await?;
            status = 1;
        } else if attrs & vars::READONLY != 0 {
            sh.readonly_functions.insert(function.clone());
        }
    }
    Ok(status)
}

pub(super) async fn print_functions(
    sh: &mut Shell,
    operands: &[Expanded],
    declarations: bool,
    names_only: bool,
) -> Status {
    let names: Vec<String> = if operands.is_empty() {
        sh.functions.keys().cloned().collect()
    } else {
        operands
            .iter()
            .map(|op| match op {
                Expanded::Field(text) => text.clone(),
                Expanded::Assign(a) => a.name.clone(),
            })
            .collect()
    };
    let mut status = 0;
    for name in names {
        match sh.functions.get(&name).cloned() {
            Some(def) => {
                let flags = if sh.readonly_functions.contains(&name) {
                    "fr"
                } else {
                    "f"
                };
                let text = if names_only {
                    format!("{name}\n")
                } else if declarations {
                    format!("declare -{flags} {name}\n")
                } else {
                    format!("{}\n", super::super::deparse::function(&def, &sh.source))
                };
                out(sh, &text).await?;
            }
            None => status = 1,
        }
    }
    Ok(status)
}

pub(super) async fn unset(sh: &mut Shell, args: &[String]) -> Status {
    let Some((flags, operands)) = options(sh, "unset", &UNSET_OPTIONS, args).await? else {
        return Ok(2);
    };
    let functions = flags.iter().any(|f| f == "-f");
    let variables = flags.iter().any(|f| f == "-v");
    let nameref = flags.iter().any(|f| f == "-n");
    let mut status = 0;
    for arg in &operands {
        if functions && !variables {
            if sh.readonly_functions.contains(arg) {
                err(
                    sh,
                    "unset",
                    &format!("{arg}: cannot unset: readonly function"),
                )
                .await?;
                status = 1;
                continue;
            }
            sh.functions.remove(arg);
            continue;
        }
        match parse_target(arg) {
            Some((base, Some(sub))) => {
                let base = resolve_nameref(sh, &base);
                if let Some(var) = sh.vars.get(&base)
                    && var.has(vars::READONLY)
                {
                    err(
                        sh,
                        "unset",
                        &format!("{base}: cannot unset: readonly variable"),
                    )
                    .await?;
                    status = 1;
                    continue;
                }
                let is_assoc = sh.vars.get(&base).is_some_and(Var::is_assoc);
                if sub == "@" || sub == "*" {
                    sh.vars.unset(&base);
                    continue;
                }
                let index = if is_assoc {
                    None
                } else {
                    Some(super::super::arith::evaluate(sh, &sub).unwrap_or(0))
                };
                if let Some(var) = sh.vars.get_mut(&base) {
                    match (&mut var.value, index) {
                        (Some(Value::Assoc(map)), _) => {
                            map.remove(&sub);
                        }
                        (Some(Value::Indexed(map)), Some(mut n)) => {
                            if n < 0 {
                                n = map
                                    .keys()
                                    .next_back()
                                    .map_or(0, |k| k.saturating_add(1))
                                    .saturating_add(n);
                            }
                            map.remove(&n);
                        }
                        (Some(Value::Scalar(_)), Some(0)) => {
                            var.value = None;
                        }
                        _ => {}
                    }
                }
            }
            Some((base, None)) => {
                let target = if nameref {
                    base.clone()
                } else {
                    resolve_nameref(sh, &base)
                };
                if let Some(var) = sh.vars.get(&target) {
                    if var.has(vars::READONLY) {
                        err(
                            sh,
                            "unset",
                            &format!("{target}: cannot unset: readonly variable"),
                        )
                        .await?;
                        status = 1;
                        continue;
                    }
                    let footprint = var.footprint();
                    sh.hub.borrow_mut().release(footprint);
                    sh.vars.unset(&target);
                } else if !variables && sh.functions.contains_key(&target) {
                    if sh.readonly_functions.contains(&target) {
                        let message = format!("{target}: cannot unset: readonly function");
                        err(sh, "unset", &message).await?;
                        status = 1;
                        continue;
                    }
                    sh.functions.remove(&target);
                } else {
                    sh.vars.unset(&target);
                }
            }
            None => {
                // Without -v bash tries such a NAME as a function, which is no error.
                if variables {
                    err(sh, "unset", &format!("`{arg}': not a valid identifier")).await?;
                    status = 1;
                }
            }
        }
    }
    Ok(status)
}
