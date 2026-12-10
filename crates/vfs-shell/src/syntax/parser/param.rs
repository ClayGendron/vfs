//! Parser for `${...}` parameter expansion forms and nested expressions.

use super::helpers::*;
use super::*;

impl<'a> Parser<'a> {
    // -- parameter expansion -------------------------------------------------

    pub(super) fn read_braced_param(&mut self, start: u32, in_double: bool) -> Parsed<WordPart> {
        self.enter()?;
        let expansion = self.read_braced_param_inner(start, in_double)?;
        self.leave();
        self.token(4)?;
        Ok(WordPart::Param(Box::new(expansion)))
    }

    pub(super) fn read_braced_param_inner(
        &mut self,
        start: u32,
        in_double: bool,
    ) -> Parsed<ParamExp> {
        // `${#}` and `${#name}`.
        if self.peek() == Some(b'#') {
            match self.peek_at(1) {
                Some(b'}') => {
                    self.bump(2);
                    return Ok(plain(Param::Special('#'), start, self.span_from(start)));
                }
                Some(b) if b.is_ascii_alphanumeric() || b"_@*#?-$!".contains(&b) => {
                    let after_hash = self.peek_at(2);
                    let is_length = !(matches!(b, b'-' | b'?' | b'#') && after_hash != Some(b'}'));
                    if is_length {
                        self.bump(1);
                        let param = self.read_param_name()?;
                        if !self.eat("}") {
                            let op = self.invalid_param(start)?;
                            return Ok(ParamExp {
                                param,
                                indirect: false,
                                op,
                                span: self.span_from(start),
                            });
                        }
                        return Ok(ParamExp {
                            param,
                            indirect: false,
                            op: ParamOp::Length,
                            span: self.span_from(start),
                        });
                    }
                }
                _ => {}
            }
        }
        let mut indirect = false;
        if self.peek() == Some(b'!') && !matches!(self.peek_at(1), Some(b'}')) {
            indirect = true;
            self.bump(1);
        }
        let param = self.read_param_name()?;
        if indirect {
            if let Param::Named(name) = &param
                && matches!(self.peek(), Some(b'*' | b'@'))
                && self.peek_at(1) == Some(b'}')
            {
                let at = self.peek() == Some(b'@');
                self.bump(2);
                return Ok(ParamExp {
                    param: Param::Named(name.clone()),
                    indirect: false,
                    op: ParamOp::PrefixNames(at),
                    span: self.span_from(start),
                });
            }
            if let Param::Element(name, subscript) = &param
                && self.peek() == Some(b'}')
                && let Some(text) = subscript
                    .as_literal()
                    .filter(|text| *text == "@" || *text == "*")
            {
                let at = text == "@";
                self.bump(1);
                return Ok(ParamExp {
                    param: Param::Named(name.clone()),
                    indirect: false,
                    op: ParamOp::Keys(at),
                    span: self.span_from(start),
                });
            }
        }
        let op = self.read_param_op(start, in_double)?;
        Ok(ParamExp {
            param,
            indirect,
            op,
            span: self.span_from(start),
        })
    }

    pub(super) fn read_param_name(&mut self) -> Parsed<Param> {
        match self.peek() {
            Some(b) if b.is_ascii_alphabetic() || b == b'_' => {
                let name_start = self.pos;
                while matches!(self.peek(), Some(b) if b.is_ascii_alphanumeric() || b == b'_') {
                    self.bump(1);
                }
                let name = self.text(name_start, self.pos);
                if self.peek() == Some(b'[') {
                    self.bump(1);
                    let sub_start = self.offset();
                    let parts = self.read_inner(Inner::Subscript, b"", false)?;
                    let subscript = Word {
                        parts,
                        span: self.span_from(sub_start),
                    };
                    if !self.eat("]") {
                        return Err(self.eof_looking_for(']'));
                    }
                    return Ok(Param::Element(name, Box::new(subscript)));
                }
                Ok(Param::Named(name))
            }
            Some(b'0') => {
                self.bump(1);
                Ok(Param::Special('0'))
            }
            Some(b'1'..=b'9') => {
                let digits_start = self.pos;
                while matches!(self.peek(), Some(b'0'..=b'9')) {
                    self.bump(1);
                }
                let number = self
                    .text(digits_start, self.pos)
                    .parse::<u32>()
                    .unwrap_or(u32::MAX);
                Ok(Param::Positional(number))
            }
            Some(b @ (b'@' | b'*' | b'#' | b'?' | b'-' | b'$' | b'!')) => {
                self.bump(1);
                Ok(Param::Special(char::from(b)))
            }
            _ => Ok(Param::Named(String::new())),
        }
    }

    pub(super) fn read_param_op(&mut self, start: u32, in_double: bool) -> Parsed<ParamOp> {
        let Some(byte) = self.peek() else {
            return Err(self.eof_looking_for('}'));
        };
        let op = match byte {
            b'}' => {
                self.bump(1);
                return Ok(ParamOp::Plain);
            }
            b':' => match self.peek_at(1) {
                Some(kind @ (b'-' | b'=' | b'?' | b'+')) => {
                    self.bump(2);
                    let word = self.read_param_word(b"}", in_double, true)?;
                    ParamOp::Default {
                        colon: true,
                        kind: default_kind(kind),
                        word,
                    }
                }
                _ => {
                    self.bump(1);
                    let offset = self.read_param_word(b":}", in_double, false)?;
                    let length = if self.peek() == Some(b':') {
                        self.bump(1);
                        Some(self.read_param_word(b"}", in_double, false)?)
                    } else {
                        None
                    };
                    ParamOp::Substring { offset, length }
                }
            },
            b'-' | b'=' | b'?' | b'+' => {
                self.bump(1);
                let word = self.read_param_word(b"}", in_double, true)?;
                ParamOp::Default {
                    colon: false,
                    kind: default_kind(byte),
                    word,
                }
            }
            b'#' | b'%' => {
                self.bump(1);
                let longest = self.peek() == Some(byte);
                if longest {
                    self.bump(1);
                }
                let pattern = self.read_param_word(b"}", in_double, false)?;
                if byte == b'#' {
                    ParamOp::RemovePrefix { longest, pattern }
                } else {
                    ParamOp::RemoveSuffix { longest, pattern }
                }
            }
            b'/' => {
                self.bump(1);
                let kind = match self.peek() {
                    Some(b'/') => {
                        self.bump(1);
                        ReplaceKind::All
                    }
                    Some(b'#') => {
                        self.bump(1);
                        ReplaceKind::Prefix
                    }
                    Some(b'%') => {
                        self.bump(1);
                        ReplaceKind::Suffix
                    }
                    _ => ReplaceKind::First,
                };
                let pattern = self.read_param_word(b"/}", in_double, false)?;
                let replacement = if self.peek() == Some(b'/') {
                    self.bump(1);
                    Some(self.read_param_word(b"}", in_double, false)?)
                } else {
                    None
                };
                ParamOp::Replace {
                    kind,
                    pattern,
                    replacement,
                }
            }
            b'^' | b',' | b'~' => {
                self.bump(1);
                let all = self.peek() == Some(byte);
                if all {
                    self.bump(1);
                }
                let pattern = self.read_param_word(b"}", in_double, false)?;
                let pattern = if pattern.parts.is_empty() {
                    None
                } else {
                    Some(pattern)
                };
                ParamOp::Case {
                    upper: byte == b'^',
                    all,
                    toggle: byte == b'~',
                    pattern,
                }
            }
            b'@' => {
                self.bump(1);
                let Some(ch) = self.peek_char() else {
                    return Err(self.eof_looking_for('}'));
                };
                self.bump(ch.len_utf8());
                if self.peek() != Some(b'}') {
                    return self.invalid_param(start);
                }
                ParamOp::Transform(ch)
            }
            _ => return self.invalid_param(start),
        };
        if !self.eat("}") {
            return Err(self.eof_looking_for('}'));
        }
        Ok(op)
    }

    /// Skip to the closing brace of a substitution bash cannot expand.
    pub(super) fn invalid_param(&mut self, start: u32) -> Parsed<ParamOp> {
        let begin = usize::try_from(start.saturating_sub(self.base)).unwrap_or(0);
        while let Some(byte) = self.peek() {
            self.bump(1);
            if byte == b'}' {
                return Ok(ParamOp::Invalid(self.text(begin, self.pos)));
            }
        }
        Err(self.eof_looking_for('}'))
    }

    pub(super) fn read_param_word(
        &mut self,
        stops: &[u8],
        in_double: bool,
        default_word: bool,
    ) -> Parsed<Word> {
        let start = self.offset();
        let parts = self.read_inner(Inner::Param, stops, in_double && default_word)?;
        Ok(Word {
            parts,
            span: self.span_from(start),
        })
    }

    /// Text inside `${...}`, `$((...))`, a subscript or a here-document body.
    pub(super) fn read_inner(
        &mut self,
        inner: Inner,
        stops: &[u8],
        literal_single: bool,
    ) -> Parsed<Vec<WordPart>> {
        self.enter()?;
        let mut parts = Vec::new();
        let mut literal: Vec<u8> = Vec::new();
        let mut depth = 0u32;
        loop {
            let Some(byte) = self.peek() else {
                if inner == Inner::HereDoc {
                    break;
                }
                let close = match inner {
                    Inner::Arith => ')',
                    Inner::Subscript => ']',
                    _ => '}',
                };
                return Err(self.eof_looking_for(close));
            };
            if depth == 0 {
                let stop = match inner {
                    Inner::Param => stops.contains(&byte),
                    Inner::Arith => {
                        (byte == b')' && self.peek_at(1) == Some(b')'))
                            || (byte != b')' && stops.contains(&byte))
                            || (byte == b')' && stops.contains(&byte))
                    }
                    Inner::Subscript => byte == b']',
                    Inner::HereDoc => false,
                };
                if stop {
                    break;
                }
            }
            match byte {
                b'\\' => {
                    let next = self.peek_at(1);
                    if next == Some(b'\n') {
                        self.bump(2);
                        continue;
                    }
                    let escapable = match inner {
                        Inner::HereDoc | Inner::Arith => matches!(next, Some(b'$' | b'`' | b'\\')),
                        _ => next.is_some(),
                    };
                    if escapable {
                        flush(&mut literal, &mut parts);
                        self.bump(1);
                        let ch = self.peek_char().unwrap_or('\\');
                        self.bump(ch.len_utf8());
                        parts.push(WordPart::Escaped(ch));
                    } else {
                        literal.push(b'\\');
                        self.bump(1);
                    }
                }
                b'\'' if matches!(inner, Inner::Param | Inner::Subscript) && !literal_single => {
                    flush(&mut literal, &mut parts);
                    parts.push(self.read_single()?);
                }
                b'"' if inner != Inner::HereDoc => {
                    flush(&mut literal, &mut parts);
                    parts.push(self.read_double()?);
                }
                b'`' => {
                    flush(&mut literal, &mut parts);
                    parts.push(self.read_backquote(false)?);
                }
                b'$' => match self.read_dollar(inner == Inner::HereDoc)? {
                    Some(part) => {
                        flush(&mut literal, &mut parts);
                        parts.push(part);
                    }
                    None => {
                        literal.push(b'$');
                        self.bump(1);
                    }
                },
                _ => {
                    // A bare `{` does not nest in `${...}`: its first `}` closes it, as bash's does.
                    match (inner, byte) {
                        (Inner::Arith, b'(') | (Inner::Subscript, b'[') => {
                            depth = depth.saturating_add(1);
                        }
                        (Inner::Arith, b')') | (Inner::Subscript, b']') => {
                            depth = depth.saturating_sub(1);
                        }
                        _ => {}
                    }
                    literal.push(byte);
                    self.bump(1);
                }
            }
        }
        flush(&mut literal, &mut parts);
        self.leave();
        Ok(parts)
    }
}
