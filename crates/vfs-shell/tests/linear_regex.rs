//! The shell's regular expressions cost time linear in the text: each law runs
//! one expression over a text and the same text doubled, and holds the counted
//! steps of the second to at most twice the first plus a constant, at the
//! engine and through every operator that reaches it: `[[ =~ ]]`, `grep` and
//! `sed`. Its answers are pinned to the backtracking walk on every small
//! expression and text, and to cases written from the POSIX and bash rules.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]
#![allow(clippy::arithmetic_side_effects)]

use shell::host::MemoryHost;
use std::sync::{Mutex, MutexGuard};

use shell::machine::regex::{Captures, RUN_BUDGET, Regex, RunLimits, STEP_BUDGET, work_done};

/// The work counter is shared by the process, so the tests of this file run one at a time.
static SERIAL: Mutex<()> = Mutex::new(());

// The regex builder and walk recurse to their counted bounds, `TREE_DEPTH` and `SEARCH_DEPTH`;
// a debug build's frames carry that past a 2 MiB stack.
const STACK: usize = 16 * 1024 * 1024;

/// Run `body` on a thread of `STACK` bytes, so a debug build passes as a release build does.
fn on_a_named_stack(body: fn()) {
    std::thread::Builder::new()
        .stack_size(STACK)
        .spawn(body)
        .unwrap()
        .join()
        .unwrap();
}

fn serial() -> MutexGuard<'static, ()> {
    SERIAL
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
}

fn a_run(n: usize) -> Vec<char> {
    std::iter::repeat_n('a', n).collect()
}

/// Steps on the doubled text are at most twice the steps on the text, plus slack.
fn linear(name: &str, small: u64, large: u64) -> Option<String> {
    (small == 0 || large == 0 || large > 2 * small + 1_000)
        .then(|| format!("{name}: {small} steps, then {large} on twice the text"))
}

fn steps(source: &str, text: &[char]) -> u64 {
    let regex = Regex::new(source, false).unwrap();
    let mut steps = 0u64;
    // A search that spends its budget counts as no steps, which the law reads as broken.
    match regex.find_at_counted(text, 0, &mut steps) {
        Ok(_) => steps,
        Err(_) => 0,
    }
}

// ---------------------------------------------------------------------------
// Counted laws at the engine
// ---------------------------------------------------------------------------

#[test]
fn every_slow_shape_costs_steps_linear_in_the_text() {
    let _serial = serial();
    let shapes = [
        "a*b",
        "^a*$",
        "(a|a)*b",
        "(a*)*b",
        "(a|ab)*c",
        "a{1,5}b",
        "(a?){20}b",
        "\\ba\\b",
        "a|a.*b",
    ];
    let broken: Vec<String> = shapes
        .iter()
        .filter_map(|shape| linear(shape, steps(shape, &a_run(400)), steps(shape, &a_run(800))))
        .collect();
    assert!(broken.is_empty(), "{broken:#?}");
}

#[test]
fn a_hundred_thousand_characters_match_with_no_frame_per_character() {
    let _serial = serial();
    let regex = Regex::new("^a*$", false).unwrap();
    let text = a_run(100_000);
    let mut steps = 0u64;
    let found = regex.find_at_counted(&text, 0, &mut steps).unwrap();
    assert_eq!(found.unwrap()[0], Some((0, 100_000)));
}

#[test]
fn every_step_the_engine_takes_is_counted_in_the_work_done() {
    let _serial = serial();
    let regex = Regex::new("(a|b)*c", false).unwrap();
    let before = work_done();
    let mut steps = 0u64;
    regex.find_at_counted(&a_run(100), 0, &mut steps).unwrap();
    assert_eq!(work_done() - before, steps);
    let before = work_done();
    regex.find_at(&a_run(100), 0).unwrap();
    assert_eq!(work_done() - before, steps);
}

// ---------------------------------------------------------------------------
// Bounds: the run is used only where it is cheap, and the walk serves the rest
// ---------------------------------------------------------------------------

/// An answer with a spent search as `Err`.
type Answer = Result<Option<Captures>, ()>;

/// The run's steps and answer, and the walk's answer, for one search from 0.
fn both(source: &str, text: &[char]) -> (u64, Answer, Answer) {
    let regex = Regex::new(source, false).unwrap();
    let mut steps = 0u64;
    let run = regex.find_at_counted(text, 0, &mut steps).map_err(|_| ());
    let mut walked = 0u64;
    let walk = regex.find_at_by_walk(text, 0, &mut walked).map_err(|_| ());
    (steps, run, walk)
}

/// One search costs at most the run's budget plus the walk's, and answers as
/// the walk does wherever the walk answered.
fn bounded(source: &str, text: &[char]) -> Option<String> {
    let (steps, run, walk) = both(source, text);
    let ceiling = RUN_BUDGET + STEP_BUDGET + 100_000;
    if steps > ceiling {
        return Some(format!("{source}: {steps} steps, past {ceiling}"));
    }
    (walk.is_ok() && run != walk).then(|| format!("{source}: {run:?} where the walk {walk:?}"))
}

#[test]
fn nested_bounded_repetitions_cost_at_most_the_two_budgets() {
    let _serial = serial();
    let text = a_run(200);
    let broken: Vec<String> = [5, 10, 20, 40]
        .iter()
        .filter_map(|k| bounded(&format!("((a*){{{k}}}){{{k}}}b"), &text))
        .chain(bounded("(a{1,30}){1,30}b", &text))
        .collect();
    assert!(broken.is_empty(), "{broken:#?}");
}

#[test]
fn stacked_quantifiers_cost_at_most_the_two_budgets() {
    on_a_named_stack(stacked_quantifiers_cost_at_most);
}

fn stacked_quantifiers_cost_at_most() {
    let _serial = serial();
    let text = a_run(2);
    let broken: Vec<String> = [50, 100, 200, 400, 1_000, 10_000]
        .iter()
        .filter_map(|k| bounded(&format!("a{}", "*".repeat(*k)), &text))
        .collect();
    assert!(broken.is_empty(), "{broken:#?}");
}

#[test]
fn ten_thousand_stacked_quantifiers_answer_on_a_small_stack() {
    let _serial = serial();
    // The release build answers on 2 MiB; a debug build's frames need the named stack.
    let answers = std::thread::Builder::new()
        .stack_size(if cfg!(debug_assertions) {
            STACK
        } else {
            2 << 20
        })
        .spawn(|| {
            [10_000, 20_000].map(|k| {
                let (_, run, walk) = both(&format!("a{}", "*".repeat(k)), &a_run(2));
                (run, walk)
            })
        })
        .unwrap()
        .join()
        .unwrap();
    // The walk answers these as it did before the run existed: past its frame limit, spent.
    for (run, walk) in answers {
        assert_eq!(run, walk);
    }
}

#[test]
fn a_huge_upper_bound_stops_the_builder_before_it_allocates() {
    let _serial = serial();
    let regex = Regex::new("a{1,100000000}", false).unwrap();
    assert!(
        regex.build_work() <= 200_002,
        "{} built",
        regex.build_work()
    );
    assert!(!regex.is_compiled());
    let text: Vec<char> = "aaab".chars().collect();
    let mut steps = 0u64;
    assert_eq!(
        regex.find_at_counted(&text, 0, &mut steps),
        Ok(Some(vec![Some((0, 3))]))
    );
}

#[test]
fn the_counter_charges_every_register_a_visit_scans() {
    let _serial = serial();
    // Eight repetitions whose bodies can match nothing: each of about 6,000 closure visits
    // scans eight registers, about 48,000 steps of the 94,349 counted.
    let source = "^((a|)*(b|)*(c|)*(d|)*(e|)*(f|)*(g|)*)*$";
    let regex = Regex::new(source, false).unwrap();
    assert!(regex.is_compiled());
    let mut steps = 0u64;
    regex.find_at_counted(&a_run(50), 0, &mut steps).unwrap();
    assert!(steps >= 80_000, "{steps} steps");
}

#[test]
fn the_review_lines_answer_as_the_walk_did() {
    on_a_named_stack(the_review_lines_answer);
}

fn the_review_lines_answer() {
    let _serial = serial();
    let nested = Regex::new("((a*){40}){40}b", false).unwrap();
    let mut walked = 0u64;
    let expected = match nested.find_at_by_walk(&a_run(256), 0, &mut walked) {
        Ok(Some(_)) => "0",
        Ok(None) => "1",
        Err(_) => "2",
    };
    let (out, spent) = line(&over_a_run(8, "[[ $x =~ ((a*){40}){40}b ]]; echo $?"));
    assert_eq!(out, format!("256\n{expected}\n"));
    assert!(spent <= RUN_BUDGET + STEP_BUDGET + 100_000, "{spent} steps");
    let (out, spent) =
        line("p=a$(printf \"*%.0s\" {1..1000}); [[ a =~ $p ]]; echo $? $BASH_REMATCH");
    assert_eq!(out, "0 a\n");
    assert!(spent <= RUN_BUDGET + STEP_BUDGET + 100_000, "{spent} steps");
}

// ---------------------------------------------------------------------------
// The hand-over: a run that gives up answers nothing, and the walk answers
// ---------------------------------------------------------------------------

#[test]
fn a_run_past_its_live_limit_hands_the_search_to_the_walk() {
    on_a_named_stack(a_run_past_its_live_limit);
}

fn a_run_past_its_live_limit() {
    let _serial = serial();
    let source = format!("({}y|)", "(|x)".repeat(1_000));
    for text in ["", "q"] {
        let (_, run, walk) = both(&source, &text.chars().collect::<Vec<_>>());
        assert_eq!(run, walk, "over {text:?}");
        assert_eq!(walk.unwrap().unwrap()[0], Some((0, 0)));
    }
    let (out, _) = line(
        "p=\"($(printf \"(|x)%.0s\" {1..1000})y|)\"; [[ q =~ $p ]]; echo $?; echo q | grep -cE \"$p\"",
    );
    assert_eq!(out, "0\n1\n");
}

/// A small generator of random expressions, the same on every run.
struct Random(u64);

impl Random {
    fn below(&mut self, n: usize) -> usize {
        self.0 = self
            .0
            .wrapping_mul(6_364_136_223_846_793_005)
            .wrapping_add(1_442_695_040_888_963_407);
        ((self.0 >> 33) as usize) % n
    }

    fn expression(&mut self, depth: usize) -> String {
        let atoms = [
            "a", "b", ".", "é", "[ab]", "[^a]", "\\w", "\\W", "\\b", "\\B", "\\<", "\\>", "^", "$",
            "()",
        ];
        let quantifiers = ["", "", "", "*", "+", "?", "{0,2}", "{2}", "{1,2}*", "**"];
        let pieces = 1 + self.below(3);
        let mut out = String::new();
        for _ in 0..pieces {
            let atom = if depth > 0 && self.below(3) == 0 {
                let alternatives = 1 + self.below(3);
                let inner: Vec<String> = (0..alternatives)
                    .map(|_| {
                        if self.below(5) == 0 {
                            String::new()
                        } else {
                            self.expression(depth - 1)
                        }
                    })
                    .collect();
                format!("({})", inner.join("|"))
            } else {
                atoms[self.below(atoms.len())].to_owned()
            };
            out.push_str(&atom);
            out.push_str(quantifiers[self.below(quantifiers.len())]);
        }
        out
    }
}

#[test]
fn random_expressions_answer_as_the_walk_does_at_small_limits() {
    let _serial = serial();
    let limits = RunLimits {
        steps: 300,
        live: 60,
    };
    let texts: Vec<Vec<char>> = strings(&["a", "b", " ", "é"], 3)
        .iter()
        .map(|t| t.chars().collect())
        .collect();
    let mut random = Random(7);
    let (mut compared, mut handed, mut differ) = (0usize, 0usize, Vec::new());
    for _ in 0..1_500 {
        let source = random.expression(3);
        let Ok(regex) = Regex::new(&source, false) else {
            continue;
        };
        for text in &texts {
            for from in 0..=text.len() {
                let mut steps = 0u64;
                let run = regex.find_at_limited(text, from, &mut steps, limits);
                let mut walked = 0u64;
                let walk = regex.find_at_by_walk(text, from, &mut walked);
                handed += usize::from(steps > limits.steps);
                compared += 1;
                if run != walk {
                    differ.push(format!(
                        "{source} over {text:?} from {from}: {run:?} where the walk {walk:?}"
                    ));
                }
            }
        }
    }
    assert!(
        compared > 100_000 && handed > 1_000,
        "{compared} cases, {handed} handed over"
    );
    let shown: Vec<&String> = differ.iter().take(5).collect();
    assert!(
        differ.is_empty(),
        "{} of {compared} differ: {shown:#?}",
        differ.len()
    );
}

#[test]
fn a_search_after_a_hand_over_answers_as_a_fresh_expression() {
    let _serial = serial();
    let source = "(a|)*(b|ab)+c?";
    let shared = Regex::new(source, false).unwrap();
    let texts = ["abab", "c", "bbbaabc", "", "ababababc"];
    for (index, text) in texts.iter().enumerate() {
        let chars: Vec<char> = text.chars().collect();
        let mut steps = 0u64;
        // Every other search gives up at once and is answered by the walk.
        let limits = if index % 2 == 0 {
            RunLimits { steps: 3, live: 60 }
        } else {
            RunLimits::default()
        };
        let answer = shared.find_at_limited(&chars, 0, &mut steps, limits);
        let fresh = Regex::new(source, false).unwrap().find_at(&chars, 0);
        assert_eq!(answer, fresh, "{text}");
        assert_eq!(shared.find_at(&chars, 0), fresh, "{text}, again");
    }
}

// ---------------------------------------------------------------------------
// A search costs the text it reads, not the program's size
// ---------------------------------------------------------------------------

#[test]
fn one_search_costs_the_text_not_the_program() {
    let _serial = serial();
    let text: Vec<char> = "hello world".chars().collect();
    for source in ["x{1,30000}", "[0-9]{1,1000}", "x"] {
        let regex = Regex::new(source, false).unwrap();
        let mut steps = 0u64;
        assert_eq!(regex.find_at_counted(&text, 0, &mut steps), Ok(None));
        // Each start seeds two saved positions, visits one instruction and one thread.
        assert!(
            steps <= 8 * (text.len() as u64 + 1),
            "{source}: {steps} steps"
        );
    }
}

#[test]
fn grep_over_many_lines_costs_steps_in_proportion_to_the_lines() {
    let _serial = serial();
    let over = |lines: u32, bound: u32| {
        line(&format!(
            "for ((i = 0; i < {lines}; i++)); do echo hello world; done > f; grep -c 'x\\{{1,{bound}\\}}' f"
        ))
    };
    let (out, small) = over(1_000, 30_000);
    assert_eq!(out, "0\n");
    let (_, large) = over(2_000, 30_000);
    let (_, half_program) = over(2_000, 15_000);
    assert!(
        linear("lines", small, large).is_none(),
        "{small} steps, then {large}"
    );
    assert!(
        large <= half_program + 1_000,
        "{half_program} steps, then {large} for twice the program"
    );
}

// ---------------------------------------------------------------------------
// Counted laws through the operators
// ---------------------------------------------------------------------------

fn line(source: &str) -> (String, u64) {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    let before = work_done();
    let outcome = host.run(source, config);
    let spent = work_done() - before;
    (String::from_utf8(outcome.stdout).unwrap(), spent)
}

/// A line that sets `x` to 2^k `a`, prints its length, then runs `body`.
fn over_a_run(k: u32, body: &str) -> String {
    format!("x=a; for ((i = 0; i < {k}; i++)); do x=$x$x; done; echo ${{#x}}; {body}")
}

#[test]
fn every_operator_that_reaches_the_engine_costs_steps_linear_in_the_text() {
    let _serial = serial();
    let bodies = [
        ("[[ $x =~ a*b ]]; echo $?", "1\n"),
        ("[[ $x =~ ^(a|a)*$ ]]; echo $?", "0\n"),
        ("echo \"$x\" | grep -c 'a*b'", "0\n"),
        ("echo \"$x\" | grep -cE '(a|ab)*c'", "0\n"),
        ("echo \"$x\" | grep -o 'a' | grep -c a", ""),
        ("echo \"$x\" | sed -n '/a*b/p'", ""),
        ("echo \"$x\" | sed 's/a*b/-/g' | grep -c b", "0\n"),
        ("echo \"$x\" | sed -E 's/(a|a)*$/-/'", "-\n"),
    ];
    let mut broken = Vec::new();
    for (body, expected) in bodies {
        let (small_out, small) = line(&over_a_run(9, body));
        let (large_out, large) = line(&over_a_run(10, body));
        assert!(small_out.starts_with("512\n"), "{body}: {small_out}");
        assert!(large_out.starts_with("1024\n"), "{body}: {large_out}");
        if !expected.is_empty() {
            assert!(small_out.ends_with(expected), "{body}: {small_out}");
            assert!(large_out.ends_with(expected), "{body}: {large_out}");
        }
        broken.extend(linear(body, small, large));
    }
    assert!(broken.is_empty(), "{broken:#?}");
}

#[test]
fn a_long_text_matches_through_the_operators() {
    let _serial = serial();
    let cases = [
        (
            "[[ $x =~ ^a*$ ]]; echo $? ${#BASH_REMATCH}",
            "131072\n0 131072\n",
        ),
        (
            "[[ $x =~ ^(a+)$ ]]; echo ${#BASH_REMATCH[1]}",
            "131072\n131072\n",
        ),
        ("echo \"$x\" | grep -c '^a*$'", "131072\n1\n"),
        ("echo \"$x\" | sed -E 's/^(a*)$/-/'", "131072\n-\n"),
    ];
    for (body, expected) in cases {
        assert_eq!(line(&over_a_run(17, body)).0, expected, "{body}");
    }
}

// ---------------------------------------------------------------------------
// Answers compared with the walk
// ---------------------------------------------------------------------------

fn strings(alphabet: &[&str], max: usize) -> Vec<String> {
    let mut out = vec![String::new()];
    let mut layer = vec![String::new()];
    for _ in 0..max {
        let mut next = Vec::new();
        for prefix in &layer {
            for piece in alphabet {
                next.push(format!("{prefix}{piece}"));
            }
        }
        out.extend(next.iter().cloned());
        layer = next;
    }
    out
}

/// Every match a scan from each start finds, as `grep -o` and `sed s///g` scan.
fn scan(regex: &Regex, text: &[char], walk: bool) -> Vec<Option<Captures>> {
    (0..=text.len())
        .map(|from| {
            let mut steps = 0u64;
            if walk {
                regex.find_at_by_walk(text, from, &mut steps).ok().flatten()
            } else {
                regex.find_at_counted(text, from, &mut steps).ok().flatten()
            }
        })
        .collect()
}

#[test]
fn every_small_expression_answers_as_the_walk_does() {
    let _serial = serial();
    let atoms = [
        "a", "b", ".", "[ab]", "[^a]", "(a)", "(a|b)", "(a|)", "(ab|a)", "(a*)", "^", "$", "\\b",
    ];
    let quantifiers = [
        "", "*", "+", "?", "{2}", "{0,2}", "**", "+?", "{1,2}*", "{0,1}{2}",
    ];
    let mut pieces = Vec::new();
    for atom in atoms {
        for quantifier in quantifiers {
            if !matches!(atom, "^" | "$" | "\\b") || quantifier.is_empty() {
                pieces.push(format!("{atom}{quantifier}"));
            }
        }
    }
    let mut expressions: Vec<String> =
        ["((a|){1,2}){0,2}", "((a*){2}){2}b", "((a?)*)*", "(a|)+{2}"]
            .map(str::to_owned)
            .to_vec();
    for first in &pieces {
        expressions.push(first.clone());
        for second in &pieces {
            expressions.push(format!("{first}{second}"));
            expressions.push(format!("({first}|{second})*"));
        }
    }
    let texts: Vec<Vec<char>> = strings(&["a", "b"], 4)
        .iter()
        .map(|t| t.chars().collect())
        .collect();
    let mut compared = 0usize;
    let mut differ = Vec::new();
    for source in &expressions {
        let regex = Regex::new(source, false).unwrap();
        for text in &texts {
            let walked = scan(&regex, text, true);
            let run = scan(&regex, text, false);
            if run != walked {
                let shown: String = text.iter().collect();
                differ.push(format!(
                    "{source} over {shown:?}: {run:?} where the walk {walked:?}"
                ));
            }
            compared += 1;
        }
    }
    assert!(compared > 100_000, "{compared} cases");
    let shown: Vec<&String> = differ.iter().step_by(differ.len() / 40 + 1).collect();
    assert!(
        differ.is_empty(),
        "{} of {compared} differ: {shown:#?}",
        differ.len()
    );
}

#[test]
fn case_folding_answers_as_the_walk_does() {
    let _serial = serial();
    for source in ["a*B", "[a-c]+", "(A|b)*", "[[:upper:]]a"] {
        let regex = Regex::new(source, true).unwrap();
        for text in strings(&["a", "A", "B", "c"], 4) {
            let text: Vec<char> = text.chars().collect();
            assert_eq!(scan(&regex, &text, false), scan(&regex, &text, true));
        }
    }
}

// ---------------------------------------------------------------------------
// Answers from the POSIX and bash rules, through a line
// ---------------------------------------------------------------------------

#[test]
fn the_operators_answer_as_the_rules_say() {
    let _serial = serial();
    let cases = [
        // The leftmost match wins, and the longest from that start.
        ("[[ xabcd =~ b|bc|abc ]] && echo $BASH_REMATCH", "abc\n"),
        (
            "[[ abcd =~ (a|ab)(c|bcd) ]] && echo $BASH_REMATCH",
            "abcd\n",
        ),
        ("[[ aaa =~ ^(a*)(a)$ ]] && echo ${BASH_REMATCH[2]}", "a\n"),
        (
            "[[ ab =~ ^(a|ab)(b?)$ ]] && echo ${#BASH_REMATCH[0]}",
            "2\n",
        ),
        ("[[ abab =~ (ab)+ ]] && echo ${BASH_REMATCH[1]}", "ab\n"),
        ("[[ b =~ a* ]] && echo \"[$BASH_REMATCH]\"", "[]\n"),
        ("[[ ab =~ ^a{2}$ ]] || echo n", "n\n"),
        ("[[ \"a b\" =~ a\\ b ]] && echo y", "y\n"),
        ("shopt -s nocasematch; [[ ABC =~ ^a.c$ ]] && echo y", "y\n"),
        // grep prints each match of a line with -o, leftmost and longest.
        ("echo abcabc | grep -oE 'ab|abc'", "abc\nabc\n"),
        ("echo 'foo bar' | grep -oE '\\bba?r?'", "bar\n"),
        // sed replaces each leftmost-longest match.
        ("echo aaa-aa | sed 's/a*/x/g'", "x-x\n"),
        (
            "echo abcabc | sed -E 's/(a|ab)(c|bcd)?/[\\1]/g'",
            "[ab][ab]\n",
        ),
    ];
    for (source, expected) in cases {
        assert_eq!(line(source).0, expected, "{source}");
    }
}
