//! Parameter transformation operations: slicing, pattern removal, replacement, and case conversion.

use super::param::*;
use super::*;

pub(super) fn remove_match(
    text: &str,
    pattern: &Pattern,
    prefix: bool,
    longest: bool,
    options: MatchOptions,
    steps: &mut u64,
) -> String {
    let chars: Vec<char> = text.chars().collect();
    let len = chars.len();
    match pattern.cut(&chars, prefix, longest, options.nocase, steps) {
        Some(cut) if prefix => chars.get(cut..).unwrap_or_default().iter().collect(),
        Some(cut) => chars
            .get(..len.saturating_sub(cut))
            .unwrap_or_default()
            .iter()
            .collect(),
        None => text.to_owned(),
    }
}

pub(super) fn replace(
    text: &str,
    pattern: &Pattern,
    which: ReplaceKind,
    replacement: &[PatChar],
    ampersand: bool,
    nocase: bool,
    steps: &mut u64,
) -> String {
    let chars: Vec<char> = text.chars().collect();
    let len = chars.len();
    let options = MatchOptions {
        nocase,
        ..MatchOptions::default()
    };
    let render = |matched: &[char]| -> String {
        let mut out = String::new();
        let mut index = 0;
        while let Some(&(ch, quoted)) = replacement.get(index) {
            if ch == '\\' && !quoted {
                if let Some(&(next, _)) = replacement.get(index.saturating_add(1))
                    && (next == '&' || next == '\\')
                {
                    out.push(next);
                    index = index.saturating_add(2);
                    continue;
                }
                out.push('\\');
            } else if ch == '&' && !quoted && ampersand {
                out.extend(matched.iter());
            } else {
                out.push(ch);
            }
            index = index.saturating_add(1);
        }
        out
    };
    match which {
        ReplaceKind::Prefix => match pattern.cut(&chars, true, true, nocase, steps) {
            Some(cut) => {
                let mut out = render(chars.get(..cut).unwrap_or_default());
                out.extend(chars.get(cut..).unwrap_or_default());
                out
            }
            None => text.to_owned(),
        },
        ReplaceKind::Suffix => match pattern.cut(&chars, false, true, nocase, steps) {
            Some(cut) => {
                let from = len.saturating_sub(cut);
                let mut out: String = chars.get(..from).unwrap_or_default().iter().collect();
                out.push_str(&render(chars.get(from..).unwrap_or_default()));
                out
            }
            None => text.to_owned(),
        },
        ReplaceKind::First | ReplaceKind::All => {
            // An empty value a pattern matches is replaced once, as bash does; elsewhere an empty
            // match replaces nothing.
            if len == 0 && pattern.matches_chars(&[], options) {
                return render(&[]);
            }
            let mut out = String::new();
            let mut start = 0;
            while start <= len {
                let Some((from, end)) = pattern.find(&chars, start, nocase, steps) else {
                    break;
                };
                out.extend(chars.get(start..from).unwrap_or_default());
                if end > from {
                    out.push_str(&render(chars.get(from..end).unwrap_or_default()));
                    start = end;
                    if which == ReplaceKind::First {
                        break;
                    }
                } else {
                    // An empty match replaces nothing and moves on.
                    out.extend(chars.get(from));
                    start = from.saturating_add(1);
                }
            }
            out.extend(chars.get(start..).unwrap_or_default());
            out
        }
    }
}

pub(super) fn change_case(
    text: &str,
    upper: bool,
    all: bool,
    toggle: bool,
    pattern: Option<&Pattern>,
) -> String {
    let mut out = String::new();
    for (index, ch) in text.chars().enumerate() {
        let eligible = (all || index == 0)
            && pattern.is_none_or(|p| p.matches(&ch.to_string(), MatchOptions::default()));
        if !eligible {
            out.push(ch);
            continue;
        }
        if toggle {
            if ch.is_uppercase() {
                out.extend(ch.to_lowercase());
            } else {
                out.extend(ch.to_uppercase());
            }
        } else if upper {
            out.extend(ch.to_uppercase());
        } else {
            out.extend(ch.to_lowercase());
        }
    }
    out
}

pub(super) async fn substring(
    _ctx: &Ctx<'_>,
    sh: &mut Shell,
    param: &Param,
    got: Got,
    offset: i64,
    length: Option<i64>,
    quoted: bool,
) -> Result<Vec<Field>, Flow> {
    match got {
        Got::Unset => Ok(got_fields(sh, Got::Unset, quoted)),
        Got::Scalar(text) => {
            let chars: Vec<char> = text.chars().collect();
            let len = i64::try_from(chars.len()).unwrap_or(i64::MAX);
            let start = if offset < 0 {
                len.saturating_add(offset)
            } else {
                offset
            };
            if start < 0 || start > len {
                return Ok(got_fields(sh, Got::Scalar(String::new()), quoted));
            }
            let end = match length {
                None => len,
                Some(n) if n < 0 => {
                    let end = len.saturating_add(n);
                    if end < start {
                        sh.error_text(&format!(
                            "bash: line {}: {}: substring expression < 0\n",
                            sh.lineno, n
                        ))
                        .await?;
                        return Err(Flow::Discard(1));
                    }
                    end
                }
                Some(n) => start.saturating_add(n).min(len),
            };
            let from = usize::try_from(start).unwrap_or(0);
            let to = usize::try_from(end).unwrap_or(0);
            let piece: String = chars
                .get(from..to.max(from))
                .unwrap_or_default()
                .iter()
                .collect();
            Ok(got_fields(sh, Got::Scalar(piece), quoted))
        }
        Got::List(items, at) => {
            let positional = matches!(param, Param::Special('@' | '*'));
            // For `$@`, index 0 is `$0`; for arrays, offsets count indices.
            let entries: Vec<(i64, String)> = if positional {
                std::iter::once((0, sh.arg0.clone()))
                    .chain(
                        items
                            .into_iter()
                            .enumerate()
                            .map(|(i, v)| (i64::try_from(i).unwrap_or(0).saturating_add(1), v)),
                    )
                    .collect()
            } else if let Param::Element(name, _) = param {
                match sh.vars.get(name).and_then(|v| v.value.as_ref()) {
                    Some(Value::Indexed(map)) => map.iter().map(|(k, v)| (*k, v.clone())).collect(),
                    _ => items
                        .into_iter()
                        .enumerate()
                        .map(|(i, v)| (i64::try_from(i).unwrap_or(0), v))
                        .collect(),
                }
            } else {
                items
                    .into_iter()
                    .enumerate()
                    .map(|(i, v)| (i64::try_from(i).unwrap_or(0), v))
                    .collect()
            };
            let top = entries.last().map_or(0, |(k, _)| k.saturating_add(1));
            let start = if offset < 0 {
                top.saturating_add(offset)
            } else {
                offset
            };
            if offset < 0 && start < 0 {
                return Ok(got_fields(sh, Got::List(Vec::new(), at), quoted));
            }
            if let Some(n) = length
                && n < 0
            {
                sh.error_text(&format!(
                    "bash: line {}: {}: substring expression < 0\n",
                    sh.lineno, n
                ))
                .await?;
                return Err(Flow::Discard(1));
            }
            let mut selected: Vec<String> = entries
                .into_iter()
                .filter(|(k, _)| *k >= start)
                .map(|(_, v)| v)
                .collect();
            if let Some(n) = length {
                selected.truncate(usize::try_from(n).unwrap_or(0));
            }
            Ok(got_fields(sh, Got::List(selected, at), quoted))
        }
    }
}

pub(super) async fn transform(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    param: &Param,
    got: Got,
    op: char,
    quoted: bool,
) -> Result<Vec<Field>, Flow> {
    let _ = ctx;
    let name = match param {
        Param::Named(name) | Param::Element(name, _) => name.clone(),
        _ => String::new(),
    };
    match op {
        'Q' => Ok(map_got(sh, got, quoted, quote::single)),
        'E' => Ok(map_got(sh, got, quoted, quote::ansi_decode)),
        'P' => Ok(map_got(sh, got, quoted, str::to_owned)),
        'U' => Ok(map_got(sh, got, quoted, |text| text.to_uppercase())),
        'u' => Ok(map_got(sh, got, quoted, |text| {
            change_case(text, true, false, false, None)
        })),
        'L' => Ok(map_got(sh, got, quoted, |text| text.to_lowercase())),
        'a' => {
            let attrs = sh
                .vars
                .get(&name)
                .map(quote::attr_letters)
                .unwrap_or_default();
            let items = match &got {
                Got::List(items, at) => {
                    Got::List(items.iter().map(|_| attrs.clone()).collect(), *at)
                }
                _ => Got::Scalar(attrs),
            };
            Ok(got_fields(sh, items, quoted))
        }
        'A' => {
            if got.is_unset() {
                return Ok(got_fields(sh, Got::Unset, quoted));
            }
            let whole = matches!(param, Param::Element(_, sub) if matches!(sub.as_literal(), Some("@" | "*")));
            if whole && let Some(var) = sh.vars.get(&name) {
                let text = quote::declaration(&name, var);
                return Ok(vec![one(
                    text,
                    if quoted { Kind::Quoted } else { Kind::Expanded },
                )]);
            }
            let text = match sh.vars.get(&name) {
                Some(var) if !name.is_empty() => {
                    let flags = quote::attr_letters(var);
                    let value = match &got {
                        Got::Scalar(text) => text.clone(),
                        Got::List(items, _) => items.first().cloned().unwrap_or_default(),
                        Got::Unset => String::new(),
                    };
                    if flags.is_empty() {
                        format!("{}={}", name, quote::single(&value))
                    } else {
                        format!("declare -{} {}={}", flags, name, quote::single(&value))
                    }
                }
                _ => match &got {
                    Got::Scalar(text) => quote::single(text),
                    _ => String::new(),
                },
            };
            Ok(vec![one(
                text,
                if quoted { Kind::Quoted } else { Kind::Expanded },
            )])
        }
        'K' | 'k' => {
            let pairs: Vec<(String, String)> =
                match sh.vars.get(&name).and_then(|v| v.value.as_ref()) {
                    Some(Value::Indexed(map)) => map
                        .iter()
                        .map(|(k, v)| (k.to_string(), v.clone()))
                        .collect(),
                    Some(Value::Assoc(map)) => {
                        map.iter().map(|(k, v)| (k.clone(), v.clone())).collect()
                    }
                    _ => {
                        return Ok(map_got(sh, got, quoted, quote::single));
                    }
                };
            let whole = matches!(param, Param::Element(_, sub) if matches!(sub.as_literal(), Some("@" | "*")));
            if !whole {
                return Ok(map_got(sh, got, quoted, quote::single));
            }
            let assoc = sh.vars.get(&name).is_some_and(vars::Var::is_assoc);
            let quote_key = |k: &str| {
                if assoc {
                    quote::assoc_key(k)
                } else {
                    k.to_owned()
                }
            };
            if op == 'K' {
                let mut words = Vec::new();
                for (k, v) in &pairs {
                    words.push(format!("{} {}", quote_key(k), quote::double(v)));
                }
                let mut text = words.join(" ");
                if assoc {
                    text.push(' ');
                }
                Ok(vec![one(
                    text,
                    if quoted { Kind::Quoted } else { Kind::Expanded },
                )])
            } else {
                let mut items = Vec::new();
                for (k, v) in pairs {
                    items.push(k);
                    items.push(v);
                }
                Ok(got_fields(sh, Got::List(items, true), quoted))
            }
        }
        _ => {
            if got.is_unset() {
                return Ok(Vec::new());
            }
            sh.error_text(&format!(
                "bash: line {}: ${{{}@{}}}: bad substitution\n",
                sh.lineno,
                param_name(param),
                op
            ))
            .await?;
            Err(Flow::ExpansionExit)
        }
    }
}
