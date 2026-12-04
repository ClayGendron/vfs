//! Shell patterns: `*`, `?`, bracket expressions and, with `extglob`, the
//! five pattern lists. A pattern is compiled from characters that each
//! carry whether they were quoted, since a quoted `*` is only a star.
//! A pattern of `*`, `?` and brackets alone runs as a set of pattern
//! positions stepped once per text character, so one match, one affix cut or
//! one leftmost-longest search costs at most the pattern's size times the
//! text's. A pattern holding an extglob list runs the memoized walk instead.

use std::collections::BTreeMap;

/// A pattern character and whether it was quoted.
pub type PatChar = (char, bool);

#[derive(Clone, Debug, PartialEq, Eq)]
enum Node {
    Char(char),
    Any,
    Star,
    Class(Class),
    /// An extglob list: its operator and its alternatives.
    List(char, Vec<Vec<Node>>),
}

#[derive(Clone, Debug, PartialEq, Eq)]
struct Class {
    negated: bool,
    items: Vec<ClassItem>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
enum ClassItem {
    Char(char),
    Range(char, char),
    Named(String),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Pattern {
    nodes: Vec<Node>,
}

/// How a match is judged.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct MatchOptions {
    pub nocase: bool,
    /// A leading `.` and every `/` must be matched by a literal, as in a path.
    pub path: bool,
    pub dotglob: bool,
}

/// Whether the characters hold an unquoted pattern character.
pub fn has_glob(chars: &[PatChar], extglob: bool) -> bool {
    let mut iter = chars.iter().peekable();
    while let Some((ch, quoted)) = iter.next() {
        if *quoted {
            continue;
        }
        match ch {
            '*' | '?' => return true,
            '[' => {
                if bracket_end(
                    chars,
                    chars.len().saturating_sub(iter.len()).saturating_sub(1),
                )
                .is_some()
                {
                    return true;
                }
            }
            '+' | '@' | '!'
                if extglob
                    && iter
                        .peek()
                        .is_some_and(|(next, quoted)| *next == '(' && !quoted) =>
            {
                return true;
            }
            _ => {}
        }
    }
    false
}

/// The index of the `]` closing the bracket expression opened at `open`.
fn bracket_end(chars: &[PatChar], open: usize) -> Option<usize> {
    let mut index = open.saturating_add(1);
    if matches!(chars.get(index), Some(('!' | '^', false))) {
        index = index.saturating_add(1);
    }
    if matches!(chars.get(index), Some((']', _))) {
        index = index.saturating_add(1);
    }
    while let Some((ch, quoted)) = chars.get(index) {
        if *ch == '['
            && !quoted
            && matches!(
                chars.get(index.saturating_add(1)),
                Some((':' | '=' | '.', false))
            )
        {
            let delim = chars.get(index.saturating_add(1)).map_or(':', |c| c.0);
            let mut probe = index.saturating_add(2);
            let mut closed = None;
            while let Some((c, _)) = chars.get(probe) {
                if *c == delim && matches!(chars.get(probe.saturating_add(1)), Some((']', _))) {
                    closed = Some(probe.saturating_add(1));
                    break;
                }
                probe = probe.saturating_add(1);
            }
            if let Some(end) = closed {
                index = end.saturating_add(1);
                continue;
            }
        }
        if *ch == ']' && !quoted {
            return Some(index);
        }
        index = index.saturating_add(1);
    }
    None
}

impl Pattern {
    pub fn compile(chars: &[PatChar], extglob: bool) -> Pattern {
        let mut pos = 0;
        let nodes = compile_seq(chars, &mut pos, extglob, false);
        Pattern { nodes }
    }

    pub fn matches(&self, text: &str, options: MatchOptions) -> bool {
        let chars: Vec<char> = text.chars().collect();
        self.matches_chars(&chars, options)
    }

    /// Whether the pattern matches all of `text`.
    pub fn matches_chars(&self, text: &[char], options: MatchOptions) -> bool {
        self.matches_counted(text, options, &mut 0)
    }

    /// Whether the pattern matches all of `text`, adding the steps spent to `steps`.
    pub fn matches_counted(&self, text: &[char], options: MatchOptions, steps: &mut u64) -> bool {
        if !self.plain() {
            return self.walk(text, options, steps);
        }
        Linear::new(&self.nodes, text, options).accepts_at_end(steps)
    }

    /// Whether the pattern matches all of `text` by the memoized walk, the
    /// reference the position-set run is held to.
    pub fn matches_by_walk(&self, text: &[char], options: MatchOptions) -> bool {
        self.walk(text, options, &mut 0)
    }

    /// How many characters `${x#pat}` (`prefix`) or `${x%pat}` cuts from `text`:
    /// the shortest match, or the longest with `longest`; `None` when none matches.
    pub fn cut(
        &self,
        text: &[char],
        prefix: bool,
        longest: bool,
        nocase: bool,
        steps: &mut u64,
    ) -> Option<usize> {
        let options = MatchOptions {
            nocase,
            ..MatchOptions::default()
        };
        if !self.plain() {
            return self.cut_by_walk(text, prefix, longest, options, steps);
        }
        let mut found = None;
        let reversed: Vec<Node>;
        let linear = if prefix {
            Linear::new(&self.nodes, text, options)
        } else {
            reversed = self.nodes.iter().rev().cloned().collect();
            Linear::new(&reversed, text, options)
        };
        let len = text.len();
        let each = |at: usize| {
            found = Some(if prefix { at } else { len.saturating_sub(at) });
            if longest { Scan::Go } else { Scan::Stop }
        };
        if prefix {
            linear.forward(0, steps, each);
        } else {
            linear.backward(steps, each);
        }
        found
    }

    /// The leftmost match that starts at or after `from`, and the longest
    /// from that start, as a character range of `text`.
    pub fn find(
        &self,
        text: &[char],
        from: usize,
        nocase: bool,
        steps: &mut u64,
    ) -> Option<(usize, usize)> {
        let options = MatchOptions {
            nocase,
            ..MatchOptions::default()
        };
        if !self.plain() {
            return self.find_by_walk(text, from, options, steps);
        }
        Linear::new(&self.nodes, text, options).leftmost_longest(from, steps)
    }

    /// Whether the pattern holds no extglob list.
    fn plain(&self) -> bool {
        !self.nodes.iter().any(|node| matches!(node, Node::List(..)))
    }

    fn walk(&self, text: &[char], options: MatchOptions, steps: &mut u64) -> bool {
        let mut matcher = Matcher {
            judge: Judge { text, options },
            frames: 0,
            steps: 0,
            memo: BTreeMap::new(),
        };
        let found = matcher.seq(&self.nodes, 0, 0, text.len(), 0);
        *steps = steps.saturating_add(matcher.steps);
        found
    }

    /// The cut `cut` answers, found by the walk on every candidate piece: the reference.
    pub fn cut_by_walk(
        &self,
        text: &[char],
        prefix: bool,
        longest: bool,
        options: MatchOptions,
        steps: &mut u64,
    ) -> Option<usize> {
        let len = text.len();
        let mut lengths: Vec<usize> = (0..=len).collect();
        if longest {
            lengths.reverse();
        }
        lengths.into_iter().find(|cut| {
            let piece = if prefix {
                text.get(..*cut)
            } else {
                text.get(len.saturating_sub(*cut)..)
            };
            self.walk(piece.unwrap_or_default(), options, steps)
        })
    }

    /// The range `find` answers, found by the walk on every (start, end) pair: the reference.
    pub fn find_by_walk(
        &self,
        text: &[char],
        from: usize,
        options: MatchOptions,
        steps: &mut u64,
    ) -> Option<(usize, usize)> {
        let len = text.len();
        (from..=len).find_map(|start| {
            (start..=len).rev().find_map(|end| {
                let piece = text.get(start..end).unwrap_or_default();
                self.walk(piece, options, steps).then_some((start, end))
            })
        })
    }
}

/// Whether a scan goes on past an accepting position.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Scan {
    Go,
    Stop,
}

/// A run of a plain pattern as a set of positions in its nodes: position `i`
/// waits to match node `i`, and the last position has matched them all.
struct Linear<'a> {
    nodes: &'a [Node],
    judge: Judge<'a>,
}

/// The live positions of a run, each with the earliest start that reached it:
/// a list of the live positions beside a slot per position, so a step visits
/// only what is live.
struct Live {
    list: Vec<usize>,
    start: Vec<Option<usize>>,
}

impl Live {
    fn new(size: usize, steps: &mut u64) -> Live {
        *steps = steps.saturating_add(u64::try_from(size).unwrap_or(u64::MAX));
        Live {
            list: Vec::new(),
            start: vec![None; size],
        }
    }

    fn accepting(&self) -> Option<usize> {
        self.start.last().copied().flatten()
    }

    /// Make `index` live from `start`, and the positions a star there reaches at once.
    fn insert(&mut self, nodes: &[Node], mut index: usize, start: usize, steps: &mut u64) {
        loop {
            *steps = steps.saturating_add(1);
            let Some(cell) = self.start.get_mut(index) else {
                return;
            };
            match cell {
                Some(known) if *known <= start => return,
                Some(known) => *known = start,
                None => {
                    *cell = Some(start);
                    self.list.push(index);
                }
            }
            if nodes.get(index) != Some(&Node::Star) {
                return;
            }
            index = index.saturating_add(1);
        }
    }

    /// Drop every live position whose start is later than `latest`.
    fn keep_until(&mut self, latest: usize, steps: &mut u64) {
        let start = &mut self.start;
        self.list.retain(|index| {
            *steps = steps.saturating_add(1);
            let Some(cell) = start.get_mut(*index) else {
                return false;
            };
            if cell.is_some_and(|known| known > latest) {
                *cell = None;
                return false;
            }
            true
        });
    }

    fn clear(&mut self, steps: &mut u64) {
        for index in self.list.drain(..) {
            *steps = steps.saturating_add(1);
            if let Some(cell) = self.start.get_mut(index) {
                *cell = None;
            }
        }
    }
}

impl<'a> Linear<'a> {
    fn new(nodes: &'a [Node], text: &'a [char], options: MatchOptions) -> Linear<'a> {
        Linear {
            nodes,
            judge: Judge { text, options },
        }
    }

    fn text(&self) -> &'a [char] {
        self.judge.text
    }

    fn size(&self) -> usize {
        self.nodes.len().saturating_add(1)
    }

    /// Whether the pattern matches the whole text: a forward run to its end.
    fn accepts_at_end(&self, steps: &mut u64) -> bool {
        let len = self.text().len();
        let mut last = None;
        self.forward(0, steps, |at| {
            last = Some(at);
            Scan::Go
        });
        last == Some(len)
    }

    /// Run from `start` to the end of the text, calling `accept` at each
    /// position where the pattern has matched `text[start..position]`.
    fn forward(&self, start: usize, steps: &mut u64, mut accept: impl FnMut(usize) -> Scan) {
        let mut live = Live::new(self.size(), steps);
        let mut next = Live::new(self.size(), steps);
        live.insert(self.nodes, 0, 0, steps);
        let mut pos = start;
        loop {
            if live.accepting().is_some() && accept(pos) == Scan::Stop {
                return;
            }
            let Some(&ch) = self.text().get(pos) else {
                return;
            };
            self.advance(&mut live, &mut next, ch, pos, steps);
            if live.list.is_empty() {
                return;
            }
            pos = pos.saturating_add(1);
        }
    }

    /// Run the reversed pattern from the end of the text toward its start,
    /// calling `accept` at each `position` where `text[position..]` matches.
    fn backward(&self, steps: &mut u64, mut accept: impl FnMut(usize) -> Scan) {
        let mut live = Live::new(self.size(), steps);
        let mut next = Live::new(self.size(), steps);
        live.insert(self.nodes, 0, 0, steps);
        let mut pos = self.text().len();
        loop {
            if live.accepting().is_some() && accept(pos) == Scan::Stop {
                return;
            }
            let Some(before) = pos.checked_sub(1) else {
                return;
            };
            let Some(&ch) = self.text().get(before) else {
                return;
            };
            self.advance(&mut live, &mut next, ch, before, steps);
            if live.list.is_empty() {
                return;
            }
            pos = before;
        }
    }

    /// The leftmost-longest match at or after `from`. Each live position keeps
    /// the earliest start that reached it, since a later one has the same future.
    fn leftmost_longest(&self, from: usize, steps: &mut u64) -> Option<(usize, usize)> {
        let mut live = Live::new(self.size(), steps);
        let mut next = Live::new(self.size(), steps);
        let mut best: Option<(usize, usize)> = None;
        let mut pos = from;
        loop {
            if best.is_none() {
                live.insert(self.nodes, 0, pos, steps);
            }
            if let Some(start) = live.accepting()
                && best.is_none_or(|(known, _)| start <= known)
            {
                best = Some((start, pos));
            }
            if let Some((known, _)) = best {
                live.keep_until(known, steps);
            }
            let Some(&ch) = self.text().get(pos) else {
                return best;
            };
            if best.is_some() && live.list.is_empty() {
                return best;
            }
            self.advance(&mut live, &mut next, ch, pos, steps);
            pos = pos.saturating_add(1);
        }
    }

    /// Read `ch` at text position `pos`: `next` takes what survives, and the two swap.
    fn advance(&self, live: &mut Live, next: &mut Live, ch: char, pos: usize, steps: &mut u64) {
        for &index in &live.list {
            *steps = steps.saturating_add(1);
            let Some(start) = live.start.get(index).copied().flatten() else {
                continue;
            };
            if let Some(target) = self.target(index, ch, pos) {
                next.insert(self.nodes, target, start, steps);
            }
        }
        live.clear(steps);
        std::mem::swap(live, next);
    }

    /// Where position `index` goes on reading `ch` at `pos`, if it survives.
    fn target(&self, index: usize, ch: char, pos: usize) -> Option<usize> {
        let next = index.saturating_add(1);
        let judge = &self.judge;
        match self.nodes.get(index)? {
            Node::Char(want) => judge.same(ch, *want).then_some(next),
            Node::Any => judge.wild_ok(ch, pos).then_some(next),
            Node::Class(class) => judge.class_ok(class, ch, pos).then_some(next),
            Node::Star => judge.wild_ok(ch, pos).then_some(index),
            Node::List(..) => None,
        }
    }
}

fn compile_seq(chars: &[PatChar], pos: &mut usize, extglob: bool, in_list: bool) -> Vec<Node> {
    let mut nodes = Vec::new();
    while let Some(&(ch, quoted)) = chars.get(*pos) {
        if quoted {
            nodes.push(Node::Char(ch));
            *pos = pos.saturating_add(1);
            continue;
        }
        if in_list && (ch == '|' || ch == ')') {
            break;
        }
        let next_open = matches!(chars.get(pos.saturating_add(1)), Some(('(', false)));
        if extglob && next_open && matches!(ch, '?' | '*' | '+' | '@' | '!') {
            let save = *pos;
            *pos = pos.saturating_add(2);
            let mut alternatives = Vec::new();
            let mut closed = false;
            loop {
                let alt = compile_seq(chars, pos, extglob, true);
                alternatives.push(alt);
                match chars.get(*pos) {
                    Some(('|', false)) => *pos = pos.saturating_add(1),
                    Some((')', false)) => {
                        *pos = pos.saturating_add(1);
                        closed = true;
                        break;
                    }
                    _ => break,
                }
            }
            if closed {
                nodes.push(Node::List(ch, alternatives));
                continue;
            }
            *pos = save;
        }
        match ch {
            '*' => {
                if nodes.last() != Some(&Node::Star) {
                    nodes.push(Node::Star);
                }
                *pos = pos.saturating_add(1);
            }
            '?' => {
                nodes.push(Node::Any);
                *pos = pos.saturating_add(1);
            }
            '[' => match bracket_end(chars, *pos) {
                Some(end) => {
                    nodes.push(Node::Class(compile_class(
                        chars.get(pos.saturating_add(1)..end).unwrap_or_default(),
                    )));
                    *pos = end.saturating_add(1);
                }
                None => {
                    nodes.push(Node::Char('['));
                    *pos = pos.saturating_add(1);
                }
            },
            '\\' => {
                // An unquoted backslash in a pattern quotes the next character.
                *pos = pos.saturating_add(1);
                match chars.get(*pos) {
                    Some(&(next, _)) => {
                        nodes.push(Node::Char(next));
                        *pos = pos.saturating_add(1);
                    }
                    None => nodes.push(Node::Char('\\')),
                }
            }
            _ => {
                nodes.push(Node::Char(ch));
                *pos = pos.saturating_add(1);
            }
        }
    }
    nodes
}

fn compile_class(body: &[PatChar]) -> Class {
    let mut index = 0;
    let mut negated = false;
    if matches!(body.first(), Some(('!' | '^', false))) {
        negated = true;
        index = 1;
    }
    let mut items = Vec::new();
    let mut first = true;
    while let Some(&(ch, quoted)) = body.get(index) {
        if ch == '['
            && !quoted
            && matches!(
                body.get(index.saturating_add(1)),
                Some((':' | '=' | '.', false))
            )
        {
            let delim = body.get(index.saturating_add(1)).map_or(':', |c| c.0);
            let start = index.saturating_add(2);
            let mut probe = start;
            while let Some((c, _)) = body.get(probe) {
                if *c == delim && matches!(body.get(probe.saturating_add(1)), Some((']', _))) {
                    break;
                }
                probe = probe.saturating_add(1);
            }
            let name: String = body
                .get(start..probe)
                .unwrap_or_default()
                .iter()
                .map(|(c, _)| *c)
                .collect();
            match delim {
                ':' => items.push(ClassItem::Named(name)),
                _ => {
                    for c in name.chars() {
                        items.push(ClassItem::Char(c));
                    }
                }
            }
            index = probe.saturating_add(2);
            first = false;
            continue;
        }
        let mut current = ch;
        if ch == '\\'
            && !quoted
            && let Some(&(next, _)) = body.get(index.saturating_add(1))
        {
            current = next;
            index = index.saturating_add(1);
        }
        let dash = body.get(index.saturating_add(1));
        let after = body.get(index.saturating_add(2));
        if !first || ch != ']' || quoted {
            // fall through: a `]` first is a literal member
        }
        if matches!(dash, Some(('-', false)))
            && let Some(&(end, _)) = after
        {
            items.push(ClassItem::Range(current, end));
            index = index.saturating_add(3);
            first = false;
            continue;
        }
        items.push(ClassItem::Char(current));
        index = index.saturating_add(1);
        first = false;
    }
    Class { negated, items }
}

/// Frames one match may stack. A pattern recurses only at a star or a list,
/// so this bounds the stars in a pattern, never the length of the text.
const MATCH_DEPTH: u32 = 2_000;

/// The rules one text character is judged by, shared by the walk and the run.
struct Judge<'a> {
    text: &'a [char],
    options: MatchOptions,
}

struct Matcher<'a> {
    judge: Judge<'a>,
    frames: u32,
    /// Nodes tried, one per node at one text position.
    steps: u64,
    /// Whether node `n` of sequence `seq` matches from `pos` to `end`.
    memo: BTreeMap<(usize, usize, usize, usize), bool>,
}

impl Matcher<'_> {
    /// Whether `nodes` match `text[pos..end]` exactly. `id` names the sequence for the memo.
    fn seq(&mut self, nodes: &[Node], id: usize, pos: usize, end: usize, depth: u32) -> bool {
        self.at(nodes, id, 0, pos, end, depth)
    }

    fn at(
        &mut self,
        nodes: &[Node],
        id: usize,
        index: usize,
        pos: usize,
        end: usize,
        depth: u32,
    ) -> bool {
        self.steps = self.steps.saturating_add(1);
        if depth > 64 || self.frames > MATCH_DEPTH {
            return false;
        }
        // Single-character nodes are matched in a loop, so text length never deepens the stack.
        let mut index = index;
        let mut pos = pos;
        while let Some(node) = nodes.get(index) {
            self.steps = self.steps.saturating_add(1);
            let ok = match node {
                Node::Char(ch) => {
                    pos < end
                        && self
                            .judge
                            .text
                            .get(pos)
                            .is_some_and(|c| self.judge.same(*c, *ch))
                }
                Node::Any => {
                    pos < end
                        && self
                            .judge
                            .text
                            .get(pos)
                            .is_some_and(|c| self.judge.wild_ok(*c, pos))
                }
                Node::Class(class) => {
                    pos < end
                        && self.judge.text.get(pos).is_some_and(|c| {
                            self.judge.class_matches(class, *c)
                                && !(self.judge.options.path && *c == '/')
                        })
                        && !(self.judge.options.path
                            && self.judge.leading(pos)
                            && self.judge.text.get(pos) == Some(&'.')
                            && !self.judge.options.dotglob)
                }
                _ => break,
            };
            if !ok {
                return false;
            }
            index = index.saturating_add(1);
            pos = pos.saturating_add(1);
        }
        let Some(node) = nodes.get(index) else {
            return pos == end;
        };
        self.frames = self.frames.saturating_add(1);
        let result = self.at_wild(nodes, id, index, node, pos, end, depth);
        self.frames = self.frames.saturating_sub(1);
        result
    }

    #[allow(clippy::too_many_arguments)]
    fn at_wild(
        &mut self,
        nodes: &[Node],
        id: usize,
        index: usize,
        node: &Node,
        pos: usize,
        end: usize,
        depth: u32,
    ) -> bool {
        // A sequence is named by its address, which is unique while the pattern lives.
        let key = (nodes.as_ptr() as usize, index, pos, end);
        if let Some(known) = self.memo.get(&key) {
            return *known;
        }
        let next = index.saturating_add(1);
        let result = match node {
            Node::Char(ch) => {
                pos < end
                    && self
                        .judge
                        .text
                        .get(pos)
                        .is_some_and(|c| self.judge.same(*c, *ch))
                    && {
                        if self.judge.options.path
                            && *ch == '.'
                            && self.judge.leading(pos)
                            && !self.judge.options.dotglob
                        {
                            // A literal dot matches a leading dot.
                        }
                        self.at(nodes, id, next, pos.saturating_add(1), end, depth)
                    }
            }
            Node::Any => {
                pos < end
                    && self
                        .judge
                        .text
                        .get(pos)
                        .is_some_and(|c| self.judge.wild_ok(*c, pos))
                    && self.at(nodes, id, next, pos.saturating_add(1), end, depth)
            }
            Node::Class(class) => {
                pos < end
                    && self.judge.text.get(pos).is_some_and(|c| {
                        self.judge.class_matches(class, *c)
                            && !(self.judge.options.path && *c == '/')
                    })
                    && !(self.judge.options.path
                        && self.judge.leading(pos)
                        && self.judge.text.get(pos) == Some(&'.')
                        && !self.judge.options.dotglob)
                    && self.at(nodes, id, next, pos.saturating_add(1), end, depth)
            }
            Node::Star => {
                let mut found = false;
                let mut probe = pos;
                loop {
                    self.steps = self.steps.saturating_add(1);
                    if self.at(nodes, id, next, probe, end, depth) {
                        found = true;
                        break;
                    }
                    if probe >= end {
                        break;
                    }
                    match self.judge.text.get(probe) {
                        Some(c) if self.judge.wild_ok(*c, probe) => probe = probe.saturating_add(1),
                        _ => break,
                    }
                }
                found
            }
            Node::List(op, alternatives) => {
                self.list(nodes, id, index, *op, alternatives, pos, end, depth)
            }
        };
        self.memo.insert(key, result);
        result
    }

    #[allow(clippy::too_many_arguments)]
    fn list(
        &mut self,
        nodes: &[Node],
        id: usize,
        index: usize,
        op: char,
        alternatives: &[Vec<Node>],
        pos: usize,
        end: usize,
        depth: u32,
    ) -> bool {
        let next = index.saturating_add(1);
        let depth = depth.saturating_add(1);
        let base = id
            .saturating_mul(131)
            .saturating_add(index.saturating_add(1).saturating_mul(7919));
        let one = |this: &mut Self, from: usize, to: usize| -> bool {
            alternatives.iter().enumerate().any(|(alt_index, alt)| {
                let alt_id = base.saturating_add(alt_index.saturating_add(1));
                this.seq(alt, alt_id, from, to, depth)
            })
        };
        match op {
            '@' | '?' => {
                if op == '?' && self.at(nodes, id, next, pos, end, depth) {
                    return true;
                }
                (pos..=end).any(|k| one(self, pos, k) && self.at(nodes, id, next, k, end, depth))
            }
            '*' | '+' => {
                // Positions reachable after one or more repetitions.
                let mut reach = vec![false; end.saturating_sub(pos).saturating_add(1)];
                let mut frontier = vec![pos];
                while let Some(from) = frontier.pop() {
                    for k in from..=end {
                        if k == from {
                            if !one(self, from, k) {
                                continue;
                            }
                        } else if !one(self, from, k) {
                            continue;
                        }
                        if let Some(seen) = reach.get_mut(k.saturating_sub(pos))
                            && !*seen
                        {
                            *seen = true;
                            if k != from {
                                frontier.push(k);
                            }
                        }
                    }
                }
                if op == '*'
                    && let Some(first) = reach.first_mut()
                {
                    *first = true;
                }
                (pos..=end).any(|k| {
                    reach.get(k.saturating_sub(pos)).copied().unwrap_or(false)
                        && self.at(nodes, id, next, k, end, depth)
                })
            }
            '!' => (pos..=end).any(|k| {
                !one(self, pos, k)
                    && !(self.judge.options.path
                        && self.judge.leading(pos)
                        && self.judge.text.get(pos) == Some(&'.')
                        && !self.judge.options.dotglob
                        && k > pos)
                    && self.at(nodes, id, next, k, end, depth)
            }),
            _ => false,
        }
    }
}

impl Judge<'_> {
    /// Whether a bracket expression takes `ch` at `pos`.
    fn class_ok(&self, class: &Class, ch: char, pos: usize) -> bool {
        self.class_matches(class, ch)
            && !(self.options.path && ch == '/')
            && !(self.options.path && self.leading(pos) && ch == '.' && !self.options.dotglob)
    }

    fn leading(&self, pos: usize) -> bool {
        pos == 0
            || (self.options.path
                && pos.checked_sub(1).and_then(|p| self.text.get(p)) == Some(&'/'))
    }

    /// Whether `*` or `?` may match `ch` at `pos`.
    fn wild_ok(&self, ch: char, pos: usize) -> bool {
        if self.options.path {
            if ch == '/' {
                return false;
            }
            if ch == '.' && self.leading(pos) && !self.options.dotglob {
                return false;
            }
        }
        true
    }

    fn same(&self, a: char, b: char) -> bool {
        if self.options.nocase {
            a.to_lowercase().eq(b.to_lowercase())
        } else {
            a == b
        }
    }

    fn class_matches(&self, class: &Class, ch: char) -> bool {
        let found = class.items.iter().any(|item| match item {
            ClassItem::Char(c) => self.same(*c, ch),
            ClassItem::Range(low, high) => {
                (*low <= ch && ch <= *high)
                    || (self.options.nocase && {
                        let lower = ch.to_lowercase().next().unwrap_or(ch);
                        let upper = ch.to_uppercase().next().unwrap_or(ch);
                        (*low <= lower && lower <= *high) || (*low <= upper && upper <= *high)
                    })
            }
            ClassItem::Named(name) => named_class(name, ch),
        });
        found != class.negated
    }
}

/// Whether `ch` belongs to the POSIX character class `name`.
pub fn named_class(name: &str, ch: char) -> bool {
    match name {
        "alpha" => ch.is_alphabetic(),
        "digit" => ch.is_ascii_digit(),
        "alnum" => ch.is_alphanumeric(),
        "upper" => ch.is_uppercase(),
        "lower" => ch.is_lowercase(),
        "space" => matches!(ch, ' ' | '\t' | '\n' | '\r' | '\u{b}' | '\u{c}'),
        "blank" => matches!(ch, ' ' | '\t'),
        "punct" => ch.is_ascii_punctuation(),
        "print" => !ch.is_control(),
        "graph" => !ch.is_control() && !ch.is_whitespace(),
        "cntrl" => ch.is_control(),
        "xdigit" => ch.is_ascii_hexdigit(),
        "word" => ch.is_alphanumeric() || ch == '_',
        _ => false,
    }
}
