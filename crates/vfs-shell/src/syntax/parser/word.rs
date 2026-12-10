//! Word, quote, arithmetic, command substitution, and process substitution parser.

use super::helpers::*;
use super::*;

impl<'a> Parser<'a> {
    // -- words ---------------------------------------------------------------

    pub(super) fn read_word(&mut self, mode: WordMode) -> Parsed<Option<Word>> {
        self.enter()?;
        let start = self.offset();
        let start_pos = self.pos;
        let mut parts = Vec::new();
        let mut literal: Vec<u8> = Vec::new();
        let mut regex_depth = 0u32;
        while let Some(byte) = self.peek() {
            match byte {
                // Inside a group of a regular expression, bash keeps a blank as part of the word.
                b' ' | b'\t' if mode == WordMode::Regex && regex_depth > 0 => {
                    literal.push(byte);
                    self.bump(1);
                }
                b' ' | b'\t' | b'\n' => break,
                b';' | b'&' | b'|' | b'<' | b'>' | b'(' | b')' => {
                    if matches!(byte, b'<' | b'>') && self.peek_at(1) == Some(b'(') {
                        flush(&mut literal, &mut parts);
                        parts.push(self.read_process_sub()?);
                        continue;
                    }
                    if byte == b'(' && literal.last().is_some_and(|last| b"?*+@!".contains(last)) {
                        self.read_extglob_group(&mut literal)?;
                        continue;
                    }
                    if mode == WordMode::Regex && matches!(byte, b'(' | b')' | b'|') {
                        if byte == b'(' {
                            regex_depth = regex_depth.saturating_add(1);
                        } else if byte == b')' {
                            if regex_depth == 0 {
                                break;
                            }
                            regex_depth = regex_depth.saturating_sub(1);
                        }
                        literal.push(byte);
                        self.bump(1);
                        continue;
                    }
                    if mode == WordMode::Regex
                        && regex_depth > 0
                        && matches!(byte, b'<' | b'>' | b'&' | b';')
                    {
                        literal.push(byte);
                        self.bump(1);
                        continue;
                    }
                    break;
                }
                b'\\' => match self.peek_at(1) {
                    Some(b'\n') => self.bump(2),
                    None => {
                        literal.push(b'\\');
                        self.bump(1);
                    }
                    Some(_) => {
                        flush(&mut literal, &mut parts);
                        self.bump(1);
                        let ch = self.peek_char().unwrap_or('\\');
                        self.bump(ch.len_utf8());
                        parts.push(WordPart::Escaped(ch));
                    }
                },
                b'\'' => {
                    flush(&mut literal, &mut parts);
                    parts.push(self.read_single()?);
                }
                b'"' => {
                    flush(&mut literal, &mut parts);
                    parts.push(self.read_double()?);
                }
                b'`' => {
                    flush(&mut literal, &mut parts);
                    parts.push(self.read_backquote(false)?);
                }
                b'$' => match self.read_dollar(false)? {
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
                    literal.push(byte);
                    self.bump(1);
                }
            }
        }
        flush(&mut literal, &mut parts);
        self.leave();
        if self.pos == start_pos {
            return Ok(None);
        }
        self.token(self.pos.saturating_sub(start_pos))?;
        Ok(Some(Word {
            parts,
            span: self.span_from(start),
        }))
    }

    pub(super) fn read_extglob_group(&mut self, literal: &mut Vec<u8>) -> Parsed<()> {
        let mut depth = 0u32;
        while let Some(byte) = self.peek() {
            match byte {
                b'(' => depth = depth.saturating_add(1),
                b')' => {
                    depth = depth.saturating_sub(1);
                    if depth == 0 {
                        literal.push(byte);
                        self.bump(1);
                        return Ok(());
                    }
                }
                b'\\' => {
                    literal.push(byte);
                    self.bump(1);
                    if let Some(next) = self.peek() {
                        literal.push(next);
                        self.bump(1);
                    }
                    continue;
                }
                b'\n' => break,
                _ => {}
            }
            literal.push(byte);
            self.bump(1);
        }
        Err(self.eof_looking_for(')'))
    }

    pub(super) fn read_single(&mut self) -> Parsed<WordPart> {
        self.bump(1);
        let start = self.pos;
        while let Some(byte) = self.peek() {
            if byte == b'\'' {
                let text = self.text(start, self.pos);
                self.bump(1);
                return Ok(WordPart::Single(text));
            }
            self.bump(1);
        }
        Err(self.eof_looking_for('\''))
    }

    pub(super) fn read_double(&mut self) -> Parsed<WordPart> {
        self.enter()?;
        self.bump(1);
        let mut parts = Vec::new();
        let mut literal: Vec<u8> = Vec::new();
        loop {
            let Some(byte) = self.peek() else {
                return Err(self.eof_looking_for('"'));
            };
            match byte {
                b'"' => {
                    self.bump(1);
                    break;
                }
                b'\\' => match self.peek_at(1) {
                    Some(b'\n') => self.bump(2),
                    Some(next @ (b'$' | b'`' | b'"' | b'\\')) => {
                        literal.push(next);
                        self.bump(2);
                    }
                    _ => {
                        literal.push(b'\\');
                        self.bump(1);
                    }
                },
                b'`' => {
                    flush(&mut literal, &mut parts);
                    parts.push(self.read_backquote(true)?);
                }
                b'$' => match self.read_dollar(true)? {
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
                    literal.push(byte);
                    self.bump(1);
                }
            }
        }
        flush(&mut literal, &mut parts);
        self.leave();
        Ok(WordPart::Double(parts))
    }

    pub(super) fn read_backquote(&mut self, in_double: bool) -> Parsed<WordPart> {
        let start = self.offset();
        self.bump(1);
        let mut text = String::new();
        loop {
            let Some(ch) = self.peek_char() else {
                return Err(self.eof_looking_for('`'));
            };
            self.bump(ch.len_utf8());
            match ch {
                '`' => break,
                '\\' => match self.peek_char() {
                    Some(next @ ('$' | '`' | '\\')) => {
                        text.push(next);
                        self.bump(1);
                    }
                    Some('"') if in_double => {
                        text.push('"');
                        self.bump(1);
                    }
                    _ => text.push('\\'),
                },
                _ => text.push(ch),
            }
        }
        let list = self.sub_list(&text, start)?;
        Ok(WordPart::CommandSub(Box::new(list), self.span_from(start)))
    }

    pub(super) fn sub_list(&mut self, text: &str, base: u32) -> Parsed<List> {
        let mut sub = Parser::new(text, base, self.limits, self.depth);
        let list = sub.parse_list()?;
        sub.skip_blanks_and_newlines()?;
        if !sub.at_end() {
            return Err(sub.unexpected(&["<end of command>"]));
        }
        sub.finish_heredocs()?;
        self.absorb(&sub);
        if !sub.heredocs.is_empty() {
            return Err(ParseError::Refused(
                self.position(),
                "a here-document inside backquotes",
                "a backquote's body cannot hold a here-document; write it as $( ... )",
            ));
        }
        Ok(list)
    }

    pub(super) fn read_process_sub(&mut self) -> Parsed<WordPart> {
        let start = self.offset();
        let input = self.peek() == Some(b'<');
        self.bump(2);
        let list = self.parse_list()?;
        self.skip_blanks_and_newlines()?;
        if !self.eat(")") {
            return Err(self.eof_looking_for(')'));
        }
        Ok(WordPart::ProcessSub(
            input,
            Box::new(list),
            self.span_from(start),
        ))
    }

    /// The expansion a `$` starts, or `None` when the `$` is literal.
    pub(super) fn read_dollar(&mut self, in_double: bool) -> Parsed<Option<WordPart>> {
        let start = self.offset();
        match self.peek_at(1) {
            Some(b'\'') if !in_double => {
                self.bump(2);
                Ok(Some(WordPart::AnsiC(self.read_ansi_c()?)))
            }
            Some(b'"') if !in_double => {
                self.bump(1);
                self.read_double().map(Some)
            }
            Some(b'(') if self.peek_at(2) == Some(b'(') => {
                let saved = self.save();
                self.bump(3);
                match self.read_inner(Inner::Arith, b"", false) {
                    Ok(parts) if self.starts_with("))") => {
                        self.bump(2);
                        self.token(4)?;
                        let span = self.span_from(start);
                        return Ok(Some(WordPart::Arith(Box::new(Word { parts, span }), span)));
                    }
                    Err(ParseError::Budget(which, limit)) => {
                        return Err(ParseError::Budget(which, limit));
                    }
                    _ => {}
                }
                self.rewind(saved);
                self.read_command_sub(start).map(Some)
            }
            Some(b'(') => self.read_command_sub(start).map(Some),
            Some(b'{') if matches!(self.peek_at(2), Some(b' ' | b'\t' | b'\n' | b'|')) => {
                self.read_function_sub(start).map(Some)
            }
            Some(b'{') => {
                self.bump(2);
                self.read_braced_param(start, in_double).map(Some)
            }
            Some(byte) if byte.is_ascii_alphabetic() || byte == b'_' => {
                self.bump(1);
                let name_start = self.pos;
                while matches!(self.peek(), Some(b) if b.is_ascii_alphanumeric() || b == b'_') {
                    self.bump(1);
                }
                let name = self.text(name_start, self.pos);
                self.token(name.len())?;
                Ok(Some(param_part(Param::Named(name), self.span_from(start))))
            }
            Some(byte @ b'0'..=b'9') => {
                self.bump(2);
                let param = if byte == b'0' {
                    Param::Special('0')
                } else {
                    Param::Positional(u32::from(byte.saturating_sub(b'0')))
                };
                Ok(Some(param_part(param, self.span_from(start))))
            }
            Some(byte @ (b'@' | b'*' | b'#' | b'?' | b'-' | b'$' | b'!')) => {
                self.bump(2);
                Ok(Some(param_part(
                    Param::Special(char::from(byte)),
                    self.span_from(start),
                )))
            }
            _ => Ok(None),
        }
    }

    pub(super) fn read_command_sub(&mut self, start: u32) -> Parsed<WordPart> {
        self.bump(2);
        self.enter()?;
        let list = self.parse_list()?;
        self.skip_blanks_and_newlines()?;
        if !self.eat(")") {
            if self.at_end() {
                return Err(self.eof_looking_for(')'));
            }
            return Err(self.unexpected(&[")"]));
        }
        self.leave();
        Ok(WordPart::CommandSub(Box::new(list), self.span_from(start)))
    }

    /// `${ list; }` or `${| list; }`: a list that ends at a reserved `}`.
    pub(super) fn read_function_sub(&mut self, start: u32) -> Parsed<WordPart> {
        let value = self.peek_at(2) == Some(b'|');
        self.bump(if value { 3 } else { 2 });
        self.enter()?;
        self.function_subs = self.function_subs.saturating_add(1);
        let list = self.parse_compound_list();
        self.function_subs = self.function_subs.saturating_sub(1);
        let list = list?;
        self.skip_blanks_and_newlines()?;
        if !self.eat("}") {
            return Err(if self.at_end() {
                self.eof_looking_for('}')
            } else {
                self.unexpected(&["}"])
            });
        }
        self.token(1)?;
        self.leave();
        Ok(WordPart::FunctionSub(
            value,
            Box::new(list),
            self.span_from(start),
        ))
    }

    pub(super) fn read_ansi_c(&mut self) -> Parsed<String> {
        let mut out = String::new();
        let mut bytes_out: Vec<u8> = Vec::new();
        loop {
            let Some(byte) = self.peek() else {
                return Err(self.eof_looking_for('\''));
            };
            self.bump(1);
            match byte {
                b'\'' => break,
                b'\\' => {
                    let Some(next) = self.peek() else {
                        return Err(self.eof_looking_for('\''));
                    };
                    self.bump(1);
                    match next {
                        b'n' => bytes_out.push(b'\n'),
                        b't' => bytes_out.push(b'\t'),
                        b'r' => bytes_out.push(b'\r'),
                        b'a' => bytes_out.push(7),
                        b'b' => bytes_out.push(8),
                        b'e' | b'E' => bytes_out.push(27),
                        b'f' => bytes_out.push(12),
                        b'v' => bytes_out.push(11),
                        b'\\' => bytes_out.push(b'\\'),
                        b'\'' => bytes_out.push(b'\''),
                        b'"' => bytes_out.push(b'"'),
                        b'?' => bytes_out.push(b'?'),
                        b'0'..=b'7' => {
                            let mut value = u32::from(next.saturating_sub(b'0'));
                            for _ in 0..2 {
                                match self.peek() {
                                    Some(digit @ b'0'..=b'7') => {
                                        value = value
                                            .saturating_mul(8)
                                            .saturating_add(u32::from(digit.saturating_sub(b'0')));
                                        self.bump(1);
                                    }
                                    _ => break,
                                }
                            }
                            bytes_out.push(u8::try_from(value & 0xff).unwrap_or(0));
                        }
                        b'x' => {
                            let value = self.read_hex(2);
                            match value {
                                Some(value) => {
                                    bytes_out.push(u8::try_from(value & 0xff).unwrap_or(0))
                                }
                                None => bytes_out.extend_from_slice(b"\\x"),
                            }
                        }
                        b'u' | b'U' => {
                            let width = if next == b'u' { 4 } else { 8 };
                            match self.read_hex(width).and_then(char::from_u32) {
                                Some(ch) => {
                                    let mut buffer = [0u8; 4];
                                    bytes_out
                                        .extend_from_slice(ch.encode_utf8(&mut buffer).as_bytes());
                                }
                                None => {
                                    bytes_out.push(b'\\');
                                    bytes_out.push(next);
                                }
                            }
                        }
                        b'c' => {
                            if let Some(control) = self.peek() {
                                self.bump(1);
                                bytes_out.push(control & 0x1f);
                            }
                        }
                        other => {
                            bytes_out.push(b'\\');
                            bytes_out.push(other);
                        }
                    }
                }
                other => bytes_out.push(other),
            }
        }
        out.push_str(&String::from_utf8_lossy(&bytes_out));
        // The value is a C string in bash, so a NUL ends it.
        if let Some(at) = out.find('\0') {
            out.truncate(at);
        }
        self.token(out.len())?;
        Ok(out)
    }

    pub(super) fn read_hex(&mut self, width: usize) -> Option<u32> {
        let mut value: u32 = 0;
        let mut count = 0usize;
        while count < width {
            let Some(digit) = self.peek().and_then(|byte| char::from(byte).to_digit(16)) else {
                break;
            };
            value = value.saturating_mul(16).saturating_add(digit);
            self.bump(1);
            count = count.saturating_add(1);
        }
        if count == 0 { None } else { Some(value) }
    }
}
