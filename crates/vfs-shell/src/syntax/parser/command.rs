//! Shell grammar parser for lists, pipelines, commands, compound forms, and redirections.

use super::helpers::*;
use super::*;

impl<'a> Parser<'a> {
    // -- commands ------------------------------------------------------------

    pub(super) fn parse_command(&mut self) -> Parsed<Option<Command>> {
        self.enter()?;
        let command = self.parse_command_inner()?;
        self.leave();
        Ok(command)
    }

    pub(super) fn parse_command_inner(&mut self) -> Parsed<Option<Command>> {
        self.skip_blanks();
        let start = self.offset();
        let start_pos = self.pos;
        let compound = if self.eat_reserved("if")? {
            Some(self.parse_if()?)
        } else if self.eat_reserved("while")? {
            Some(self.parse_while(false)?)
        } else if self.eat_reserved("until")? {
            Some(self.parse_while(true)?)
        } else if self.eat_reserved("for")? {
            Some(self.parse_for(start)?)
        } else if self.eat_reserved("select")? {
            Some(self.parse_select(start)?)
        } else if self.eat_reserved("case")? {
            Some(self.parse_case()?)
        } else if self.eat_reserved("{")? {
            let body = self.parse_compound_list()?;
            self.expect_reserved("}")?;
            Some(CompoundCommand::Brace(body))
        } else if self.reserved("[[") {
            self.bump(2);
            self.token(2)?;
            let expr = self.parse_cond_or()?;
            self.skip_blanks_and_newlines()?;
            if !self.eat_reserved("]]")? {
                return Err(self.unexpected(&["]]"]));
            }
            Some(CompoundCommand::Cond(expr, self.span_from(start)))
        } else if self.starts_with("((") {
            match self.try_arith_command(start)? {
                Some(command) => Some(command),
                None => Some(self.parse_subshell()?),
            }
        } else if self.peek() == Some(b'(') {
            Some(self.parse_subshell()?)
        } else if self.eat_reserved("function")? {
            return self.parse_function_keyword(start, start_pos).map(Some);
        } else if self.reserved("coproc") {
            return Err(ParseError::Refused(
                self.position(),
                "coproc",
                "coprocesses are job control past the call",
            ));
        } else {
            None
        };
        if let Some(compound) = compound {
            let redirects = self.parse_trailing_redirects()?;
            return Ok(Some(Command::Compound(Box::new(compound), redirects)));
        }
        if self.at_command_end() || self.at_list_end() {
            return Ok(None);
        }
        if let Some(def) = self.try_function_def(start, start_pos)? {
            return Ok(Some(def));
        }
        self.parse_simple(start).map(Some)
    }

    pub(super) fn at_command_end(&self) -> bool {
        match self.peek() {
            None => true,
            Some(b'&') => !self.starts_with("&>"),
            Some(byte) => matches!(byte, b'\n' | b';' | b'|' | b')'),
        }
    }

    pub(super) fn parse_trailing_redirects(&mut self) -> Parsed<Vec<Redirect>> {
        let mut redirects = Vec::new();
        loop {
            self.skip_blanks();
            if !self.at_redirect() {
                return Ok(redirects);
            }
            redirects.push(self.parse_redirect()?);
        }
    }

    pub(super) fn parse_simple(&mut self, start: u32) -> Parsed<Command> {
        let mut assignments = Vec::new();
        let mut words: Vec<Arg> = Vec::new();
        let mut redirects = Vec::new();
        let mut declaration = false;
        loop {
            self.skip_blanks();
            if self.at_command_end() {
                break;
            }
            if self.at_redirect() {
                redirects.push(self.parse_redirect()?);
                continue;
            }
            if (words.is_empty() || declaration) && self.assignment_ahead() {
                let assignment = self.parse_assignment()?;
                if words.is_empty() {
                    assignments.push(assignment);
                } else {
                    words.push(Arg::Assign(assignment));
                }
                continue;
            }
            if self.peek() == Some(b'(') {
                return Err(self.unexpected(&["<word>"]));
            }
            let Some(word) = self.read_word(WordMode::Normal)? else {
                return Err(self.unexpected(&["<word>"]));
            };
            if words.is_empty()
                && let Some(name) = word.static_text()
            {
                declaration = DECLARATIONS.contains(&name.as_str()) && word.as_literal().is_some();
            }
            words.push(Arg::Word(word));
        }
        if assignments.is_empty() && words.is_empty() && redirects.is_empty() {
            return Err(self.unexpected(&["<command>"]));
        }
        Ok(Command::Simple(SimpleCommand {
            assignments,
            words,
            redirects,
            span: self.span_from(start),
        }))
    }

    // -- compound commands ---------------------------------------------------

    pub(super) fn parse_if(&mut self) -> Parsed<CompoundCommand> {
        let mut branches = Vec::new();
        let mut otherwise = None;
        let condition = self.parse_compound_list()?;
        self.expect_reserved("then")?;
        let body = self.parse_compound_list()?;
        branches.push((condition, body));
        loop {
            self.skip_blanks_and_newlines()?;
            if self.eat_reserved("elif")? {
                let condition = self.parse_compound_list()?;
                self.expect_reserved("then")?;
                let body = self.parse_compound_list()?;
                branches.push((condition, body));
            } else if self.eat_reserved("else")? {
                otherwise = Some(self.parse_compound_list()?);
                self.expect_reserved("fi")?;
                break;
            } else if self.eat_reserved("fi")? {
                break;
            } else {
                return Err(self.unexpected(&["fi"]));
            }
        }
        Ok(CompoundCommand::If {
            branches,
            otherwise,
        })
    }

    pub(super) fn parse_while(&mut self, until: bool) -> Parsed<CompoundCommand> {
        let condition = self.parse_compound_list()?;
        let body = self.parse_do_group()?;
        Ok(CompoundCommand::While {
            until,
            condition,
            body,
        })
    }

    pub(super) fn parse_do_group(&mut self) -> Parsed<List> {
        self.skip_blanks_and_newlines()?;
        if self.eat_reserved("{")? {
            let body = self.parse_compound_list()?;
            self.expect_reserved("}")?;
            return Ok(body);
        }
        self.expect_reserved("do")?;
        let body = self.parse_compound_list()?;
        self.expect_reserved("done")?;
        Ok(body)
    }

    pub(super) fn parse_for(&mut self, start: u32) -> Parsed<CompoundCommand> {
        self.skip_blanks();
        if self.starts_with("((") {
            self.bump(2);
            self.token(2)?;
            let init = self.read_arith_clause(b';')?;
            let test = self.read_arith_clause(b';')?;
            let step = self.read_arith_clause(b')')?;
            if !self.eat(")") {
                return Err(self.unexpected(&["))"]));
            }
            self.skip_blanks();
            if self.peek() == Some(b';') {
                self.bump(1);
            }
            let body = self.parse_do_group()?;
            return Ok(CompoundCommand::ArithFor {
                init,
                test,
                step,
                body,
                span: self.span_from(start),
            });
        }
        let (name, words) = self.parse_for_head()?;
        let body = self.parse_do_group()?;
        Ok(CompoundCommand::For {
            name,
            words,
            body,
            span: self.span_from(start),
        })
    }

    pub(super) fn parse_select(&mut self, start: u32) -> Parsed<CompoundCommand> {
        let (name, words) = self.parse_for_head()?;
        let body = self.parse_do_group()?;
        Ok(CompoundCommand::Select {
            name,
            words,
            body,
            span: self.span_from(start),
        })
    }

    pub(super) fn parse_for_head(&mut self) -> Parsed<(String, Option<Vec<Word>>)> {
        self.skip_blanks();
        let Some(word) = self.read_word(WordMode::Normal)? else {
            return Err(self.unexpected_on_this_line(&["<name>"]));
        };
        // Bash judges the name when the loop runs, so a bad one is kept here.
        let name = word.static_text().unwrap_or_default();
        self.skip_blanks_and_newlines()?;
        let mut words = None;
        if self.eat_reserved("in")? {
            let mut list = Vec::new();
            loop {
                self.skip_blanks();
                match self.peek() {
                    Some(b';') => {
                        self.bump(1);
                        break;
                    }
                    Some(b'\n') => {
                        self.newline()?;
                        break;
                    }
                    None => break,
                    _ => {}
                }
                match self.read_word(WordMode::Normal)? {
                    Some(word) => list.push(word),
                    None => return Err(self.unexpected(&["<word>"])),
                }
            }
            words = Some(list);
        } else if self.peek() == Some(b';') {
            self.bump(1);
        }
        Ok((name, words))
    }

    pub(super) fn parse_case(&mut self) -> Parsed<CompoundCommand> {
        self.skip_blanks();
        let Some(word) = self.read_word(WordMode::Normal)? else {
            return Err(self.unexpected_on_this_line(&["<word>"]));
        };
        self.skip_blanks_and_newlines()?;
        if !self.eat_reserved("in")? {
            return Err(self.unexpected(&["in"]));
        }
        let mut arms = Vec::new();
        loop {
            self.skip_blanks_and_newlines()?;
            if self.eat_reserved("esac")? {
                break;
            }
            if self.peek() == Some(b'(') {
                self.bump(1);
            }
            let mut patterns = Vec::new();
            loop {
                self.skip_blanks();
                let Some(pattern) = self.read_word(WordMode::Normal)? else {
                    return Err(self.unexpected(&["<pattern>"]));
                };
                patterns.push(pattern);
                self.skip_blanks();
                if self.peek() == Some(b'|') {
                    self.bump(1);
                    continue;
                }
                if self.peek() == Some(b')') {
                    self.bump(1);
                    break;
                }
                return Err(self.unexpected(&[")"]));
            }
            let body = self.parse_list()?;
            self.skip_blanks_and_newlines()?;
            let end = if self.eat(";;&") {
                CaseEnd::Continue
            } else if self.eat(";;") {
                CaseEnd::Break
            } else if self.eat(";&") {
                CaseEnd::FallThrough
            } else if self.reserved("esac") {
                CaseEnd::Break
            } else {
                return Err(self.unexpected(&["esac"]));
            };
            arms.push(CaseArm {
                patterns,
                body,
                end,
            });
        }
        Ok(CompoundCommand::Case { word, arms })
    }

    pub(super) fn parse_subshell(&mut self) -> Parsed<CompoundCommand> {
        self.bump(1);
        self.token(1)?;
        let body = self.parse_compound_list()?;
        self.skip_blanks_and_newlines()?;
        if !self.eat(")") {
            return Err(self.unexpected(&[")"]));
        }
        Ok(CompoundCommand::Subshell(body))
    }

    /// `(( expr ))`, or nothing when the text is two nested subshells.
    pub(super) fn try_arith_command(&mut self, start: u32) -> Parsed<Option<CompoundCommand>> {
        let saved = self.save();
        self.bump(2);
        match self.read_inner(Inner::Arith, b"", false) {
            Ok(parts) if self.starts_with("))") => {
                let span = self.span_from(start);
                self.bump(2);
                self.token(4)?;
                let word = Word { parts, span };
                Ok(Some(CompoundCommand::Arith(word, span)))
            }
            Err(ParseError::Budget(which, limit)) => Err(ParseError::Budget(which, limit)),
            _ => {
                self.rewind(saved);
                Ok(None)
            }
        }
    }

    /// Where the parser stands, to go back to when a reading does not fit.
    pub(super) fn save(&self) -> Saved {
        Saved {
            pos: self.pos,
            depth: self.depth,
            pending: self.pending.len(),
            heredocs: self.heredocs.len(),
        }
    }

    pub(super) fn rewind(&mut self, saved: Saved) {
        self.pos = saved.pos;
        self.depth = saved.depth;
        self.pending.truncate(saved.pending);
        self.heredocs.truncate(saved.heredocs);
    }

    pub(super) fn read_arith_clause(&mut self, end: u8) -> Parsed<Option<Word>> {
        let start = self.offset();
        let parts = self.read_inner(Inner::Arith, &[end], false)?;
        let span = self.span_from(start);
        if self.peek() != Some(end) {
            return Err(self.unexpected(if end == b';' { &[";"] } else { &["))"] }));
        }
        self.bump(1);
        let word = Word { parts, span };
        let empty = word
            .static_text()
            .is_some_and(|text| text.trim().is_empty());
        Ok(if empty { None } else { Some(word) })
    }

    pub(super) fn try_function_def(
        &mut self,
        start: u32,
        start_pos: usize,
    ) -> Parsed<Option<Command>> {
        if self.assignment_ahead() {
            return Ok(None);
        }
        let mut end = self.pos;
        while let Some(byte) = self.bytes.get(end) {
            if is_meta(*byte) || matches!(byte, b' ' | b'\t' | b'\'' | b'"' | b'\\' | b'$' | b'`') {
                break;
            }
            end = end.saturating_add(1);
        }
        if end == self.pos {
            return Ok(None);
        }
        let mut probe = end;
        while matches!(self.bytes.get(probe), Some(b' ' | b'\t')) {
            probe = probe.saturating_add(1);
        }
        if self.bytes.get(probe) != Some(&b'(') {
            return Ok(None);
        }
        probe = probe.saturating_add(1);
        while matches!(self.bytes.get(probe), Some(b' ' | b'\t')) {
            probe = probe.saturating_add(1);
        }
        if self.bytes.get(probe) != Some(&b')') {
            return Ok(None);
        }
        let name = self.text(self.pos, end);
        self.pos = probe.saturating_add(1);
        self.token(name.len())?;
        self.parse_function_body(name, start, start_pos).map(Some)
    }

    pub(super) fn parse_function_keyword(
        &mut self,
        start: u32,
        start_pos: usize,
    ) -> Parsed<Command> {
        self.skip_blanks();
        let Some(word) = self.read_word(WordMode::Normal)? else {
            return Err(self.unexpected_on_this_line(&["<name>"]));
        };
        let name = word.static_text().unwrap_or_default();
        self.skip_blanks();
        if self.peek() == Some(b'(') {
            self.bump(1);
            self.skip_blanks();
            if !self.eat(")") {
                return Err(self.unexpected(&[")"]));
            }
        }
        self.parse_function_body(name, start, start_pos)
    }

    pub(super) fn parse_function_body(
        &mut self,
        name: String,
        start: u32,
        start_pos: usize,
    ) -> Parsed<Command> {
        self.skip_blanks_and_newlines()?;
        let Some(body) = self.parse_command()? else {
            return Err(self.unexpected(&["<compound command>"]));
        };
        if !matches!(body, Command::Compound(..)) {
            return Err(self.unexpected(&["<compound command>"]));
        }
        let text = self.text(start_pos, self.pos);
        Ok(Command::Function(Rc::new(FunctionDef {
            name,
            body,
            span: self.span_from(start),
            text,
        })))
    }

    // -- conditional expressions ---------------------------------------------

    pub(super) fn parse_cond_or(&mut self) -> Parsed<CondExpr> {
        self.enter()?;
        let mut left = self.parse_cond_and()?;
        let mut links = 0u32;
        loop {
            self.skip_blanks_and_newlines()?;
            if !self.eat("||") {
                break;
            }
            self.token(2)?;
            self.enter()?;
            links = links.saturating_add(1);
            let right = self.parse_cond_and()?;
            left = CondExpr::Or(Box::new(left), Box::new(right));
        }
        self.depth = self.depth.saturating_sub(links);
        self.leave();
        Ok(left)
    }

    pub(super) fn parse_cond_and(&mut self) -> Parsed<CondExpr> {
        self.enter()?;
        let mut left = self.parse_cond_not()?;
        let mut links = 0u32;
        loop {
            self.skip_blanks_and_newlines()?;
            if !self.eat("&&") {
                break;
            }
            self.token(2)?;
            self.enter()?;
            links = links.saturating_add(1);
            let right = self.parse_cond_not()?;
            left = CondExpr::And(Box::new(left), Box::new(right));
        }
        self.depth = self.depth.saturating_sub(links);
        self.leave();
        Ok(left)
    }

    pub(super) fn parse_cond_not(&mut self) -> Parsed<CondExpr> {
        self.enter()?;
        self.skip_blanks_and_newlines()?;
        let expr = if self.reserved("!") {
            self.bump(1);
            CondExpr::Not(Box::new(self.parse_cond_not()?))
        } else {
            self.parse_cond_primary()?
        };
        self.leave();
        Ok(expr)
    }

    pub(super) fn parse_cond_primary(&mut self) -> Parsed<CondExpr> {
        self.skip_blanks_and_newlines()?;
        if self.peek() == Some(b'(') {
            self.bump(1);
            let inner = self.parse_cond_or()?;
            self.skip_blanks_and_newlines()?;
            if !self.eat(")") {
                return Err(self.unexpected(&[")"]));
            }
            return Ok(inner);
        }
        if self.reserved("]]") || self.at_end() {
            return Err(self.unexpected(&["<word>"]));
        }
        let first = self.read_cond_word()?;
        self.skip_blanks();
        if let Some(op) = first.as_literal().filter(|op| is_unary_test(op)) {
            let op = op.to_owned();
            if self.reserved("]]")
                || self.starts_with("&&")
                || self.starts_with("||")
                || self.peek() == Some(b')')
            {
                let token = self.token_text().unwrap_or_default();
                return Err(self.error(
                    format!("unexpected argument `{token}' to conditional unary operator"),
                    &["<word>"],
                ));
            }
            let operand = self.read_cond_word()?;
            return Ok(CondExpr::Unary(op, operand));
        }
        let op = if self.eat("<") {
            Some("<".to_owned())
        } else if self.eat(">") {
            Some(">".to_owned())
        } else if self.reserved("]]")
            || self.starts_with("&&")
            || self.starts_with("||")
            || self.peek() == Some(b')')
        {
            None
        } else {
            let saved = self.pos;
            let word = self.read_cond_word()?;
            match word.as_literal() {
                Some(op) if is_binary_test(op) => Some(op.to_owned()),
                _ => {
                    self.pos = saved;
                    return Err(self.unexpected_cond());
                }
            }
        };
        let Some(op) = op else {
            return Ok(CondExpr::Word(first));
        };
        self.skip_blanks();
        if op == "=~" {
            let Some(regex) = self.read_word(WordMode::Regex)? else {
                return Err(self.unexpected_cond());
            };
            return Ok(CondExpr::Regex(first, regex));
        }
        let second = self.read_cond_word()?;
        Ok(CondExpr::Binary(first, op, second))
    }

    pub(super) fn unexpected_cond(&self) -> ParseError {
        match self.token_text() {
            Some(token) => self.error(
                format!("syntax error in conditional expression: unexpected token `{token}'"),
                &["<word>"],
            ),
            None => self.error("unexpected EOF while looking for `]]'".to_owned(), &["]]"]),
        }
    }

    pub(super) fn read_cond_word(&mut self) -> Parsed<Word> {
        self.skip_blanks_and_newlines()?;
        match self.read_word(WordMode::Normal)? {
            Some(word) => Ok(word),
            None => Err(self.unexpected_cond()),
        }
    }

    // -- redirections --------------------------------------------------------

    pub(super) fn at_redirect(&self) -> bool {
        let mut probe = self.pos;
        while matches!(self.bytes.get(probe), Some(b'0'..=b'9')) {
            probe = probe.saturating_add(1);
        }
        if probe == self.pos && self.bytes.get(probe) == Some(&b'{') {
            let mut end = probe.saturating_add(1);
            while matches!(self.bytes.get(end), Some(b) if b.is_ascii_alphanumeric() || *b == b'_')
            {
                end = end.saturating_add(1);
            }
            if end > probe.saturating_add(1) && self.bytes.get(end) == Some(&b'}') {
                probe = end.saturating_add(1);
            }
        }
        match self.bytes.get(probe) {
            Some(b'<' | b'>') => self.bytes.get(probe.saturating_add(1)) != Some(&b'('),
            Some(b'&') if probe == self.pos => {
                self.bytes.get(probe.saturating_add(1)) == Some(&b'>')
            }
            _ => false,
        }
    }

    pub(super) fn parse_redirect(&mut self) -> Parsed<Redirect> {
        let start = self.offset();
        let mut fd = RedirFd::Default;
        let digits_start = self.pos;
        while matches!(self.peek(), Some(b'0'..=b'9')) {
            self.bump(1);
        }
        if self.pos > digits_start {
            let number = self
                .text(digits_start, self.pos)
                .parse::<u32>()
                .unwrap_or(u32::MAX);
            fd = RedirFd::Number(number);
        } else if self.peek() == Some(b'{') {
            let name_start = self.pos.saturating_add(1);
            let mut end = name_start;
            while matches!(self.bytes.get(end), Some(b) if b.is_ascii_alphanumeric() || *b == b'_')
            {
                end = end.saturating_add(1);
            }
            fd = RedirFd::Variable(self.text(name_start, end));
            self.pos = end.saturating_add(1);
        }
        let op = if self.eat("<<<") {
            RedirOp::HereString
        } else if self.eat("<<-") {
            return self.parse_heredoc(fd, start, true);
        } else if self.eat("<<") {
            return self.parse_heredoc(fd, start, false);
        } else if self.eat("<&") {
            RedirOp::DupIn
        } else if self.eat("<>") {
            RedirOp::ReadWrite
        } else if self.eat("<") {
            RedirOp::Read
        } else if self.eat(">>") {
            RedirOp::Append
        } else if self.eat(">&") {
            RedirOp::DupOut
        } else if self.eat(">|") {
            RedirOp::Clobber
        } else if self.eat(">") {
            RedirOp::Write
        } else if self.eat("&>>") {
            RedirOp::AppendBoth
        } else if self.eat("&>") {
            RedirOp::WriteBoth
        } else {
            return Err(self.unexpected(&["<word>"]));
        };
        self.token(2)?;
        self.skip_blanks();
        let Some(word) = self.read_word(WordMode::Normal)? else {
            return Err(self.unexpected_on_this_line(&["<word>"]));
        };
        Ok(Redirect {
            fd,
            op,
            target: RedirTarget::Word(word),
            span: self.span_from(start),
        })
    }

    pub(super) fn parse_heredoc(
        &mut self,
        fd: RedirFd,
        start: u32,
        strip_tabs: bool,
    ) -> Parsed<Redirect> {
        self.token(2)?;
        self.skip_blanks();
        let Some(word) = self.read_word(WordMode::Normal)? else {
            return Err(self.unexpected_on_this_line(&["<word>"]));
        };
        let quoted = word.has_quotes();
        let delimiter = delimiter_text(&word);
        let index = self.heredocs.len();
        self.heredocs.push(DocSlot {
            doc: HereDoc {
                body: Word::default(),
                quoted,
                strip_tabs,
                missing_delimiter: None,
            },
        });
        let line = self.position().line;
        self.pending.push(PendingDoc {
            delimiter,
            strip_tabs,
            quoted,
            index,
            line,
        });
        Ok(Redirect {
            fd,
            op: RedirOp::HereDoc,
            target: RedirTarget::HereDoc(index),
            span: self.span_from(start),
        })
    }

    // -- assignments ---------------------------------------------------------

    /// Whether `name=`, `name+=`, `name[...]=` or `name[...]+=` is at the cursor.
    pub(super) fn assignment_ahead(&self) -> bool {
        let mut probe = self.pos;
        match self.bytes.get(probe) {
            Some(b) if b.is_ascii_alphabetic() || *b == b'_' => {}
            _ => return false,
        }
        while matches!(self.bytes.get(probe), Some(b) if b.is_ascii_alphanumeric() || *b == b'_') {
            probe = probe.saturating_add(1);
        }
        if self.bytes.get(probe) == Some(&b'[') {
            let Some(end) = self.matching_bracket(probe) else {
                return false;
            };
            probe = end.saturating_add(1);
        }
        if self.bytes.get(probe) == Some(&b'+') {
            probe = probe.saturating_add(1);
        }
        self.bytes.get(probe) == Some(&b'=')
    }

    /// The index of the `]` that closes the `[` at `open`, skipping quotes.
    pub(super) fn matching_bracket(&self, open: usize) -> Option<usize> {
        let mut depth = 0u32;
        let mut probe = open;
        loop {
            let byte = *self.bytes.get(probe)?;
            match byte {
                b'[' => depth = depth.saturating_add(1),
                b']' => {
                    depth = depth.saturating_sub(1);
                    if depth == 0 {
                        return Some(probe);
                    }
                }
                b'\\' => probe = probe.saturating_add(1),
                b'\'' | b'"' => {
                    probe = probe.saturating_add(1);
                    while *self.bytes.get(probe)? != byte {
                        probe = probe.saturating_add(1);
                    }
                }
                b' ' | b'\t' | b'\n' | b';' | b'&' | b'|' | b'<' | b'>' => return None,
                _ => {}
            }
            probe = probe.saturating_add(1);
        }
    }

    pub(super) fn parse_assignment(&mut self) -> Parsed<Assignment> {
        let start = self.offset();
        let name_start = self.pos;
        while matches!(self.peek(), Some(b) if b.is_ascii_alphanumeric() || b == b'_') {
            self.bump(1);
        }
        let name = self.text(name_start, self.pos);
        let mut index = None;
        if self.peek() == Some(b'[') {
            self.bump(1);
            let sub_start = self.offset();
            let parts = self.read_inner(Inner::Subscript, b"", false)?;
            index = Some(Word {
                parts,
                span: self.span_from(sub_start),
            });
            if !self.eat("]") {
                return Err(self.unexpected(&["]"]));
            }
        }
        let append = self.eat("+");
        if !self.eat("=") {
            return Err(self.unexpected(&["="]));
        }
        self.token(name.len())?;
        let value = if self.peek() == Some(b'(') {
            self.bump(1);
            AssignValue::Array(self.parse_array_elements()?)
        } else {
            let value_start = self.offset();
            let word = self.read_word(WordMode::Normal)?.unwrap_or(Word {
                parts: Vec::new(),
                span: self.span_from(value_start),
            });
            AssignValue::Scalar(word)
        };
        Ok(Assignment {
            name,
            index,
            append,
            value,
            span: self.span_from(start),
        })
    }

    pub(super) fn parse_array_elements(&mut self) -> Parsed<Vec<ArrayElement>> {
        let mut elements = Vec::new();
        loop {
            self.skip_blanks_and_newlines()?;
            match self.peek() {
                None => return Err(self.eof_looking_for(')')),
                Some(b')') => {
                    self.bump(1);
                    return Ok(elements);
                }
                _ => {}
            }
            if self.peek() == Some(b'[')
                && let Some(close) = self.matching_bracket(self.pos)
            {
                let after = self.bytes.get(close.saturating_add(1)).copied();
                let after_plus = self.bytes.get(close.saturating_add(2)).copied();
                if after == Some(b'=') || (after == Some(b'+') && after_plus == Some(b'=')) {
                    self.bump(1);
                    let key_start = self.offset();
                    let parts = self.read_inner(Inner::Subscript, b"", false)?;
                    let key = Word {
                        parts,
                        span: self.span_from(key_start),
                    };
                    self.bump(1);
                    let append = self.eat("+");
                    self.bump(1);
                    let value_start = self.offset();
                    let value = self.read_word(WordMode::Normal)?.unwrap_or(Word {
                        parts: Vec::new(),
                        span: self.span_from(value_start),
                    });
                    elements.push(ArrayElement {
                        key: Some(key),
                        append,
                        value,
                    });
                    continue;
                }
            }
            let Some(value) = self.read_word(WordMode::Normal)? else {
                return Err(self.unexpected(&["<word>"]));
            };
            elements.push(ArrayElement {
                key: None,
                append: false,
                value,
            });
        }
    }
}
