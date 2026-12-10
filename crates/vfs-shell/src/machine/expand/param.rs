//! Parameter and array expansion (`$var`, `${var...}`, `${arr[@]}`), including indirect references.

use super::ops::*;
use super::*;

// ---------------------------------------------------------------------------
// Parameter expansion
// ---------------------------------------------------------------------------

/// A parameter's value before its operator applies.
#[derive(Clone, Debug)]
pub(super) enum Got {
    Unset,
    Scalar(String),
    /// Elements of `$@`, `$*`, `a[@]` or `a[*]`: the elements, and whether it was `@`.
    List(Vec<String>, bool),
}

impl Got {
    pub(super) fn is_unset(&self) -> bool {
        match self {
            Got::Unset => true,
            Got::List(items, _) => items.is_empty(),
            Got::Scalar(_) => false,
        }
    }

    pub(super) fn is_null(&self, sh: &Shell) -> bool {
        match self {
            Got::Unset => true,
            Got::Scalar(text) => text.is_empty(),
            Got::List(items, _) => join_star(sh, items).is_empty(),
        }
    }
}

pub(super) fn join_star(sh: &Shell, items: &[String]) -> String {
    let separator = match sh.ifs() {
        None => " ".to_owned(),
        Some(ifs) => ifs.chars().next().map(String::from).unwrap_or_default(),
    };
    let separator = if sh.vars.get("IFS").is_none() {
        " ".to_owned()
    } else {
        separator
    };
    items.join(&separator)
}

pub(super) fn expand_param<'p, 'b>(
    ctx: &'b Ctx<'_>,
    sh: &'b mut Shell,
    expansion: &'p ParamExp,
    quoted: bool,
) -> Boxed<'b, Vec<Field>>
where
    'p: 'b,
{
    Box::pin(async move {
        let kind = if quoted { Kind::Quoted } else { Kind::Expanded };
        let name = param_name(&expansion.param);
        match &expansion.op {
            ParamOp::Invalid(text) => {
                sh.error_text(&format!(
                    "bash: line {}: {}: bad substitution\n",
                    sh.lineno, text
                ))
                .await?;
                return Err(Flow::CommandFailed(1));
            }
            ParamOp::PrefixNames(at) => {
                let prefix = match &expansion.param {
                    Param::Named(name) => name.clone(),
                    _ => String::new(),
                };
                let names: Vec<String> = sh
                    .vars
                    .names()
                    .into_iter()
                    .filter(|n| {
                        n.starts_with(&prefix) && sh.vars.get(n).is_some_and(|v| v.value.is_some())
                    })
                    .collect();
                return Ok(list_fields(sh, names, *at, quoted));
            }
            ParamOp::Keys(at) => {
                let keys = match &expansion.param {
                    Param::Named(name) => array_keys(sh, name),
                    _ => Vec::new(),
                };
                return Ok(list_fields(sh, keys, *at, quoted));
            }
            _ => {}
        }
        if matches!(&expansion.param, Param::Named(name) if name.is_empty()) {
            sh.error_text(&format!(
                "bash: line {}: ${{}}: bad substitution\n",
                sh.lineno
            ))
            .await?;
            return Err(Flow::CommandFailed(1));
        }
        // `${!ref}` where `ref` is a nameref names its target.
        if expansion.indirect
            && matches!(expansion.op, ParamOp::Plain)
            && let Param::Named(name) = &expansion.param
            && let Some(var) = sh.vars.get(name).filter(|v| v.has(vars::NAMEREF))
        {
            let target = match &var.value {
                Some(Value::Scalar(text)) => text.clone(),
                _ => String::new(),
            };
            return Ok(vec![one(target, kind)]);
        }
        let mut got = lookup(ctx, sh, &expansion.param).await?;
        if expansion.indirect {
            let target = match &got {
                Got::Scalar(text) => text.clone(),
                Got::List(items, _) => join_star(sh, items),
                Got::Unset => {
                    if sh.options.nounset {
                        return unbound(sh, &name).await;
                    }
                    sh.error_text(&format!(
                        "bash: line {}: {}: invalid indirect expansion\n",
                        sh.lineno, name
                    ))
                    .await?;
                    return Err(Flow::Discard(1));
                }
            };
            if target.is_empty() && got.is_unset() {
                got = Got::Unset;
            } else {
                let Some(param) = parse_param_ref(&target) else {
                    sh.error_text(&format!(
                        "bash: line {}: {}: invalid variable name\n",
                        sh.lineno, target
                    ))
                    .await?;
                    return Err(Flow::Discard(1));
                };
                got = lookup_owned(ctx, sh, &param).await?;
            }
        }
        if sh.options.nounset && got.is_unset() && !matches!(expansion.op, ParamOp::Default { .. })
        {
            let list_ok = matches!(&expansion.param, Param::Special('@' | '*'))
                || matches!(&expansion.param, Param::Element(_, sub) if matches!(sub.as_literal(), Some("@" | "*")));
            if !list_ok || matches!(&got, Got::Unset) && !list_ok {
                return unbound(sh, &name).await;
            }
        }
        match &expansion.op {
            ParamOp::Plain => Ok(got_fields(sh, got, quoted)),
            ParamOp::Length => {
                let length = match &expansion.param {
                    Param::Special('@' | '*') => sh.positional.len(),
                    Param::Element(_, sub) if matches!(sub.as_literal(), Some("@" | "*")) => {
                        match &got {
                            Got::List(items, _) => items.len(),
                            _ => 0,
                        }
                    }
                    _ => match &got {
                        Got::Scalar(text) => text.chars().count(),
                        Got::List(items, _) => items.len(),
                        Got::Unset => 0,
                    },
                };
                Ok(vec![one(length.to_string(), kind)])
            }
            ParamOp::Default {
                colon,
                kind: which,
                word,
            } => {
                let absent = if *colon {
                    got.is_null(sh)
                } else {
                    got.is_unset()
                };
                match which {
                    DefaultKind::Use => {
                        if absent {
                            default_word(ctx, sh, word, quoted).await
                        } else {
                            Ok(got_fields(sh, got, quoted))
                        }
                    }
                    DefaultKind::Alternative => {
                        if absent {
                            Ok(if quoted {
                                vec![Field {
                                    pieces: Vec::new(),
                                    keep: true,
                                }]
                            } else {
                                Vec::new()
                            })
                        } else {
                            default_word(ctx, sh, word, quoted).await
                        }
                    }
                    DefaultKind::Assign => {
                        if !absent {
                            return Ok(got_fields(sh, got, quoted));
                        }
                        let value = expand_single(ctx, sh, word, Mode::Single).await?;
                        match &expansion.param {
                            Param::Named(var) => {
                                super::super::exec::assign_scalar(sh, var, value.clone(), false)
                                    .await?;
                            }
                            Param::Element(var, sub) => {
                                let index =
                                    super::super::exec::subscript(ctx, sh, var, sub).await?;
                                super::super::exec::assign_element(
                                    sh,
                                    var,
                                    index,
                                    value.clone(),
                                    false,
                                )
                                .await?;
                            }
                            _ => {
                                sh.error_text(&format!(
                                    "bash: line {}: ${}: cannot assign in this way\n",
                                    sh.lineno, name
                                ))
                                .await?;
                                return Err(Flow::Discard(1));
                            }
                        }
                        Ok(vec![one(value, kind)])
                    }
                    DefaultKind::Error => {
                        if !absent {
                            return Ok(got_fields(sh, got, quoted));
                        }
                        let message = expand_single(ctx, sh, word, Mode::Single).await?;
                        let message = if message.is_empty() {
                            if *colon {
                                "parameter null or not set".to_owned()
                            } else {
                                "parameter not set".to_owned()
                            }
                        } else {
                            message
                        };
                        sh.error_text(&format!(
                            "bash: line {}: {}: {}\n",
                            sh.lineno, name, message
                        ))
                        .await?;
                        Err(Flow::ExpansionExit)
                    }
                }
            }
            ParamOp::RemovePrefix { longest, pattern }
            | ParamOp::RemoveSuffix { longest, pattern } => {
                let prefix = matches!(expansion.op, ParamOp::RemovePrefix { .. });
                let compiled = compile_pattern(ctx, sh, pattern).await?;
                let options = MatchOptions::default();
                Ok(map_got(sh, got, quoted, |text| {
                    remove_match(text, &compiled, prefix, *longest, options, &mut 0)
                }))
            }
            ParamOp::Substring { offset, length } => {
                let offset_text = expand_single(ctx, sh, offset, Mode::Single).await?;
                let offset_value = eval_arith(ctx, sh, &offset_text).await?;
                let length_value = match length {
                    Some(word) => {
                        let text = expand_single(ctx, sh, word, Mode::Single).await?;
                        Some(eval_arith(ctx, sh, &text).await?)
                    }
                    None => None,
                };
                substring(
                    ctx,
                    sh,
                    &expansion.param,
                    got,
                    offset_value,
                    length_value,
                    quoted,
                )
                .await
            }
            ParamOp::Replace {
                kind: which,
                pattern,
                replacement,
            } => {
                let compiled = compile_pattern(ctx, sh, pattern).await?;
                let replacement = match replacement {
                    Some(word) => expand_pattern(ctx, sh, word).await?,
                    None => Vec::new(),
                };
                let ampersand = sh.options.shopt("patsub_replacement");
                let nocase = sh.options.shopt("nocasematch");
                let empty_pattern = pattern.parts.is_empty();
                Ok(map_got(sh, got, quoted, |text| {
                    if empty_pattern && matches!(which, ReplaceKind::First | ReplaceKind::All) {
                        return text.to_owned();
                    }
                    replace(
                        text,
                        &compiled,
                        *which,
                        &replacement,
                        ampersand,
                        nocase,
                        &mut 0,
                    )
                }))
            }
            ParamOp::Case {
                upper,
                all,
                toggle,
                pattern,
            } => {
                let compiled = match pattern {
                    Some(word) => Some(compile_pattern(ctx, sh, word).await?),
                    None => None,
                };
                Ok(map_got(sh, got, quoted, |text| {
                    change_case(text, *upper, *all, *toggle, compiled.as_ref())
                }))
            }
            ParamOp::Transform(op) => transform(ctx, sh, &expansion.param, got, *op, quoted).await,
            ParamOp::PrefixNames(_) | ParamOp::Keys(_) | ParamOp::Invalid(_) => Ok(Vec::new()),
        }
    })
}

/// The word of `${x:-word}` or `${x:+word}`: unquoted, its literal text splits as an expansion's does.
pub(super) async fn default_word(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    word: &Word,
    quoted: bool,
) -> Result<Vec<Field>, Flow> {
    let saved = std::mem::replace(&mut sh.exec.literal_splits, !quoted && !sh.exec.single_word);
    let fields = expand_parts(ctx, sh, &word.parts, quoted, !quoted).await;
    sh.exec.literal_splits = saved;
    fields
}

pub(super) async fn unbound<T>(sh: &mut Shell, name: &str) -> Result<T, Flow> {
    sh.error_text(&format!(
        "bash: line {}: {}: unbound variable\n",
        sh.lineno, name
    ))
    .await?;
    Err(Flow::ExpansionExit)
}

pub(super) fn one(text: String, kind: Kind) -> Field {
    Field {
        keep: kind == Kind::Quoted,
        pieces: vec![Piece { text, kind }],
    }
}

pub(super) fn list_fields(sh: &Shell, items: Vec<String>, at: bool, quoted: bool) -> Vec<Field> {
    got_fields(sh, Got::List(items, at), quoted)
}

pub(super) fn got_fields(sh: &Shell, got: Got, quoted: bool) -> Vec<Field> {
    let kind = if quoted { Kind::Quoted } else { Kind::Expanded };
    match got {
        Got::Unset => vec![Field {
            pieces: Vec::new(),
            keep: false,
        }],
        Got::Scalar(text) => vec![one(text, kind)],
        Got::List(items, at) => {
            if (quoted || sh.exec.single_word) && !at {
                return vec![one(join_star(sh, &items), kind)];
            }
            if items.is_empty() {
                return vec![Field {
                    pieces: Vec::new(),
                    keep: false,
                }];
            }
            items.into_iter().map(|item| one(item, kind)).collect()
        }
    }
}

pub(super) fn map_got(
    sh: &Shell,
    got: Got,
    quoted: bool,
    f: impl Fn(&str) -> String,
) -> Vec<Field> {
    let mapped = match got {
        Got::Unset => Got::Unset,
        Got::Scalar(text) => Got::Scalar(f(&text)),
        Got::List(items, at) => Got::List(items.iter().map(|item| f(item)).collect(), at),
    };
    got_fields(sh, mapped, quoted)
}

pub(super) fn param_name(param: &Param) -> String {
    match param {
        Param::Named(name) => name.clone(),
        Param::Positional(n) => n.to_string(),
        Param::Special(c) => c.to_string(),
        Param::Element(name, sub) => format!("{}[{}]", name, sub.static_text().unwrap_or_default()),
    }
}

/// Parse an indirect reference: `name`, `name[sub]`, a number or a special.
pub(super) fn parse_param_ref(text: &str) -> Option<Param> {
    if is_name(text) {
        return Some(Param::Named(text.to_owned()));
    }
    if let Ok(number) = text.parse::<u32>() {
        return Some(if number == 0 {
            Param::Special('0')
        } else {
            Param::Positional(number)
        });
    }
    if let [c] = text.chars().collect::<Vec<char>>().as_slice()
        && "@*#?-$!".contains(*c)
    {
        return Some(Param::Special(*c));
    }
    let open = text.find('[')?;
    let name = text.get(..open)?;
    let sub = text.get(open.saturating_add(1)..)?.strip_suffix(']')?;
    if !is_name(name) {
        return None;
    }
    let word = Word {
        parts: vec![WordPart::Literal(sub.to_owned())],
        span: Default::default(),
    };
    Some(Param::Element(name.to_owned(), Box::new(word)))
}

pub(super) async fn lookup_owned(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    param: &Param,
) -> Result<Got, Flow> {
    match param {
        Param::Element(name, sub) => {
            let name = name.clone();
            let text = sub.static_text().unwrap_or_default();
            if text == "@" || text == "*" {
                return Ok(Got::List(array_values(sh, &name), text == "@"));
            }
            element_by_text(ctx, sh, &name, &text).await
        }
        other => match named_element(ctx, sh, other).await? {
            Some(got) => Ok(got),
            None => lookup_simple(sh, other),
        },
    }
}

pub(super) async fn lookup(ctx: &Ctx<'_>, sh: &mut Shell, param: &Param) -> Result<Got, Flow> {
    match param {
        Param::Element(name, sub) => {
            let name = super::super::exec::resolve_nameref(sh, name);
            if let Some(text) = sub.as_literal()
                && (text == "@" || text == "*")
            {
                if !sh.vars.get(&name).is_some_and(|v| v.value.is_some()) {
                    return Ok(Got::List(Vec::new(), text == "@"));
                }
                return Ok(Got::List(array_values(sh, &name), text == "@"));
            }
            let index = super::super::exec::subscript(ctx, sh, &name, sub).await?;
            if let super::super::exec::Index::Number(n) = index
                && before_first(sh, &name, n)
            {
                let text = format!("bash: line {}: {name}: bad array subscript\n", sh.lineno);
                sh.error_text(&text).await?;
                return Ok(Got::Unset);
            }
            Ok(element(sh, &name, &index))
        }
        other => match named_element(ctx, sh, other).await? {
            Some(got) => Ok(got),
            None => lookup_simple(sh, other),
        },
    }
}

/// Whether a negative index counts back past the start: any negative index of a scalar does.
pub(super) fn before_first(sh: &Shell, name: &str, n: i64) -> bool {
    if n >= 0 {
        return false;
    }
    let end = match sh.vars.get(name).and_then(|var| var.value.as_ref()) {
        Some(Value::Indexed(map)) => map
            .keys()
            .next_back()
            .map_or(0, |last| last.saturating_add(1)),
        Some(Value::Scalar(_)) => 0,
        Some(Value::Assoc(_)) | None => return false,
    };
    end.saturating_add(n) < 0
}

/// A name whose nameref points at one element, `declare -n r='a[1]'`, looked up as that element.
pub(super) async fn named_element(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    param: &Param,
) -> Result<Option<Got>, Flow> {
    let Param::Named(name) = param else {
        return Ok(None);
    };
    let resolved = super::super::exec::resolve_nameref(sh, name);
    let Some((base, sub)) = super::super::exec::split_element(&resolved) else {
        return Ok(None);
    };
    let (base, sub) = (base.to_owned(), sub.to_owned());
    element_by_text(ctx, sh, &base, &sub).await.map(Some)
}

pub(super) async fn element_by_text(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    text: &str,
) -> Result<Got, Flow> {
    let is_assoc = sh.vars.get(name).is_some_and(vars::Var::is_assoc);
    let index = if is_assoc {
        super::super::exec::Index::Key(text.to_owned())
    } else {
        super::super::exec::Index::Number(eval_arith(ctx, sh, text).await?)
    };
    Ok(element(sh, name, &index))
}

pub(super) fn element(sh: &Shell, name: &str, index: &super::super::exec::Index) -> Got {
    let Some(var) = sh.vars.get(name) else {
        return Got::Unset;
    };
    match (&var.value, index) {
        (Some(Value::Indexed(map)), super::super::exec::Index::Number(n)) => {
            let key = if *n < 0 {
                let last = map.keys().next_back().copied().unwrap_or(-1);
                last.saturating_add(1).saturating_add(*n)
            } else {
                *n
            };
            map.get(&key).map_or(Got::Unset, |v| Got::Scalar(v.clone()))
        }
        (Some(Value::Assoc(map)), super::super::exec::Index::Key(key)) => {
            map.get(key).map_or(Got::Unset, |v| Got::Scalar(v.clone()))
        }
        (Some(Value::Assoc(map)), super::super::exec::Index::Number(n)) => map
            .get(&n.to_string())
            .map_or(Got::Unset, |v| Got::Scalar(v.clone())),
        (Some(Value::Scalar(text)), super::super::exec::Index::Number(0 | -1)) => {
            Got::Scalar(text.clone())
        }
        _ => Got::Unset,
    }
}

pub fn array_values(sh: &Shell, name: &str) -> Vec<String> {
    match sh.vars.get(name).and_then(|var| var.value.as_ref()) {
        Some(Value::Indexed(map)) => map.values().cloned().collect(),
        Some(Value::Assoc(map)) => map.iter().map(|(_, v)| v.clone()).collect(),
        Some(Value::Scalar(text)) => vec![text.clone()],
        None => Vec::new(),
    }
}

pub fn array_keys(sh: &Shell, name: &str) -> Vec<String> {
    match sh.vars.get(name).and_then(|var| var.value.as_ref()) {
        Some(Value::Indexed(map)) => map.keys().map(i64::to_string).collect(),
        Some(Value::Assoc(map)) => map.iter().map(|(k, _)| k.clone()).collect(),
        Some(Value::Scalar(_)) => vec!["0".to_owned()],
        None => Vec::new(),
    }
}

pub(super) fn lookup_simple(sh: &Shell, param: &Param) -> Result<Got, Flow> {
    Ok(match param {
        Param::Named(name) => {
            let name = super::super::exec::resolve_nameref(sh, name);
            match special_var(sh, &name) {
                Some(value) => Got::Scalar(value),
                None => sh.get_var(&name).map_or(Got::Unset, Got::Scalar),
            }
        }
        Param::Positional(n) => {
            let index = usize::try_from(*n).unwrap_or(usize::MAX).saturating_sub(1);
            sh.positional
                .get(index)
                .map_or(Got::Unset, |v| Got::Scalar(v.clone()))
        }
        Param::Special(c) => match c {
            '@' => Got::List(sh.positional.clone(), true),
            '*' => Got::List(sh.positional.clone(), false),
            '#' => Got::Scalar(sh.positional.len().to_string()),
            '?' => Got::Scalar(sh.last_status.to_string()),
            '-' => Got::Scalar(sh.options.flags()),
            '$' => Got::Scalar(sh.pid.to_string()),
            '!' => sh
                .last_job_pid
                .map_or(Got::Unset, |pid| Got::Scalar(pid.to_string())),
            '0' => Got::Scalar(sh.arg0.clone()),
            _ => Got::Unset,
        },
        Param::Element(..) => Got::Unset,
    })
}

/// The shell's own dynamic variables.
pub(super) fn special_var(sh: &Shell, name: &str) -> Option<String> {
    match name {
        "LINENO" => Some(sh.lineno.to_string()),
        "BASHPID" => Some(sh.bash_pid.to_string()),
        "BASH_SUBSHELL" => Some(sh.subshell.to_string()),
        "SHELLOPTS" => Some(shellopts(sh)),
        "BASHOPTS" => Some(bashopts(sh)),
        _ => None,
    }
}

pub fn shellopts(sh: &Shell) -> String {
    super::super::shell::Options::set_names()
        .iter()
        .filter(|name| sh.options.get_set_option(name).unwrap_or(false))
        .copied()
        .collect::<Vec<&str>>()
        .join(":")
}

pub fn bashopts(sh: &Shell) -> String {
    sh.options
        .shopt
        .iter()
        .filter(|(_, on)| **on)
        .map(|(name, _)| *name)
        .collect::<Vec<&str>>()
        .join(":")
}

// -- operators ---------------------------------------------------------------
