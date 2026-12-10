//! Post-parse runtime policy validation: rejects refused command words anywhere in a parsed
//! [`Script`] before execution begins, keeping `syntax::parse` pure bash grammar.

use crate::syntax::ast::{
    AndOr, Arg, AssignValue, Assignment, Command, CompoundCommand, CondExpr, List, Param, ParamOp,
    Pipeline, RedirTarget, Redirect, Script, Word, WordPart,
};
use crate::syntax::{ParseError, Position, REFUSED};

/// Walk `script` in source order and reject any statically named refused command word.
pub fn check_refused(script: &Script) -> Result<(), ParseError> {
    check_list(script, &script.body)?;
    for doc in &script.heredocs {
        check_word(script, &doc.body)?;
    }
    Ok(())
}

fn position_in(script: &Script, offset: u32) -> Position {
    let index = script.line_starts.partition_point(|start| *start <= offset);
    let line_start = index
        .checked_sub(1)
        .and_then(|i| script.line_starts.get(i))
        .copied()
        .unwrap_or(0);
    Position {
        line: u32::try_from(index).unwrap_or(u32::MAX).max(1),
        column: offset.saturating_sub(line_start).saturating_add(1),
        offset,
    }
}

fn check_list(script: &Script, list: &List) -> Result<(), ParseError> {
    for item in &list.items {
        check_and_or(script, &item.and_or)?;
    }
    Ok(())
}

fn check_and_or(script: &Script, and_or: &AndOr) -> Result<(), ParseError> {
    check_pipeline(script, &and_or.first)?;
    for (_, pipeline) in &and_or.rest {
        check_pipeline(script, pipeline)?;
    }
    Ok(())
}

fn check_pipeline(script: &Script, pipeline: &Pipeline) -> Result<(), ParseError> {
    for stage in &pipeline.stages {
        check_command(script, &stage.command)?;
    }
    Ok(())
}

fn check_command(script: &Script, command: &Command) -> Result<(), ParseError> {
    match command {
        Command::Simple(simple) => {
            for assign in &simple.assignments {
                check_assignment(script, assign)?;
            }
            if let Some(Arg::Word(first)) = simple.words.first()
                && let Some(name) = first.static_text()
                && let Some(&(construct, reason)) =
                    REFUSED.iter().find(|(refused, _)| *refused == name)
            {
                return Err(ParseError::Refused(
                    position_in(script, first.span.start),
                    construct,
                    reason,
                ));
            }
            for arg in &simple.words {
                match arg {
                    Arg::Word(word) => check_word(script, word)?,
                    Arg::Assign(assign) => check_assignment(script, assign)?,
                }
            }
            check_redirects(script, &simple.redirects)
        }
        Command::Compound(compound, redirects) => {
            check_compound(script, compound)?;
            check_redirects(script, redirects)
        }
        Command::Function(def) => check_command(script, &def.body),
    }
}

fn check_compound(script: &Script, compound: &CompoundCommand) -> Result<(), ParseError> {
    match compound {
        CompoundCommand::Brace(list) | CompoundCommand::Subshell(list) => check_list(script, list),
        CompoundCommand::If {
            branches,
            otherwise,
        } => {
            for (cond, body) in branches {
                check_list(script, cond)?;
                check_list(script, body)?;
            }
            if let Some(else_body) = otherwise {
                check_list(script, else_body)?;
            }
            Ok(())
        }
        CompoundCommand::While {
            condition, body, ..
        } => {
            check_list(script, condition)?;
            check_list(script, body)
        }
        CompoundCommand::For { words, body, .. } | CompoundCommand::Select { words, body, .. } => {
            if let Some(items) = words {
                for word in items {
                    check_word(script, word)?;
                }
            }
            check_list(script, body)
        }
        CompoundCommand::ArithFor {
            init,
            test,
            step,
            body,
            ..
        } => {
            for expr in [init, test, step].into_iter().flatten() {
                check_word(script, expr)?;
            }
            check_list(script, body)
        }
        CompoundCommand::Case { word, arms } => {
            check_word(script, word)?;
            for arm in arms {
                for pat in &arm.patterns {
                    check_word(script, pat)?;
                }
                check_list(script, &arm.body)?;
            }
            Ok(())
        }
        CompoundCommand::Arith(word, _) => check_word(script, word),
        CompoundCommand::Cond(expr, _) => check_cond(script, expr),
    }
}

fn check_cond(script: &Script, expr: &CondExpr) -> Result<(), ParseError> {
    match expr {
        CondExpr::Unary(_, word) | CondExpr::Word(word) => check_word(script, word),
        CondExpr::Binary(left, _, right) | CondExpr::Regex(left, right) => {
            check_word(script, left)?;
            check_word(script, right)
        }
        CondExpr::Not(inner) => check_cond(script, inner),
        CondExpr::And(left, right) | CondExpr::Or(left, right) => {
            check_cond(script, left)?;
            check_cond(script, right)
        }
    }
}

fn check_redirects(script: &Script, redirects: &[Redirect]) -> Result<(), ParseError> {
    for redir in redirects {
        if let RedirTarget::Word(word) = &redir.target {
            check_word(script, word)?;
        }
    }
    Ok(())
}

fn check_assignment(script: &Script, assign: &Assignment) -> Result<(), ParseError> {
    if let Some(index) = &assign.index {
        check_word(script, index)?;
    }
    match &assign.value {
        AssignValue::Scalar(word) => check_word(script, word),
        AssignValue::Array(elems) => {
            for elem in elems {
                if let Some(key) = &elem.key {
                    check_word(script, key)?;
                }
                check_word(script, &elem.value)?;
            }
            Ok(())
        }
    }
}

fn check_word(script: &Script, word: &Word) -> Result<(), ParseError> {
    for part in &word.parts {
        check_part(script, part)?;
    }
    Ok(())
}

fn check_part(script: &Script, part: &WordPart) -> Result<(), ParseError> {
    match part {
        WordPart::Literal(_) | WordPart::Escaped(_) | WordPart::Single(_) | WordPart::AnsiC(_) => {
            Ok(())
        }
        WordPart::Double(parts) => {
            for inner in parts {
                check_part(script, inner)?;
            }
            Ok(())
        }
        WordPart::CommandSub(list, _)
        | WordPart::ProcessSub(_, list, _)
        | WordPart::FunctionSub(_, list, _) => check_list(script, list),
        WordPart::Arith(word, _) => check_word(script, word),
        WordPart::Param(exp) => {
            if let Param::Element(_, index) = &exp.param {
                check_word(script, index)?;
            }
            match &exp.op {
                ParamOp::Plain
                | ParamOp::Length
                | ParamOp::Transform(_)
                | ParamOp::PrefixNames(_)
                | ParamOp::Keys(_)
                | ParamOp::Invalid(_) => Ok(()),
                ParamOp::Default { word, .. } => check_word(script, word),
                ParamOp::RemovePrefix { pattern, .. } | ParamOp::RemoveSuffix { pattern, .. } => {
                    check_word(script, pattern)
                }
                ParamOp::Substring { offset, length } => {
                    check_word(script, offset)?;
                    if let Some(len) = length {
                        check_word(script, len)?;
                    }
                    Ok(())
                }
                ParamOp::Replace {
                    pattern,
                    replacement,
                    ..
                } => {
                    check_word(script, pattern)?;
                    if let Some(rep) = replacement {
                        check_word(script, rep)?;
                    }
                    Ok(())
                }
                ParamOp::Case { pattern, .. } => {
                    if let Some(pat) = pattern {
                        check_word(script, pat)?;
                    }
                    Ok(())
                }
            }
        }
    }
}
