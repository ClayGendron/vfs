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

/// A search that ran out of steps or depth before it could answer.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Spent;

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

mod parse;
mod vm;

use parse::{Cont, Parser, Search};
use vm::{Marks, Program};
