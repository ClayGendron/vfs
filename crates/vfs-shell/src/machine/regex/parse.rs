//! Extended regular expression parser and POSIX character class compiler.

use super::vm::{Test, class, holds, same};
use super::*;

pub(super) struct Parser<'a> {
    pub(super) chars: &'a [char],
    pub(super) pos: usize,
    pub(super) groups: usize,
    pub(super) depth: u32,
}

impl Parser<'_> {
    fn peek(&self) -> Option<char> {
        self.chars.get(self.pos).copied()
    }

    fn bump(&mut self) {
        self.pos = self.pos.saturating_add(1);
    }

    pub(super) fn alternation(&mut self) -> Result<Re, String> {
        self.depth = self.depth.saturating_add(1);
        if self.depth > DEPTH {
            return Err("regular expression too big".to_owned());
        }
        let mut alternatives = vec![self.concat()?];
        while self.peek() == Some('|') {
            self.bump();
            alternatives.push(self.concat()?);
        }
        self.depth = self.depth.saturating_sub(1);
        Ok(if alternatives.len() == 1 {
            alternatives.pop().unwrap_or(Re::Empty)
        } else {
            Re::Alt(alternatives)
        })
    }

    fn concat(&mut self) -> Result<Re, String> {
        let mut items = Vec::new();
        while let Some(ch) = self.peek() {
            if ch == '|' || ch == ')' {
                break;
            }
            let atom = self.atom()?;
            let atom = self.quantified(atom)?;
            items.push(atom);
        }
        Ok(Re::Concat(items))
    }

    fn quantified(&mut self, mut atom: Re) -> Result<Re, String> {
        loop {
            match self.peek() {
                Some('*') => {
                    self.bump();
                    atom = Re::Repeat(Box::new(atom), 0, None);
                }
                Some('+') => {
                    self.bump();
                    atom = Re::Repeat(Box::new(atom), 1, None);
                }
                Some('?') => {
                    self.bump();
                    atom = Re::Repeat(Box::new(atom), 0, Some(1));
                }
                Some('{') => {
                    let save = self.pos;
                    self.bump();
                    let min = self.number();
                    let max = if self.peek() == Some(',') {
                        self.bump();
                        if self.peek() == Some('}') {
                            None
                        } else {
                            Some(self.number().unwrap_or(0))
                        }
                    } else {
                        min
                    };
                    if self.peek() != Some('}') || min.is_none() {
                        self.pos = save;
                        return Err("invalid preceding regular expression".to_owned());
                    }
                    self.bump();
                    let min = min.unwrap_or(0);
                    if max.is_some_and(|max| max < min) || min > 255 {
                        return Err("invalid content of \\{\\}".to_owned());
                    }
                    atom = Re::Repeat(Box::new(atom), min, max);
                }
                _ => return Ok(atom),
            }
        }
    }

    fn number(&mut self) -> Option<u32> {
        let mut value: Option<u32> = None;
        while let Some(digit) = self.peek().and_then(|c| c.to_digit(10)) {
            value = Some(value.unwrap_or(0).saturating_mul(10).saturating_add(digit));
            self.bump();
        }
        value
    }

    fn atom(&mut self) -> Result<Re, String> {
        let Some(ch) = self.peek() else {
            return Ok(Re::Empty);
        };
        self.bump();
        Ok(match ch {
            '.' => Re::Any,
            '^' => Re::Start,
            '$' => Re::End,
            '(' => {
                self.groups = self.groups.saturating_add(1);
                let index = self.groups;
                let inner = self.alternation()?;
                if self.peek() != Some(')') {
                    return Err("unmatched ( or \\(".to_owned());
                }
                self.bump();
                Re::Group(Box::new(inner), index)
            }
            '[' => self.bracket()?,
            '*' | '+' | '?' if self.pos == 1 => Re::Char(ch),
            '*' | '+' | '?' | '{' => return Err("invalid preceding regular expression".to_owned()),
            '\\' => {
                let Some(next) = self.peek() else {
                    return Err("trailing backslash (\\)".to_owned());
                };
                self.bump();
                match next {
                    'w' => Re::Class(false, vec![Item::Named("word".to_owned())]),
                    'W' => Re::Class(true, vec![Item::Named("word".to_owned())]),
                    's' => Re::Class(false, vec![Item::Named("space".to_owned())]),
                    'S' => Re::Class(true, vec![Item::Named("space".to_owned())]),
                    'b' => Re::WordBoundary(true),
                    'B' => Re::WordBoundary(false),
                    '<' => Re::WordEdge(true),
                    '>' => Re::WordEdge(false),
                    other => Re::Char(other),
                }
            }
            other => Re::Char(other),
        })
    }

    fn bracket(&mut self) -> Result<Re, String> {
        let mut negated = false;
        if self.peek() == Some('^') {
            negated = true;
            self.bump();
        }
        let mut items = Vec::new();
        let mut first = true;
        loop {
            let Some(ch) = self.peek() else {
                return Err("unmatched [, [^, [:, [., or [=".to_owned());
            };
            if ch == ']' && !first {
                self.bump();
                break;
            }
            first = false;
            self.bump();
            if ch == '[' && matches!(self.peek(), Some(':' | '=' | '.')) {
                let delim = self.peek().unwrap_or(':');
                self.bump();
                let start = self.pos;
                while self.peek().is_some()
                    && !(self.peek() == Some(delim)
                        && self.chars.get(self.pos.saturating_add(1)) == Some(&']'))
                {
                    self.bump();
                }
                let name: String = self
                    .chars
                    .get(start..self.pos)
                    .unwrap_or_default()
                    .iter()
                    .collect();
                self.bump();
                self.bump();
                if delim == ':' {
                    if ![
                        "alpha", "digit", "alnum", "upper", "lower", "space", "blank", "punct",
                        "print", "graph", "cntrl", "xdigit",
                    ]
                    .contains(&name.as_str())
                    {
                        return Err("invalid character class".to_owned());
                    }
                    items.push(Item::Named(name));
                } else {
                    items.extend(name.chars().map(Item::Char));
                }
                continue;
            }
            if self.peek() == Some('-')
                && self
                    .chars
                    .get(self.pos.saturating_add(1))
                    .is_some_and(|c| *c != ']')
            {
                self.bump();
                let end = self.peek().unwrap_or(ch);
                self.bump();
                if end < ch {
                    return Err("invalid range end".to_owned());
                }
                items.push(Item::Range(ch, end));
                continue;
            }
            items.push(Item::Char(ch));
        }
        Ok(Re::Class(negated, items))
    }
}

/// What remains to match after the current node.
pub(super) enum Cont<'a> {
    Done,
    Seq(&'a [Re], &'a Cont<'a>),
    GroupEnd(usize, usize, &'a Cont<'a>),
    Repeat(&'a Re, u32, Option<u32>, u32, usize, &'a Cont<'a>),
}

pub(super) struct Search<'a> {
    pub(super) text: &'a [char],
    pub(super) nocase: bool,
    pub(super) steps: u64,
    pub(super) depth: u32,
    pub(super) best: Option<(usize, Captures)>,
}

impl Search<'_> {
    /// Match `re` at `pos`, then what `cont` holds. True means the budget is spent.
    pub(super) fn walk(
        &mut self,
        re: &Re,
        pos: usize,
        cont: &Cont<'_>,
        caps: &mut Captures,
    ) -> bool {
        self.steps = self.steps.saturating_add(1);
        if self.steps > STEP_BUDGET || self.depth > SEARCH_DEPTH {
            self.steps = self.steps.max(STEP_BUDGET.saturating_add(1));
            return true;
        }
        self.depth = self.depth.saturating_add(1);
        let stop = self.walk_inner(re, pos, cont, caps);
        self.depth = self.depth.saturating_sub(1);
        stop
    }

    pub(super) fn walk_inner(
        &mut self,
        re: &Re,
        pos: usize,
        cont: &Cont<'_>,
        caps: &mut Captures,
    ) -> bool {
        match re {
            Re::Empty => self.resume(cont, pos, caps),
            Re::Char(ch) => match self.text.get(pos) {
                Some(c) if self.same(*c, *ch) => self.resume(cont, pos.saturating_add(1), caps),
                _ => false,
            },
            Re::Any => match self.text.get(pos) {
                Some(_) => self.resume(cont, pos.saturating_add(1), caps),
                None => false,
            },
            Re::Class(negated, items) => match self.text.get(pos) {
                Some(c) if self.class(items, *c) != *negated => {
                    self.resume(cont, pos.saturating_add(1), caps)
                }
                _ => false,
            },
            Re::Start => pos == 0 && self.resume(cont, pos, caps),
            Re::End => pos == self.text.len() && self.resume(cont, pos, caps),
            Re::WordBoundary(want) => {
                holds(Test::Boundary(*want), self.text, pos) && self.resume(cont, pos, caps)
            }
            Re::WordEdge(start) => {
                holds(Test::Edge(*start), self.text, pos) && self.resume(cont, pos, caps)
            }
            Re::Group(inner, index) => {
                self.walk(inner, pos, &Cont::GroupEnd(*index, pos, cont), caps)
            }
            Re::Concat(items) => self.resume(&Cont::Seq(items, cont), pos, caps),
            Re::Alt(alternatives) => alternatives
                .iter()
                .any(|alternative| self.walk(alternative, pos, cont, caps)),
            Re::Repeat(inner, min, max) => self.resume(
                &Cont::Repeat(inner, *min, *max, 0, usize::MAX, cont),
                pos,
                caps,
            ),
        }
    }

    fn resume(&mut self, cont: &Cont<'_>, pos: usize, caps: &mut Captures) -> bool {
        match cont {
            Cont::Done => {
                if self.best.as_ref().is_none_or(|(end, _)| pos > *end) {
                    self.best = Some((pos, caps.clone()));
                }
                false
            }
            Cont::Seq(items, next) => match items.split_first() {
                None => self.resume(next, pos, caps),
                Some((first, rest)) => self.walk(first, pos, &Cont::Seq(rest, next), caps),
            },
            Cont::GroupEnd(index, start, next) => {
                let saved = caps.get(*index).copied().flatten();
                if let Some(slot) = caps.get_mut(*index) {
                    *slot = Some((*start, pos));
                }
                let stop = self.resume(next, pos, caps);
                if let Some(slot) = caps.get_mut(*index) {
                    *slot = saved;
                }
                stop
            }
            Cont::Repeat(inner, min, max, count, last, next) => {
                // An iteration that matched nothing ends the repetition.
                if *last == pos && count >= min {
                    return false;
                }
                if max.is_none_or(|max| *count < max) {
                    let more = Cont::Repeat(inner, *min, *max, count.saturating_add(1), pos, next);
                    if self.walk(inner, pos, &more, caps) {
                        return true;
                    }
                }
                *count >= *min && self.resume(next, pos, caps)
            }
        }
    }

    fn same(&self, a: char, b: char) -> bool {
        same(self.nocase, a, b)
    }

    fn class(&self, items: &[Item], ch: char) -> bool {
        class(self.nocase, items, ch)
    }
}
