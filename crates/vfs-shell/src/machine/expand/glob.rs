use super::*;

// ---------------------------------------------------------------------------
// Arithmetic
// ---------------------------------------------------------------------------

/// Evaluate arithmetic text; an error ends the rest of the line, as bash does.
pub async fn eval_arith(ctx: &Ctx<'_>, sh: &mut Shell, text: &str) -> Result<i64, Flow> {
    let _ = ctx;
    match arith::evaluate(sh, text) {
        Ok(value) => Ok(value),
        Err(ArithFailure::Error(message)) => {
            sh.error_text(&format!("bash: line {}: {}\n", sh.lineno, message))
                .await?;
            Err(Flow::Discard(1))
        }
        Err(ArithFailure::Unbound(message)) => {
            sh.error_text(&format!("bash: line {}: {}\n", sh.lineno, message))
                .await?;
            Err(Flow::ExpansionExit)
        }
        Err(ArithFailure::Flow(flow)) => Err(flow),
    }
}

// ---------------------------------------------------------------------------
// Pathname expansion
// ---------------------------------------------------------------------------

pub(super) async fn glob(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    chars: &[PatChar],
) -> Result<Option<Vec<String>>, Flow> {
    let _ = ctx;
    let text: String = chars.iter().map(|(c, _)| *c).collect();
    let absolute = text.starts_with('/');
    // Split into components on unquoted and quoted slashes alike.
    let mut components: Vec<Vec<PatChar>> = vec![Vec::new()];
    for &(ch, quoted) in chars {
        if ch == '/' {
            components.push(Vec::new());
        } else if let Some(last) = components.last_mut() {
            last.push((ch, quoted));
        }
    }
    let extglob = sh.options.shopt("extglob");
    let options = MatchOptions {
        nocase: sh.options.shopt("nocaseglob"),
        path: true,
        dotglob: sh.options.shopt("dotglob") || sh.has_var("GLOBIGNORE"),
    };
    let globstar = sh.options.shopt("globstar");
    // Each candidate is (display path, absolute path, whether it must be a directory).
    let base_abs = if absolute {
        "/".to_owned()
    } else {
        sh.cwd.clone()
    };
    let mut candidates: Vec<(String, String)> = vec![(
        if absolute {
            "/".to_owned()
        } else {
            String::new()
        },
        base_abs,
    )];
    let mut visits = 0usize;
    let last_index = components.len().saturating_sub(1);
    for (index, component) in components.iter().enumerate() {
        if index == 0 && absolute {
            continue;
        }
        let is_last = index == last_index;
        if component.is_empty() {
            // A trailing slash: keep only directories.
            if is_last {
                let mut kept = Vec::new();
                for (shown, abs) in candidates {
                    // `**/` matches the directories below, not the one it starts in.
                    if !shown.is_empty() && is_dir(sh, &abs).await? {
                        kept.push((format!("{shown}/"), abs));
                    }
                }
                candidates = kept;
            }
            continue;
        }
        let literal = !has_glob(component, extglob);
        let mut next = Vec::new();
        if literal {
            let name: String = component.iter().map(|(c, _)| *c).collect();
            for (shown, abs) in candidates {
                let shown = join_display(&shown, &name);
                let abs = join_abs(&abs, &name);
                if is_last {
                    if exists(sh, &abs).await? {
                        next.push((shown, abs));
                    }
                } else {
                    next.push((shown, abs));
                }
            }
            candidates = next;
            continue;
        }
        let star_star =
            globstar && component.len() == 2 && component.iter().all(|(c, q)| *c == '*' && !q);
        let pattern = Pattern::compile(component, extglob);
        let dot_pattern = component.first().is_some_and(|(c, _)| *c == '.');
        for (shown, abs) in candidates {
            if star_star {
                // `**` matches this directory and every directory below it, and files too when last.
                let mut stack = vec![(shown.clone(), abs.clone())];
                if !is_last {
                    next.push((shown.clone(), abs.clone()));
                } else if !shown.is_empty() && shown != "/" && is_dir(sh, &abs).await? {
                    // A last `**` under a directory names that directory too, as `dir/`.
                    next.push((format!("{shown}/"), abs.clone()));
                }
                while let Some((dir_shown, dir_abs)) = stack.pop() {
                    let entries = list_dir(sh, &dir_abs).await?;
                    visits = visits.saturating_add(entries.len());
                    if visits > GLOB_VISITS {
                        return Err(Flow::Fatal(super::super::Fatal::Budget(
                            crate::syntax::BudgetKey::GlobVisits,
                            GLOB_VISITS as u64,
                        )));
                    }
                    let mut subdirs = Vec::new();
                    for entry in entries {
                        if entry.name.starts_with('.') && !options.dotglob {
                            continue;
                        }
                        let child_shown = join_display(&dir_shown, &entry.name);
                        let child_abs = join_abs(&dir_abs, &entry.name);
                        if entry.kind == EntryKind::Directory {
                            subdirs.push((child_shown.clone(), child_abs.clone()));
                            next.push((child_shown, child_abs));
                        } else if is_last {
                            next.push((child_shown, child_abs));
                        }
                    }
                    for subdir in subdirs.into_iter().rev() {
                        stack.push(subdir);
                    }
                }
                continue;
            }
            let entries = list_dir(sh, &abs).await?;
            visits = visits.saturating_add(entries.len());
            if visits > GLOB_VISITS {
                return Err(Flow::Fatal(super::super::Fatal::Budget(
                    crate::syntax::BudgetKey::GlobVisits,
                    GLOB_VISITS as u64,
                )));
            }
            let mut names: Vec<Entry> = entries;
            if dot_pattern || options.dotglob {
                let skip_dots =
                    sh.options.shopt("globskipdots") && !dot_pattern_explicit(component);
                if (!skip_dots || dot_pattern) && !sh.options.shopt("globskipdots") {
                    names.push(Entry {
                        name: ".".to_owned(),
                        kind: EntryKind::Directory,
                        executable: false,
                        readable: false,
                        writable: false,
                    });
                    names.push(Entry {
                        name: "..".to_owned(),
                        kind: EntryKind::Directory,
                        executable: false,
                        readable: false,
                        writable: false,
                    });
                }
            }
            for entry in names {
                if !is_last && entry.kind != EntryKind::Directory {
                    continue;
                }
                let matches = if entry.name.starts_with('.') && !options.dotglob && !dot_pattern {
                    false
                } else {
                    pattern.matches(&entry.name, options)
                };
                if matches {
                    next.push((
                        join_display(&shown, &entry.name),
                        join_abs(&abs, &entry.name),
                    ));
                }
            }
        }
        candidates = next;
    }
    let mut results: Vec<String> = candidates.into_iter().map(|(shown, _)| shown).collect();
    if let Some(ignore) = sh.get_var("GLOBIGNORE") {
        let patterns: Vec<Pattern> = ignore
            .split(':')
            .filter(|p| !p.is_empty())
            .map(|p| Pattern::compile(&p.chars().map(|c| (c, false)).collect::<Vec<_>>(), extglob))
            .collect();
        results.retain(|path| {
            let base = path.rsplit('/').next().unwrap_or(path);
            base != "."
                && base != ".."
                && !patterns
                    .iter()
                    .any(|p| p.matches(path, MatchOptions::default()))
        });
    }
    if results.is_empty() {
        return Ok(None);
    }
    results.sort_by(|a, b| glob_order(a, b));
    results.dedup();
    Ok(Some(results))
}

pub(super) fn dot_pattern_explicit(component: &[PatChar]) -> bool {
    component.first().is_some_and(|(c, _)| *c == '.')
}

/// Bash sorts glob results by the locale's collation; under C.UTF-8 that is code point order.
pub(super) fn glob_order(a: &str, b: &str) -> std::cmp::Ordering {
    a.cmp(b)
}

pub(super) fn join_display(base: &str, name: &str) -> String {
    if base.is_empty() {
        name.to_owned()
    } else if base.ends_with('/') {
        format!("{base}{name}")
    } else {
        format!("{base}/{name}")
    }
}

/// `name` under `base`, with `.` and `..` resolved, since the host names no path through them.
pub fn join_abs(base: &str, name: &str) -> String {
    if name == "." || name == ".." {
        return super::super::exec::normalize(&format!("{base}/{name}"));
    }
    if base.ends_with('/') {
        format!("{base}{name}")
    } else {
        format!("{base}/{name}")
    }
}

pub(super) async fn list_dir(sh: &mut Shell, path: &str) -> Result<Vec<Entry>, Flow> {
    // A file a redirection opened exists from that moment, as in bash, so it is written first.
    Ok(super::super::files::list_all(sh, path)
        .await?
        .unwrap_or_default())
}

pub(super) async fn is_dir(sh: &mut Shell, path: &str) -> Result<bool, Flow> {
    let reply = sh.stat_path(path).await?;
    Ok(matches!(
        reply,
        Reply::Stat {
            kind: EntryKind::Directory,
            ..
        }
    ))
}

pub(super) async fn exists(sh: &mut Shell, path: &str) -> Result<bool, Flow> {
    let reply = sh.stat_path(path).await?;
    Ok(matches!(reply, Reply::Stat { .. }))
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::arithmetic_side_effects)]
mod tests {
    use super::super::ops::{remove_match, replace};
    use super::*;

    fn compiled(source: &str) -> Pattern {
        let chars: Vec<PatChar> = source.chars().map(|c| (c, false)).collect();
        Pattern::compile(&chars, false)
    }

    /// The steps an operator spends on `text(n)` and on `text(2n)`.
    fn doubled(text: impl Fn(usize) -> String, run: impl Fn(&str, &mut u64)) -> (u64, u64) {
        let mut counts = [0u64; 2];
        for (slot, n) in counts.iter_mut().zip([400, 800]) {
            run(&text(n), slot);
        }
        (counts[0], counts[1])
    }

    fn assert_linear(name: &str, (small, large): (u64, u64)) {
        assert!(small > 0, "{name}: no steps counted");
        assert!(
            large <= 2 * small + 1_000,
            "{name}: {small} steps, then {large} on twice the text"
        );
    }

    fn a_run(n: usize) -> String {
        "a".repeat(n)
    }

    #[test]
    fn every_affix_cut_costs_steps_linear_in_the_text() {
        let pattern = compiled("a*b*a");
        for (name, prefix, longest) in [
            ("${x#}", true, false),
            ("${x##}", true, true),
            ("${x%}", false, false),
            ("${x%%}", false, true),
        ] {
            let counts = doubled(a_run, |text, steps| {
                let out = remove_match(
                    text,
                    &pattern,
                    prefix,
                    longest,
                    MatchOptions::default(),
                    steps,
                );
                assert_eq!(out, text);
            });
            assert_linear(name, counts);
        }
    }

    #[test]
    fn every_replace_form_costs_steps_linear_in_the_text() {
        let dash = [('-', false)];
        let forms = [
            ("${x/a*b/-}", "a*b", ReplaceKind::First),
            ("${x//a*b/-}", "a*b", ReplaceKind::All),
            ("${x/#a*b/-}", "a*b", ReplaceKind::Prefix),
            ("${x/%a*b/-}", "a*b", ReplaceKind::Suffix),
        ];
        for (name, source, which) in forms {
            let pattern = compiled(source);
            let counts = doubled(a_run, |text, steps| {
                assert_eq!(
                    replace(text, &pattern, which, &dash, false, false, steps),
                    text
                );
            });
            assert_linear(name, counts);
        }
    }

    #[test]
    fn replacing_many_matches_costs_steps_linear_in_the_text() {
        let dash = [('-', false)];
        let pattern = compiled("b");
        let counts = doubled(
            |n| "ab".repeat(n),
            |text, steps| {
                let out = replace(text, &pattern, ReplaceKind::All, &dash, false, false, steps);
                assert_eq!(out, text.replace('b', "-"));
            },
        );
        assert_linear("${x//b/-}", counts);
    }
}
