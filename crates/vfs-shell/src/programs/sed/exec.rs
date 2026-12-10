//! `sed` pattern/hold-space virtual machine and line execution engine.

use super::compile::*;
use super::*;

// ---------------------------------------------------------------------------
// Execution
// ---------------------------------------------------------------------------

/// An input line: its text without the delimiter, and whether it had one.
#[derive(Clone, Debug, Default)]
pub(super) struct Line {
    pub(super) text: String,
    pub(super) chomped: bool,
    pub(super) unit: usize,
}

/// What one run of the script reads, in order: lines, and the inputs that could not be read.
pub(super) enum Item {
    Line(Line),
    Unreadable(String, i32),
    Taken,
}

/// The items of a run; an unreadable input is reported when the run reaches it, as GNU opens files.
pub(super) struct Stream {
    pub(super) items: Vec<Item>,
    pub(super) next: usize,
    pub(super) complaints: Vec<(String, i32)>,
    /// Set by a read error, which ends all input.
    pub(super) stopped: bool,
}

impl Stream {
    pub(super) fn new(items: Vec<Item>) -> Stream {
        Stream {
            items,
            next: 0,
            complaints: Vec::new(),
            stopped: false,
        }
    }

    fn take(&mut self) -> Option<Line> {
        if self.at_end() {
            return None;
        }
        let item = self.items.get_mut(self.next)?;
        self.next = self.next.saturating_add(1);
        match std::mem::replace(item, Item::Taken) {
            Item::Line(line) => Some(line),
            Item::Unreadable(..) | Item::Taken => None,
        }
    }

    /// Whether no line is left, reporting the unreadable inputs passed on the way.
    fn at_end(&mut self) -> bool {
        while !self.stopped {
            let Some(item) = self.items.get_mut(self.next) else {
                return true;
            };
            if matches!(item, Item::Line(_)) {
                return false;
            }
            if let Item::Unreadable(message, status) = std::mem::replace(item, Item::Taken) {
                self.stopped = status == READ_ERROR;
                self.complaints.push((message, status));
            }
            self.next = self.next.saturating_add(1);
        }
        true
    }
}

/// One output, and whether its last line still owes a delimiter.
#[derive(Clone, Debug, Default)]
pub(super) struct Out {
    pub(super) bytes: Vec<u8>,
    pub(super) missing: bool,
}

impl Out {
    fn text(&mut self, text: &str, delim: char) {
        if self.missing {
            push_char(&mut self.bytes, delim);
            self.missing = false;
        }
        self.bytes.extend_from_slice(text.as_bytes());
    }

    fn line(&mut self, text: &str, chomped: bool, delim: char) {
        self.text(text, delim);
        if chomped {
            push_char(&mut self.bytes, delim);
        } else {
            self.missing = true;
        }
    }
}

#[derive(Default)]
pub(super) struct Outputs {
    pub(super) stdout: Out,
    pub(super) stderr: Out,
    pub(super) in_place: Option<Out>,
    pub(super) files: Vec<Out>,
}

impl Outputs {
    fn current(&mut self) -> &mut Out {
        match &mut self.in_place {
            Some(out) => out,
            None => &mut self.stdout,
        }
    }

    fn sink(&mut self, sink: Sink) -> Option<&mut Out> {
        match sink {
            Sink::Stdout => Some(&mut self.stdout),
            Sink::Stderr => Some(&mut self.stderr),
            Sink::File(index) => self.files.get_mut(index),
        }
    }
}

/// How a pass of the script over the pattern space ended.
pub(super) enum End {
    /// The end of the script: print, then read the next line.
    Cycle,
    /// `d`: read the next line without printing.
    Delete,
    /// `D` with a newline left: run again without reading.
    Restart,
    /// `q`: print, then stop.
    Quit(i32),
    /// `Q`: stop.
    Exit(i32),
}

/// A run that cannot go on: what to say, and the status to end with.
pub(super) struct Fault {
    pub(super) message: String,
    pub(super) status: i32,
}

impl Fault {
    fn panic(message: &str) -> Fault {
        Fault {
            message: message.to_owned(),
            status: 4,
        }
    }

    fn spent() -> Fault {
        Fault {
            message: "the regular expression is too complex to match the pattern space".to_owned(),
            status: 4,
        }
    }

    fn no_regex() -> Fault {
        Fault {
            message: "-e expression #1, char 0: no previous regular expression".to_owned(),
            status: 1,
        }
    }
}

#[derive(Clone, Copy, Debug, Default)]
pub(super) struct Range {
    pub(super) active: bool,
    pub(super) end: usize,
}

pub(super) enum Queued {
    Text(String),
    File(String),
}

pub(super) struct Unit {
    pub(super) name: String,
    pub(super) original: Vec<u8>,
    pub(super) lines: Vec<Line>,
}

/// An input operand: its lines, or what to say about it and the status that leaves.
pub(super) enum Entry {
    Data(Unit),
    Unreadable(String, i32),
}

pub(super) struct Machine<'a> {
    pub(super) options: &'a Options,
    pub(super) program: &'a Program,
    pub(super) files: &'a Files,
    pub(super) delim: char,
    pub(super) quiet: bool,
    pub(super) space: String,
    pub(super) chomped: bool,
    pub(super) hold: String,
    pub(super) line: usize,
    pub(super) unit: usize,
    pub(super) names: Vec<String>,
    pub(super) replaced: bool,
    pub(super) last_regex: Option<usize>,
    pub(super) ranges: Vec<Range>,
    pub(super) queue: Vec<Queued>,
    pub(super) outputs: Outputs,
    /// For `R`: each file's lines and how many have been read.
    pub(super) cursors: BTreeMap<String, (Vec<Line>, usize)>,
    pub(super) steps: u64,
    pub(super) space_limit: usize,
    /// The worst status an unreadable input left.
    pub(super) bad: i32,
}

impl<'a> Machine<'a> {
    pub(super) fn new(options: &'a Options, program: &'a Program, files: &'a Files) -> Machine<'a> {
        Machine {
            options,
            program,
            files,
            delim: options.delimiter(),
            quiet: options.quiet || program.quiet,
            space: String::new(),
            chomped: true,
            hold: String::new(),
            line: 0,
            unit: 0,
            names: Vec::new(),
            replaced: false,
            last_regex: None,
            ranges: fresh_ranges(program),
            queue: Vec::new(),
            outputs: Outputs {
                files: vec![Out::default(); program.writes.len()],
                ..Outputs::default()
            },
            cursors: BTreeMap::new(),
            steps: 0,
            space_limit: SPACE_FLOOR,
            bad: 0,
        }
    }

    pub(super) fn process(mut self, stdin: &[u8]) -> SedOutput {
        let entries = self.entries(stdin);
        let input: usize = entries
            .iter()
            .map(|entry| match entry {
                Entry::Data(unit) => unit.original.len(),
                Entry::Unreadable(..) => 0,
            })
            .fold(0, usize::saturating_add);
        self.space_limit = SPACE_FLOOR.saturating_add(input.saturating_mul(SPACE_PER_INPUT));
        let mut writes = Vec::new();
        let mut outcome: Result<Option<i32>, Fault> = Ok(None);
        if self.options.separate {
            for entry in entries {
                let unit = match entry {
                    Entry::Data(unit) => unit,
                    Entry::Unreadable(message, status) => {
                        self.complain(&message);
                        self.bad = self.bad.max(status);
                        if status == READ_ERROR {
                            break;
                        }
                        continue;
                    }
                };
                self.line = 0;
                self.ranges = fresh_ranges(self.program);
                if self.options.in_place.is_some() {
                    self.outputs.in_place = Some(Out::default());
                }
                let items = unit.lines.into_iter().map(Item::Line).collect();
                outcome = self.stream(Stream::new(items));
                // A file is published only when its edit ended well, by its end or a quit.
                if let (Some(out), Ok(_)) = (self.outputs.in_place.take(), &outcome) {
                    let suffix = self.options.in_place.as_deref().unwrap_or_default();
                    if !suffix.is_empty() {
                        writes.push(SedWrite {
                            path: backup_name(&unit.name, suffix),
                            data: unit.original,
                            kind: WriteKind::Backup {
                                source: unit.name.clone(),
                            },
                        });
                    }
                    writes.push(SedWrite {
                        path: unit.name,
                        data: out.bytes,
                        kind: WriteKind::InPlace,
                    });
                }
                if !matches!(outcome, Ok(None)) {
                    break;
                }
            }
        } else {
            let mut items = Vec::new();
            for entry in entries {
                match entry {
                    Entry::Data(unit) => items.extend(unit.lines.into_iter().map(Item::Line)),
                    Entry::Unreadable(message, status) => {
                        items.push(Item::Unreadable(message, status));
                    }
                }
            }
            outcome = self.stream(Stream::new(items));
        }
        let status = match outcome {
            Err(fault) => {
                self.complain(&fault.message);
                fault.status
            }
            Ok(_) if self.bad != 0 => self.bad,
            Ok(code) => code.unwrap_or(0),
        };
        for (name, out) in self.program.writes.iter().zip(self.outputs.files) {
            writes.push(SedWrite {
                path: name.clone(),
                data: out.bytes,
                kind: WriteKind::Script,
            });
        }
        SedOutput {
            stdout: self.outputs.stdout.bytes,
            stderr: self.outputs.stderr.bytes,
            status,
            writes,
        }
    }

    /// Each operand's lines, or what GNU says when it cannot read it.
    fn entries(&mut self, stdin: &[u8]) -> Vec<Entry> {
        let in_place = self.options.in_place.is_some();
        let mut entries = Vec::new();
        let mut stdin = Some(stdin);
        for name in self.options.operand_names() {
            let content = if name == "-" && !in_place {
                // Standard input is read once; a second `-` finds it at its end.
                Ok(stdin.take().unwrap_or_default().to_vec())
            } else {
                self.files
                    .get(&name)
                    .cloned()
                    .unwrap_or_else(|| Err("No such file or directory".to_owned()))
            };
            entries.push(match content {
                Ok(bytes) => {
                    let index = self.names.len();
                    self.names.push(name.clone());
                    Entry::Data(Unit {
                        lines: split_lines(&bytes, self.delim, index),
                        name,
                        original: bytes,
                    })
                }
                Err(error) if error == "Is a directory" && in_place => Entry::Unreadable(
                    format!("couldn't edit {name}: not a regular file"),
                    READ_ERROR,
                ),
                Err(error) if error == "Is a directory" => {
                    Entry::Unreadable(format!("read error on {name}: {error}"), READ_ERROR)
                }
                Err(error) => Entry::Unreadable(format!("can't read {name}: {error}"), 2),
            });
        }
        entries
    }

    /// Run the script over every line of `input`; `Some` is the status a quit gave.
    fn stream(&mut self, mut input: Stream) -> Result<Option<i32>, Fault> {
        let outcome = self.cycles(&mut input);
        for (message, status) in std::mem::take(&mut input.complaints) {
            self.complain(&message);
            self.bad = self.bad.max(status);
        }
        outcome
    }

    fn cycles(&mut self, input: &mut Stream) -> Result<Option<i32>, Fault> {
        while let Some(line) = input.take() {
            self.load(line);
            loop {
                match self.execute(input)? {
                    End::Cycle => {
                        self.autoprint();
                        self.flush();
                        break;
                    }
                    End::Delete => {
                        self.flush();
                        break;
                    }
                    End::Restart => self.flush(),
                    End::Quit(code) => {
                        self.autoprint();
                        self.flush();
                        return Ok(Some(code));
                    }
                    End::Exit(code) => return Ok(Some(code)),
                }
            }
        }
        Ok(None)
    }

    fn load(&mut self, line: Line) {
        self.space = line.text;
        self.chomped = line.chomped;
        self.unit = line.unit;
        self.line = self.line.saturating_add(1);
        self.replaced = false;
        self.steps = 0;
    }

    fn execute(&mut self, input: &mut Stream) -> Result<End, Fault> {
        let program = self.program;
        let delim = self.delim;
        let mut pc = 0usize;
        while let Some(cmd) = program.cmds.get(pc) {
            self.steps = self.steps.saturating_add(1);
            if self.steps > STEP_BUDGET {
                return Err(Fault::panic("the script ran past its step budget"));
            }
            let next = pc.saturating_add(1);
            if !self.selected(pc, cmd, input)? {
                pc = match cmd.kind {
                    Kind::Block(end) => end.saturating_add(1),
                    _ => next,
                };
                continue;
            }
            match &cmd.kind {
                Kind::Block(_) | Kind::EndBlock | Kind::Label | Kind::Nop => {}
                Kind::Jump(when, _, target) => {
                    let jump = match when {
                        Jump::Always => true,
                        Jump::IfReplaced => std::mem::replace(&mut self.replaced, false),
                        Jump::UnlessReplaced => !std::mem::replace(&mut self.replaced, false),
                    };
                    if jump {
                        pc = *target;
                        continue;
                    }
                }
                Kind::LineNumber => {
                    let text = format!("{}{delim}", self.line);
                    self.outputs.current().text(&text, delim);
                }
                Kind::Append(text) => self.queue.push(Queued::Text(text.clone())),
                Kind::Insert(text) => self.outputs.current().text(text, delim),
                Kind::Change(text) => {
                    if !self.ranges.get(pc).is_some_and(|range| range.active) {
                        self.outputs.current().text(text, delim);
                    }
                    return Ok(End::Delete);
                }
                Kind::Delete => return Ok(End::Delete),
                Kind::DeleteFirst => {
                    return Ok(match self.space.split_once(delim) {
                        Some((_, rest)) => {
                            self.space = rest.to_owned();
                            End::Restart
                        }
                        None => End::Delete,
                    });
                }
                Kind::FileName => {
                    let name = self.names.get(self.unit).map_or("-", String::as_str);
                    let text = format!("{name}{delim}");
                    self.outputs.current().text(&text, delim);
                }
                Kind::Get => self.space.clone_from(&self.hold),
                Kind::GetAppend => {
                    self.space.push(delim);
                    self.space.push_str(&self.hold);
                }
                Kind::Hold => self.hold.clone_from(&self.space),
                Kind::HoldAppend => {
                    self.hold.push(delim);
                    self.hold.push_str(&self.space);
                }
                Kind::Exchange => std::mem::swap(&mut self.space, &mut self.hold),
                Kind::List(width) => {
                    let width = width.unwrap_or(self.options.line_width);
                    let text = list(&self.space, width, delim);
                    self.outputs.current().text(&text, delim);
                }
                Kind::Next => {
                    if input.at_end() {
                        return Ok(End::Cycle);
                    }
                    self.autoprint();
                    self.flush();
                    if let Some(line) = input.take() {
                        self.load(line);
                    }
                }
                Kind::NextAppend => {
                    if input.at_end() {
                        return Ok(End::Cycle);
                    }
                    self.flush();
                    if let Some(line) = input.take() {
                        let mut space = std::mem::take(&mut self.space);
                        space.push(delim);
                        space.push_str(&line.text);
                        self.load(Line {
                            text: space,
                            ..line
                        });
                    }
                }
                Kind::Print => self
                    .outputs
                    .current()
                    .line(&self.space, self.chomped, delim),
                Kind::PrintFirst => {
                    let first = self.space.split(delim).next().unwrap_or_default();
                    self.outputs.current().line(first, true, delim);
                }
                Kind::Quit(code) => return Ok(End::Quit(*code)),
                Kind::QuitSilent(code) => return Ok(End::Exit(*code)),
                Kind::ReadFile(name) => self.queue.push(Queued::File(name.clone())),
                Kind::ReadLine(name) => {
                    if let Some(text) = self.read_line(name) {
                        self.queue.push(Queued::Text(text));
                    }
                }
                Kind::Substitute(subst) => self.substitute(subst)?,
                Kind::Translate(map) => {
                    self.space = self
                        .space
                        .chars()
                        .map(|ch| {
                            map.iter()
                                .find(|(from, _)| *from == ch)
                                .map_or(ch, |(_, to)| *to)
                        })
                        .collect();
                }
                Kind::Write(sink) => {
                    if let Some(out) = self.outputs.sink(*sink) {
                        out.line(&self.space, self.chomped, delim);
                    }
                }
                Kind::WriteFirst(sink) => {
                    let first = self.space.split(delim).next().unwrap_or_default();
                    if let Some(out) = self.outputs.sink(*sink) {
                        out.line(first, true, delim);
                    }
                }
                Kind::Zap => self.space.clear(),
            }
            if self.space.len().saturating_add(self.hold.len()) > self.space_limit {
                return Err(Fault::panic(
                    "the pattern and hold spaces outgrew their limit",
                ));
            }
            pc = next;
        }
        Ok(End::Cycle)
    }

    /// Whether `cmd` applies to the current line, stepping its range.
    fn selected(&mut self, pc: usize, cmd: &Cmd, input: &mut Stream) -> Result<bool, Fault> {
        let matched = match (cmd.first, cmd.second) {
            (None, _) => true,
            (Some(first), None) => self.matches(first, input)?,
            (Some(first), Some(second)) => self.in_range(pc, first, second, input)?,
        };
        Ok(matched != cmd.negate)
    }

    fn matches(&mut self, addr: Addr, input: &mut Stream) -> Result<bool, Fault> {
        Ok(match addr {
            Addr::Line(number) => self.line == number,
            Addr::Step(first, 0) => self.line == first,
            Addr::Step(first, step) => {
                self.line
                    .checked_sub(first)
                    .and_then(|distance| distance.checked_rem(step))
                    == Some(0)
            }
            Addr::Last => input.at_end(),
            Addr::Match(regex) => self.search(regex)?,
            Addr::Plus(_) | Addr::Multiple(_) => false,
        })
    }

    fn in_range(
        &mut self,
        pc: usize,
        first: Addr,
        second: Addr,
        input: &mut Stream,
    ) -> Result<bool, Fault> {
        let state = self.ranges.get(pc).copied().unwrap_or_default();
        if state.active {
            let (keep, matched) = match second {
                Addr::Line(end) => (self.line < end, self.line <= end),
                Addr::Plus(_) | Addr::Multiple(_) => {
                    (self.line < state.end, self.line <= state.end)
                }
                Addr::Last => (!input.at_end(), true),
                Addr::Match(regex) => (!self.search(regex)?, true),
                Addr::Step(..) => (false, true),
            };
            self.set_range(pc, keep, state.end);
            return Ok(matched);
        }
        if !self.matches(first, input)? {
            return Ok(false);
        }
        let end = match second {
            Addr::Line(end) if self.line >= end => return Ok(true),
            Addr::Line(end) => end,
            Addr::Plus(0) | Addr::Multiple(0) => return Ok(true),
            Addr::Plus(count) => self.line.saturating_add(count),
            Addr::Multiple(step) => match self.line.checked_rem(step) {
                None => return Ok(true),
                Some(rem) => self.line.saturating_sub(rem).saturating_add(step),
            },
            Addr::Last | Addr::Match(_) | Addr::Step(..) => 0,
        };
        self.set_range(pc, true, end);
        Ok(true)
    }

    fn set_range(&mut self, pc: usize, active: bool, end: usize) {
        if let Some(range) = self.ranges.get_mut(pc) {
            *range = Range { active, end };
        }
    }

    /// The regex at `index`, or the last one used for `None`; it becomes the last one used.
    fn regex(&mut self, index: Option<usize>) -> Result<&'a Regex, Fault> {
        let program = self.program;
        let index = index.or(self.last_regex).ok_or_else(Fault::no_regex)?;
        self.last_regex = Some(index);
        program.regexes.get(index).ok_or_else(Fault::no_regex)
    }

    fn search(&mut self, index: Option<usize>) -> Result<bool, Fault> {
        let regex = self.regex(index)?;
        let chars: Vec<char> = self.space.chars().collect();
        Ok(regex
            .find_at(&chars, 0)
            .map_err(|_| Fault::spent())?
            .is_some())
    }

    fn substitute(&mut self, subst: &Subst) -> Result<(), Fault> {
        let regex = self.regex(subst.regex)?;
        let chars: Vec<char> = self.space.chars().collect();
        let mut out = String::new();
        let mut copied = 0usize;
        let mut from = 0usize;
        let mut count = 0usize;
        let mut previous_end: Option<usize> = None;
        let mut any = false;
        while from <= chars.len() {
            let Some(caps) = regex.find_at(&chars, from).map_err(|_| Fault::spent())? else {
                break;
            };
            let Some(Some((start, end))) = caps.first().copied() else {
                break;
            };
            // An empty match just after the previous match is no match, as in GNU.
            if start == end && previous_end == Some(start) {
                from = start.saturating_add(1);
                continue;
            }
            count = count.saturating_add(1);
            if count >= subst.occurrence {
                out.extend(chars.get(copied..start).unwrap_or_default());
                expand(&subst.replacement, &chars, &caps, &mut out);
                copied = end;
                any = true;
                if !subst.global {
                    break;
                }
            }
            previous_end = Some(end);
            from = if start == end {
                end.saturating_add(1)
            } else {
                end
            };
        }
        if !any {
            return Ok(());
        }
        out.extend(chars.get(copied..).unwrap_or_default());
        self.space = out;
        self.replaced = true;
        let delim = self.delim;
        if subst.print {
            self.outputs
                .current()
                .line(&self.space, self.chomped, delim);
        }
        if let Some(out) = subst.write.and_then(|sink| self.outputs.sink(sink)) {
            out.line(&self.space, self.chomped, delim);
        }
        Ok(())
    }

    /// The next line of `name` for `R`, with its delimiter if it had one.
    fn read_line(&mut self, name: &str) -> Option<String> {
        let Some(Ok(bytes)) = self.files.get(name) else {
            return None;
        };
        let delim = self.delim;
        let (lines, cursor) = self
            .cursors
            .entry(name.to_owned())
            .or_insert_with(|| (split_lines(bytes, delim, 0), 0));
        let line = lines.get(*cursor)?;
        *cursor = cursor.saturating_add(1);
        let mut text = line.text.clone();
        if line.chomped {
            text.push(delim);
        }
        Some(text)
    }

    fn autoprint(&mut self) {
        if !self.quiet {
            self.outputs
                .current()
                .line(&self.space, self.chomped, self.delim);
        }
    }

    /// Write what `a`, `r` and `R` queued during the cycle.
    fn flush(&mut self) {
        for queued in std::mem::take(&mut self.queue) {
            match queued {
                Queued::Text(text) => self.outputs.current().text(&text, self.delim),
                Queued::File(name) => {
                    if let Some(Ok(bytes)) = self.files.get(&name) {
                        self.outputs.current().bytes.extend_from_slice(bytes);
                    }
                }
            }
        }
    }

    fn complain(&mut self, message: &str) {
        let text = format!("sed: {message}\n");
        self.outputs.stderr.bytes.extend_from_slice(text.as_bytes());
    }
}

/// Each command's range state at the start of an input: only `0,/re/` starts open.
pub(super) fn fresh_ranges(program: &Program) -> Vec<Range> {
    program
        .cmds
        .iter()
        .map(|cmd| Range {
            active: cmd.first == Some(Addr::Line(0)),
            end: 0,
        })
        .collect()
}

/// Append the replacement for one match, applying GNU's case conversions.
pub(super) fn expand(parts: &[Part], chars: &[char], caps: &Captures, out: &mut String) {
    let mut mode: Option<Case> = None;
    let mut once: Option<Case> = None;
    for part in parts {
        match part {
            Part::Text(text) => push_cased(out, text.chars(), mode, &mut once),
            Part::Group(group) => {
                if let Some(Some((start, end))) = caps.get(*group) {
                    let piece = chars.get(*start..*end).unwrap_or_default();
                    push_cased(out, piece.iter().copied(), mode, &mut once);
                }
            }
            Part::Case(op) => match op {
                CaseOp::Lower => {
                    mode = Some(Case::Lower);
                    once = None;
                }
                CaseOp::Upper => {
                    mode = Some(Case::Upper);
                    once = None;
                }
                CaseOp::LowerNext => once = Some(Case::Lower),
                CaseOp::UpperNext => once = Some(Case::Upper),
                CaseOp::End => {
                    mode = None;
                    once = None;
                }
            },
        }
    }
}

pub(super) fn push_cased(
    out: &mut String,
    chars: impl Iterator<Item = char>,
    mode: Option<Case>,
    once: &mut Option<Case>,
) {
    for ch in chars {
        match once.take().or(mode) {
            Some(Case::Upper) => out.extend(ch.to_uppercase()),
            Some(Case::Lower) => out.extend(ch.to_lowercase()),
            None => out.push(ch),
        }
    }
}

pub(super) fn split_lines(bytes: &[u8], delim: char, unit: usize) -> Vec<Line> {
    let text = String::from_utf8_lossy(bytes);
    let mut lines = Vec::new();
    let mut rest: &str = &text;
    while !rest.is_empty() {
        match rest.split_once(delim) {
            Some((line, after)) => {
                lines.push(Line {
                    text: line.to_owned(),
                    chomped: true,
                    unit,
                });
                rest = after;
            }
            None => {
                lines.push(Line {
                    text: rest.to_owned(),
                    chomped: false,
                    unit,
                });
                break;
            }
        }
    }
    lines
}

/// The `l` command's view of the pattern space: escapes for the unprintable, wrapped at `width`.
pub(super) fn list(text: &str, width: usize, delim: char) -> String {
    let mut out = String::new();
    let mut column = 0usize;
    for byte in text.bytes() {
        let piece = match byte {
            b'\\' => "\\\\".to_owned(),
            0x07 => "\\a".to_owned(),
            0x08 => "\\b".to_owned(),
            0x0c => "\\f".to_owned(),
            b'\n' => "\\n".to_owned(),
            b'\r' => "\\r".to_owned(),
            b'\t' => "\\t".to_owned(),
            0x0b => "\\v".to_owned(),
            0x20..=0x7e => char::from(byte).to_string(),
            _ => format!("\\{byte:03o}"),
        };
        if width > 0 && column.saturating_add(piece.len()) > width.saturating_sub(1) {
            out.push_str("\\\n");
            column = 0;
        }
        column = column.saturating_add(piece.len());
        out.push_str(&piece);
    }
    out.push('$');
    out.push(delim);
    out
}

/// Where `-i` with `suffix` keeps the original: a `*` in the suffix stands for the file's name.
pub(super) fn backup_name(name: &str, suffix: &str) -> String {
    if !suffix.contains('*') {
        return format!("{name}{suffix}");
    }
    let (dir, base) = match name.rsplit_once('/') {
        Some((dir, base)) => (format!("{dir}/"), base),
        None => (String::new(), name),
    };
    let replaced = suffix.replace('*', base);
    if replaced.contains('/') {
        replaced
    } else {
        format!("{dir}{replaced}")
    }
}

pub(super) fn push_char(bytes: &mut Vec<u8>, ch: char) {
    let mut buffer = [0u8; 4];
    bytes.extend_from_slice(ch.encode_utf8(&mut buffer).as_bytes());
}
