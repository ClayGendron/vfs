//! Linear-time Thompson NFA virtual machine with capture group tracking.

use super::*;

// ---------------------------------------------------------------------------
// The program and its run
// ---------------------------------------------------------------------------

/// A zero-width test at a position.
#[derive(Clone, Copy, Debug)]
pub(super) enum Test {
    Start,
    End,
    Boundary(bool),
    Edge(bool),
}

/// One instruction: the first three take a character, the rest take none.
#[derive(Clone, Debug)]
pub(super) enum Inst {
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
pub(super) struct Program {
    pub(super) insts: Vec<Inst>,
    pub(super) slots: usize,
    pub(super) groups_end: usize,
}

/// Per instruction, the generation it was last reached in and the sets of
/// iterations begun at this position that reached it there, one bit a register.
pub(super) type Marks = Vec<(u64, Vec<u64>)>;

/// A thread: the instruction it waits at and the positions its groups saved.
type Thread = (usize, Vec<Option<usize>>);

impl Program {
    /// The program of `re` and the builder's work, or `None` with the work
    /// done before it stopped, when `re` is past a limit the run keeps.
    pub(super) fn compile(re: &Re, groups: usize) -> (Option<Program>, usize) {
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
    pub(super) fn run(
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

pub(super) fn holds(test: Test, chars: &[char], at: usize) -> bool {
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

pub(super) fn same(nocase: bool, a: char, b: char) -> bool {
    if nocase {
        a.to_lowercase().eq(b.to_lowercase())
    } else {
        a == b
    }
}

pub(super) fn class(nocase: bool, items: &[Item], ch: char) -> bool {
    items.iter().any(|item| match item {
        Item::Char(c) => same(nocase, *c, ch),
        Item::Range(low, high) => *low <= ch && ch <= *high,
        Item::Named(name) => named_class(name, ch),
    })
}
