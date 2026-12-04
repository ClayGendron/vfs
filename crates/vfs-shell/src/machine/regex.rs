//! POSIX extended regular expressions, for `[[ s =~ re ]]`, `grep` and `sed`.
//! The match is the leftmost one, and the longest from that start, as POSIX
//! asks. An expression compiles to a program of instructions, and the search
//! runs it as a list of live threads stepped once per text character, so a
//! search costs at most the program's size times the text's length in steps
//! and stacks nothing per character. Among the paths that reach the longest
//! end, the groups are those of the first path in the order a backtracking
//! walk tries them: greedy repetition, alternatives left to right.
//!
//! The run is used only where it is cheap: the expression's tree is at most
//! `TREE_DEPTH` deep, its program builds within `PROGRAM_LIMIT`, it needs at
//! most `REGISTER_LIMIT` repetition registers, and the search finishes within
//! `RUN_BUDGET` steps. Anything else is served by the backtracking walk, the
//! reference the run is compared with, exactly as before: under its own step
//! budget and frame limit.

use std::cell::RefCell;
use std::collections::BTreeMap;
use std::sync::atomic::{AtomicU64, Ordering};

use super::pattern::named_class;

/// Steps one match may take before it settles for what it has found.
pub const STEP_BUDGET: u64 = 2_000_000;
/// Nesting a regular expression may have.
const DEPTH: u32 = 100;
/// Frames one search may stack: each matched character of a repetition takes
/// one, so a match longer than this ends the search instead of the stack.
const SEARCH_DEPTH: u32 = 4_000;
/// Instructions a compiled program may hold; `(a{255}){255}` holds 65,027.
/// Building stops at this many instructions or calls, before it allocates more.
const PROGRAM_LIMIT: usize = 100_000;
/// Levels of the expression's tree the builder may descend; stacked quantifiers
/// each add one, and a deeper tree goes to the walk without being compiled.
const TREE_DEPTH: usize = 256;
/// Repetitions whose body can match nothing, each needing a register in every thread.
const REGISTER_LIMIT: usize = 8;
/// Saved positions, plus two per thread, the live threads of a run may hold
/// before the search is handed to the walk: at most 16 MiB in WebAssembly.
const LIVE_LIMIT: usize = 2_000_000;
/// Steps one run may take before the search is handed to the walk; a step
/// costs 52 to 127 fuel in WebAssembly, so a run spends at most about a
/// thirty-first of a line's fuel.
pub const RUN_BUDGET: u64 = 5_000_000;

#[derive(Clone, Debug)]
enum Re {
    Empty,
    Char(char),
    Any,
    Class(bool, Vec<Item>),
    Start,
    End,
    WordBoundary(bool),
    WordEdge(bool),
    Group(Box<Re>, usize),
    Concat(Vec<Re>),
    Alt(Vec<Re>),
    Repeat(Box<Re>, u32, Option<u32>),
}

#[derive(Clone, Debug)]
enum Item {
    Char(char),
    Range(char, char),
    Named(String),
}

pub struct Regex {
    re: Re,
    groups: usize,
    nocase: bool,
    program: Option<Program>,
    build_work: usize,
    /// The run's marks, kept between searches so a search sets up nothing in
    /// the program's size; the shell runs one search at a time.
    scratch: RefCell<Scratch>,
}

/// The marks of a compiled program and the generation the last list used:
/// every list takes a generation of its own, so a mark of an earlier search,
/// or of one handed to the walk, never equals the current one.
struct Scratch {
    marks: Marks,
    generation: u64,
}

impl Regex {
    /// How many groups the expression has, not counting the whole match.
    pub fn groups(&self) -> usize {
        self.groups
    }
}

/// The groups of a match: each a character range of the text, if it took part.
pub type Captures = Vec<Option<(usize, usize)>>;

impl Regex {
    pub fn new(pattern: &str, nocase: bool) -> Result<Regex, String> {
        let chars: Vec<char> = pattern.chars().collect();
        let mut parser = Parser {
            chars: &chars,
            pos: 0,
            groups: 0,
            depth: 0,
        };
        let re = parser.alternation()?;
        if parser.pos < chars.len() {
            return Err("unmatched ( or \\(".to_owned());
        }
        let (program, build_work) = Program::compile(&re, parser.groups);
        let size = program.as_ref().map_or(0, |program| program.insts.len());
        let scratch = RefCell::new(Scratch {
            marks: vec![(0, Vec::new()); size],
            generation: 0,
        });
        Ok(Regex {
            re,
            groups: parser.groups,
            nocase,
            program,
            build_work,
            scratch,
        })
    }

    /// The first match: the whole match and each group, as character ranges.
    pub fn find(&self, text: &str) -> Result<Option<(Vec<char>, Captures)>, Spent> {
        let chars: Vec<char> = text.chars().collect();
        Ok(self.find_at(&chars, 0)?.map(|captures| (chars, captures)))
    }

    /// The first match that starts at or after `from`, in `chars`: group 0 is the whole match.
    /// A search that spends its budget is `Spent`, never a false "no match".
    pub fn find_at(&self, chars: &[char], from: usize) -> Result<Option<Captures>, Spent> {
        let mut steps = 0u64;
        self.find_at_counted(chars, from, &mut steps)
    }

    /// `find_at`, adding the steps it takes to `steps`.
    pub fn find_at_counted(
        &self,
        chars: &[char],
        from: usize,
        steps: &mut u64,
    ) -> Result<Option<Captures>, Spent> {
        self.find_at_limited(chars, from, steps, RunLimits::default())
    }

    /// `find_at_counted` with the run's limits given, so a test can reach the
    /// hand-over to the walk with small ones; callers use the defaults.
    pub fn find_at_limited(
        &self,
        chars: &[char],
        from: usize,
        steps: &mut u64,
        limits: RunLimits,
    ) -> Result<Option<Captures>, Spent> {
        let before = *steps;
        let ran = match &self.program {
            Some(program) => self.run(program, chars, from, steps, limits),
            None => None,
        };
        let found = match ran {
            Some(answer) => Ok(answer),
            None => self.find_at_by_walk(chars, from, steps),
        };
        WORK.fetch_add(steps.saturating_sub(before), Ordering::Relaxed);
        found
    }

    /// Whether the run serves this expression, or only the walk does.
    pub fn is_compiled(&self) -> bool {
        self.program.is_some()
    }

    /// The instructions and calls the builder took for this expression.
    pub fn build_work(&self) -> usize {
        self.build_work
    }

    /// The backtracking walk, kept as the reference the run is compared with.
    pub fn find_at_by_walk(
        &self,
        chars: &[char],
        from: usize,
        counted: &mut u64,
    ) -> Result<Option<Captures>, Spent> {
        let found = self.walk_from(chars, from);
        *counted = counted.saturating_add(found.1);
        found.0
    }

    fn walk_from(&self, chars: &[char], from: usize) -> (Result<Option<Captures>, Spent>, u64) {
        let mut steps = 0u64;
        for start in from..=chars.len() {
            let mut search = Search {
                text: chars,
                nocase: self.nocase,
                steps,
                depth: 0,
                best: None,
            };
            let mut caps = vec![None; self.groups.saturating_add(1)];
            search.walk(&self.re, start, &Cont::Done, &mut caps);
            steps = search.steps;
            if let Some((end, mut caps)) = search.best {
                if let Some(first) = caps.first_mut() {
                    *first = Some((start, end));
                }
                return (Ok(Some(caps)), steps);
            }
            if steps > STEP_BUDGET {
                return (Err(Spent), steps);
            }
        }
        (Ok(None), steps)
    }
}

/// The limits one run keeps before it hands its search to the walk.
#[derive(Clone, Copy, Debug)]
pub struct RunLimits {
    /// Steps the run may take.
    pub steps: u64,
    /// Saved positions, plus two per thread, the live threads may hold.
    pub live: usize,
}

impl Default for RunLimits {
    fn default() -> RunLimits {
        RunLimits {
            steps: RUN_BUDGET,
            live: LIVE_LIMIT,
        }
    }
}

/// Every step the matcher has taken in this process, for laws that run a whole line.
static WORK: AtomicU64 = AtomicU64::new(0);

/// The steps counted in `WORK` so far.
pub fn work_done() -> u64 {
    WORK.load(Ordering::Relaxed)
}

// ---------------------------------------------------------------------------
// The program and its run
// ---------------------------------------------------------------------------

/// A zero-width test at a position.
#[derive(Clone, Copy, Debug)]
enum Test {
    Start,
    End,
    Boundary(bool),
    Edge(bool),
}

/// One instruction: the first three take a character, the rest take none.
#[derive(Clone, Debug)]
enum Inst {
    Char(char),
    Any,
    Class(bool, Vec<Item>),
    Test(Test),
    Save(usize),
    /// Keep the position where an iteration starts, in a slot past the groups.
    Mark(usize),
    /// End an iteration: a thread whose iteration took nothing ends here.
    Check(usize),
    Split(usize, usize),
    Jump(usize),
    Match,
}

/// An expression as instructions; `slots` is two per group, the whole match
/// first, then one per repetition from `groups_end` on.
#[derive(Debug)]
struct Program {
    insts: Vec<Inst>,
    slots: usize,
    groups_end: usize,
}

/// Per instruction, the generation it was last reached in and the sets of
/// iterations begun at this position that reached it there, one bit a register.
type Marks = Vec<(u64, Vec<u64>)>;

/// A thread: the instruction it waits at and the positions its groups saved.
type Thread = (usize, Vec<Option<usize>>);

impl Program {
    /// The program of `re` and the builder's work, or `None` with the work
    /// done before it stopped, when `re` is past a limit the run keeps.
    fn compile(re: &Re, groups: usize) -> (Option<Program>, usize) {
        if !within_depth(re, TREE_DEPTH) {
            return (None, 0);
        }
        let groups_end = groups.saturating_add(1).saturating_mul(2);
        let mut builder = Builder {
            insts: Vec::new(),
            over: false,
            work: 0,
            groups_end,
            registers: BTreeMap::new(),
        };
        builder.emit(re);
        builder.push(Inst::Match);
        let count = builder.register_count();
        let work = builder.work;
        if builder.over || count > REGISTER_LIMIT {
            return (None, work);
        }
        let program = Program {
            insts: builder.insts,
            slots: groups_end.saturating_add(count),
            groups_end,
        };
        (Some(program), work)
    }
}

struct Builder {
    insts: Vec<Inst>,
    over: bool,
    /// Instructions pushed and calls made, held under `PROGRAM_LIMIT` twice over.
    work: usize,
    groups_end: usize,
    /// Per repetition node, by address: its register, if its body can match nothing.
    registers: BTreeMap<usize, Option<usize>>,
}

impl Builder {
    fn spend(&mut self) -> bool {
        self.work = self.work.saturating_add(1);
        if self.work > PROGRAM_LIMIT.saturating_mul(2) || self.insts.len() >= PROGRAM_LIMIT {
            self.over = true;
        }
        !self.over
    }

    fn push(&mut self, inst: Inst) -> usize {
        let at = self.insts.len();
        if self.spend() {
            self.insts.push(inst);
        }
        at
    }

    fn register_count(&self) -> usize {
        self.registers.values().flatten().count()
    }

    /// The register of a repetition, shared by its copies, since they run in turn.
    fn register(&mut self, node: &Re, inner: &Re) -> Option<usize> {
        let address = std::ptr::from_ref(node).addr();
        if let Some(known) = self.registers.get(&address) {
            return *known;
        }
        let register =
            nullable(inner).then(|| self.groups_end.saturating_add(self.register_count()));
        self.registers.insert(address, register);
        register
    }

    fn here(&self) -> usize {
        self.insts.len()
    }

    fn patch(&mut self, at: usize, inst: Inst) {
        if let Some(slot) = self.insts.get_mut(at) {
            *slot = inst;
        }
    }

    /// A split tries its first target before its second, as the walk does.
    fn emit(&mut self, re: &Re) {
        if !self.spend() {
            return;
        }
        match re {
            Re::Empty => {}
            Re::Char(ch) => {
                self.push(Inst::Char(*ch));
            }
            Re::Any => {
                self.push(Inst::Any);
            }
            Re::Class(negated, items) => {
                self.push(Inst::Class(*negated, items.clone()));
            }
            Re::Start => {
                self.push(Inst::Test(Test::Start));
            }
            Re::End => {
                self.push(Inst::Test(Test::End));
            }
            Re::WordBoundary(want) => {
                self.push(Inst::Test(Test::Boundary(*want)));
            }
            Re::WordEdge(start) => {
                self.push(Inst::Test(Test::Edge(*start)));
            }
            Re::Group(inner, index) => {
                let open = index.saturating_mul(2);
                self.push(Inst::Save(open));
                self.emit(inner);
                self.push(Inst::Save(open.saturating_add(1)));
            }
            Re::Concat(items) => items.iter().for_each(|item| self.emit(item)),
            Re::Alt(alternatives) => {
                let mut jumps = Vec::new();
                let mut rest = alternatives.iter().peekable();
                while let Some(alternative) = rest.next() {
                    if rest.peek().is_none() {
                        self.emit(alternative);
                        break;
                    }
                    let split = self.push(Inst::Split(0, 0));
                    self.emit(alternative);
                    jumps.push(self.push(Inst::Jump(0)));
                    let next = self.here();
                    self.patch(split, Inst::Split(split.saturating_add(1), next));
                }
                let end = self.here();
                for jump in jumps {
                    self.patch(jump, Inst::Jump(end));
                }
            }
            Re::Repeat(inner, min, max) => {
                // As in the walk, an iteration from the min-th on that takes nothing fails.
                let register = self.register(re, inner);
                for done in 1..=*min {
                    if self.over {
                        return;
                    }
                    self.iteration(inner, register.filter(|_| done == *min));
                }
                match max {
                    None => {
                        let head = self.push(Inst::Split(0, 0));
                        self.iteration(inner, register);
                        self.push(Inst::Jump(head));
                        let exit = self.here();
                        self.patch(head, Inst::Split(head.saturating_add(1), exit));
                    }
                    Some(max) => {
                        let mut splits = Vec::new();
                        for _ in *min..*max {
                            if self.over {
                                return;
                            }
                            splits.push(self.push(Inst::Split(0, 0)));
                            self.iteration(inner, register);
                        }
                        let exit = self.here();
                        for split in splits {
                            self.patch(split, Inst::Split(split.saturating_add(1), exit));
                        }
                    }
                }
            }
        }
    }
}

impl Builder {
    /// One iteration; with a register, one that takes nothing fails at its end.
    fn iteration(&mut self, inner: &Re, register: Option<usize>) {
        if let Some(register) = register {
            self.push(Inst::Mark(register));
        }
        self.emit(inner);
        if let Some(register) = register {
            self.push(Inst::Check(register));
        }
    }
}

/// Whether `re`'s tree is at most `limit` levels deep, by an explicit stack.
fn within_depth(re: &Re, limit: usize) -> bool {
    let mut stack = vec![(re, 1usize)];
    while let Some((node, depth)) = stack.pop() {
        if depth > limit {
            return false;
        }
        let below = depth.saturating_add(1);
        match node {
            Re::Group(inner, _) | Re::Repeat(inner, _, _) => stack.push((inner, below)),
            Re::Concat(items) | Re::Alt(items) => {
                stack.extend(items.iter().map(|item| (item, below)))
            }
            _ => {}
        }
    }
    true
}

/// Whether `re` can match without taking a character; called only on a tree
/// `within_depth`, so its recursion is bounded by `TREE_DEPTH`.
fn nullable(re: &Re) -> bool {
    match re {
        Re::Char(_) | Re::Any | Re::Class(..) => false,
        Re::Empty | Re::Start | Re::End | Re::WordBoundary(_) | Re::WordEdge(_) => true,
        Re::Group(inner, _) => nullable(inner),
        Re::Concat(items) => items.iter().all(nullable),
        Re::Alt(items) => items.iter().any(nullable),
        Re::Repeat(inner, min, _) => *min == 0 || nullable(inner),
    }
}

impl Regex {
    /// The leftmost-longest match from `from`, by one pass of live threads.
    ///
    /// The thread list is kept in priority order, and a list holds each
    /// instruction once for each set of iterations begun at this position: a
    /// later arrival with the same instruction and set has the same future as
    /// the earlier one, so dropping it loses no match and changes no group of
    /// the first path. New starts join the list last, so earlier starts come
    /// first, and a start later than a match found is dropped. A step is
    /// counted per mark set up, per closure visit, per register scanned, per
    /// key compared, per thread visited and per saved position copied. A run
    /// past `RUN_BUDGET` steps answers `None`, and the walk then answers.
    fn run(
        &self,
        program: &Program,
        chars: &[char],
        from: usize,
        steps: &mut u64,
        limits: RunLimits,
    ) -> Option<Option<Captures>> {
        let limit = steps.saturating_add(limits.steps);
        let live = limits.live;
        let Ok(mut scratch) = self.scratch.try_borrow_mut() else {
            return None;
        };
        let Scratch { marks, generation } = &mut *scratch;
        *generation = generation.saturating_add(1);
        let mut current: Vec<Thread> = Vec::new();
        let mut stack: Vec<Thread> = Vec::new();
        // The start, end and saved positions of the best match so far.
        let mut best: Option<(usize, usize, Vec<Option<usize>>)> = None;
        let mut pos = from;
        loop {
            if best.is_none() && pos <= chars.len() {
                let mut slots = vec![None; program.slots];
                count(steps, program.slots);
                if let Some(first) = slots.first_mut() {
                    *first = Some(pos);
                }
                let seed = (0, slots);
                let finished = self.close(
                    program,
                    chars,
                    pos,
                    seed,
                    (*generation, limit, live),
                    marks,
                    &mut current,
                    &mut stack,
                    steps,
                );
                if !finished {
                    return None;
                }
            }
            if current.is_empty() && (best.is_some() || pos >= chars.len()) {
                break;
            }
            if *steps > limit || too_many(program, current.len(), live) {
                return None;
            }
            *generation = generation.saturating_add(1);
            let mut next: Vec<Thread> = Vec::new();
            let ch = chars.get(pos).copied();
            for (pc, slots) in current.drain(..) {
                count(steps, 1);
                if *steps > limit || too_many(program, next.len(), live) {
                    return None;
                }
                let start = slots.first().copied().flatten().unwrap_or(pos);
                if best.as_ref().is_some_and(|(known, _, _)| start > *known) {
                    continue;
                }
                match program.insts.get(pc) {
                    Some(Inst::Match) => {
                        let better = best.as_ref().is_none_or(|(known, end, _)| {
                            start < *known || (start == *known && pos > *end)
                        });
                        if better {
                            best = Some((start, pos, slots));
                        }
                    }
                    Some(inst) if ch.is_some_and(|c| self.takes(inst, c)) => {
                        let thread = (pc.saturating_add(1), slots);
                        let after = pos.saturating_add(1);
                        let finished = self.close(
                            program,
                            chars,
                            after,
                            thread,
                            (*generation, limit, live),
                            marks,
                            &mut next,
                            &mut stack,
                            steps,
                        );
                        if !finished {
                            return None;
                        }
                    }
                    _ => {}
                }
            }
            current = next;
            if pos >= chars.len() || *steps > limit || too_many(program, current.len(), live) {
                break;
            }
            pos = pos.saturating_add(1);
        }
        if *steps > limit || too_many(program, current.len(), live) {
            return None;
        }
        let Some((start, end, slots)) = best else {
            return Some(None);
        };
        let mut caps: Captures = vec![Some((start, end))];
        for group in 1..=self.groups {
            let open = slots.get(group.saturating_mul(2)).copied().flatten();
            let close = slots
                .get(group.saturating_mul(2).saturating_add(1))
                .copied()
                .flatten();
            caps.push(open.zip(close));
        }
        Some(Some(caps))
    }

    /// Follow the instructions that take no character from `thread` at `at`,
    /// adding each thread that waits on a character, or on the match, to `list`.
    /// Two threads at one instruction share a future when the same iterations
    /// began at `at` in both, so that set is part of what a mark remembers.
    /// Past a limit it stops and answers false, and the run then answers
    /// nothing, so the walk answers: no branch is dropped silently.
    #[allow(clippy::too_many_arguments)]
    fn close(
        &self,
        program: &Program,
        chars: &[char],
        at: usize,
        thread: Thread,
        (generation, limit, live): (u64, u64, usize),
        marks: &mut Marks,
        list: &mut Vec<Thread>,
        stack: &mut Vec<Thread>,
        steps: &mut u64,
    ) -> bool {
        stack.push(thread);
        while let Some((pc, mut slots)) = stack.pop() {
            count(steps, 1);
            if *steps > limit || too_many(program, list.len().saturating_add(stack.len()), live) {
                stack.clear();
                return false;
            }
            let Some((seen, keys)) = marks.get_mut(pc) else {
                stack.clear();
                return false;
            };
            if *seen != generation {
                *seen = generation;
                keys.clear();
            }
            let registers = slots.get(program.groups_end..).unwrap_or_default();
            count(steps, registers.len().saturating_add(keys.len()));
            let key = registers
                .iter()
                .enumerate()
                .filter(|(_, begun)| **begun == Some(at))
                .fold(0u64, |key, (index, _)| {
                    key | 1u64
                        .checked_shl(u32::try_from(index).unwrap_or(u32::MAX))
                        .unwrap_or(0)
                });
            if keys.contains(&key) {
                continue;
            }
            keys.push(key);
            match program.insts.get(pc) {
                Some(Inst::Jump(to)) => stack.push((*to, slots)),
                Some(Inst::Split(first, second)) => {
                    count(steps, slots.len());
                    stack.push((*second, slots.clone()));
                    stack.push((*first, slots));
                }
                Some(Inst::Save(slot)) => {
                    if let Some(saved) = slots.get_mut(*slot) {
                        *saved = Some(at);
                    }
                    stack.push((pc.saturating_add(1), slots));
                }
                Some(Inst::Mark(slot)) => {
                    if let Some(saved) = slots.get_mut(*slot) {
                        *saved = Some(at);
                    }
                    stack.push((pc.saturating_add(1), slots));
                }
                Some(Inst::Check(slot)) => {
                    if let Some(begun) = slots.get_mut(*slot)
                        && *begun != Some(at)
                    {
                        *begun = None;
                        stack.push((pc.saturating_add(1), slots));
                    }
                }
                Some(Inst::Test(test)) => {
                    if holds(*test, chars, at) {
                        stack.push((pc.saturating_add(1), slots));
                    }
                }
                Some(_) => list.push((pc, slots)),
                None => {
                    stack.clear();
                    return false;
                }
            }
        }
        true
    }

    fn takes(&self, inst: &Inst, ch: char) -> bool {
        match inst {
            Inst::Char(want) => same(self.nocase, ch, *want),
            Inst::Any => true,
            Inst::Class(negated, items) => class(self.nocase, items, ch) != *negated,
            _ => false,
        }
    }
}

/// Whether `threads` live threads pass `live` with the program's saved positions.
fn too_many(program: &Program, threads: usize, live: usize) -> bool {
    threads.saturating_mul(program.slots.saturating_add(2)) > live
}

fn count(steps: &mut u64, n: usize) {
    *steps = steps.saturating_add(u64::try_from(n).unwrap_or(u64::MAX));
}

fn holds(test: Test, chars: &[char], at: usize) -> bool {
    let before = at
        .checked_sub(1)
        .and_then(|p| chars.get(p))
        .is_some_and(|c| is_word(*c));
    let after = chars.get(at).is_some_and(|c| is_word(*c));
    match test {
        Test::Start => at == 0,
        Test::End => at == chars.len(),
        Test::Boundary(want) => (before != after) == want,
        Test::Edge(true) => !before && after,
        Test::Edge(false) => before && !after,
    }
}

fn same(nocase: bool, a: char, b: char) -> bool {
    if nocase {
        a.to_lowercase().eq(b.to_lowercase())
    } else {
        a == b
    }
}

fn class(nocase: bool, items: &[Item], ch: char) -> bool {
    items.iter().any(|item| match item {
        Item::Char(c) => same(nocase, *c, ch),
        Item::Range(low, high) => *low <= ch && ch <= *high,
        Item::Named(name) => named_class(name, ch),
    })
}

/// A search that ran out of steps or depth before it could answer.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Spent;

struct Parser<'a> {
    chars: &'a [char],
    pos: usize,
    groups: usize,
    depth: u32,
}

impl Parser<'_> {
    fn peek(&self) -> Option<char> {
        self.chars.get(self.pos).copied()
    }

    fn bump(&mut self) {
        self.pos = self.pos.saturating_add(1);
    }

    fn alternation(&mut self) -> Result<Re, String> {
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
enum Cont<'a> {
    Done,
    Seq(&'a [Re], &'a Cont<'a>),
    GroupEnd(usize, usize, &'a Cont<'a>),
    Repeat(&'a Re, u32, Option<u32>, u32, usize, &'a Cont<'a>),
}

struct Search<'a> {
    text: &'a [char],
    nocase: bool,
    steps: u64,
    depth: u32,
    best: Option<(usize, Captures)>,
}

impl Search<'_> {
    /// Match `re` at `pos`, then what `cont` holds. True means the budget is spent.
    fn walk(&mut self, re: &Re, pos: usize, cont: &Cont<'_>, caps: &mut Captures) -> bool {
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

    fn walk_inner(&mut self, re: &Re, pos: usize, cont: &Cont<'_>, caps: &mut Captures) -> bool {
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

fn is_word(ch: char) -> bool {
    ch.is_alphanumeric() || ch == '_'
}

/// A POSIX basic regular expression rewritten as an extended one, with
/// GNU's `\+`, `\?` and `\|`.
pub fn bre_to_ere(pattern: &str) -> String {
    let chars: Vec<char> = pattern.chars().collect();
    let mut out = String::new();
    let mut index = 0usize;
    // Whether the next character starts an expression, where `*` is literal.
    let mut at_start = true;
    while let Some(&ch) = chars.get(index) {
        index = index.saturating_add(1);
        match ch {
            '\\' => {
                let Some(&next) = chars.get(index) else {
                    out.push_str("\\\\");
                    break;
                };
                index = index.saturating_add(1);
                match next {
                    '(' | ')' | '{' | '}' | '|' | '+' | '?' => {
                        out.push(next);
                        at_start = matches!(next, '(' | '|');
                        continue;
                    }
                    'n' => out.push('\n'),
                    't' => out.push('\t'),
                    other => {
                        out.push('\\');
                        out.push(other);
                    }
                }
            }
            '(' | ')' | '{' | '}' | '|' | '+' | '?' => {
                out.push('\\');
                out.push(ch);
            }
            '*' if at_start => out.push_str("\\*"),
            '^' if !at_start => out.push_str("\\^"),
            '^' => {
                out.push('^');
                continue;
            }
            '$' => {
                let at_end = index >= chars.len()
                    || (chars.get(index) == Some(&'\\')
                        && matches!(chars.get(index.saturating_add(1)), Some(')' | '|')));
                if at_end {
                    out.push('$');
                } else {
                    out.push_str("\\$");
                }
            }
            '[' => {
                out.push('[');
                let mut first = true;
                while let Some(&inner) = chars.get(index) {
                    index = index.saturating_add(1);
                    out.push(inner);
                    if inner == '[' && matches!(chars.get(index), Some(':' | '.' | '=')) {
                        let delim = chars.get(index).copied().unwrap_or(':');
                        while let Some(&c) = chars.get(index) {
                            index = index.saturating_add(1);
                            out.push(c);
                            if c == delim && chars.get(index) == Some(&']') {
                                out.push(']');
                                index = index.saturating_add(1);
                                break;
                            }
                        }
                        first = false;
                        continue;
                    }
                    if inner == ']' && !first {
                        break;
                    }
                    if !(first && inner == '^') {
                        first = false;
                    }
                }
            }
            other => out.push(other),
        }
        at_start = false;
    }
    out
}
