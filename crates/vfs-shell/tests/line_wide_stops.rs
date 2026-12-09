//! A budget, a cancel or a fault that ends one job ends the whole line: the
//! machine latches the first stop, a job beside the foreground included, and
//! nothing the line would do after it is asked of the host. The slice is the
//! machine's own count as well as its host's probe, whichever is spent first.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]
#![allow(clippy::arithmetic_side_effects)]

use std::cell::Cell;
use std::rc::Rc;

use shell::host::{MemoryHost, Outcome};
use shell::machine::{BudgetKey, Config, Fatal, Machine, Status};

fn run(source: &str, loop_iterations: u64) -> (MemoryHost, Outcome) {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    config.limits.loop_iterations = loop_iterations;
    let outcome = host.run(source, config);
    (host, outcome)
}

fn ended_on_loops(outcome: &Outcome) {
    assert_eq!(outcome.status, 137, "{outcome:?}");
    assert!(
        matches!(
            outcome.ended,
            Some(Fatal::Budget(BudgetKey::LoopIterations, _))
        ),
        "{outcome:?}"
    );
}

#[test]
fn a_spent_budget_in_the_foreground_ends_the_line() {
    let (host, outcome) = run("while :; do :; done; echo after > /work/after", 50);
    ended_on_loops(&outcome);
    assert!(!host.exists("/work/after"));
}

#[test]
fn a_spent_budget_in_a_job_ends_the_line_and_nothing_after_it_runs() {
    let (host, outcome) = run("while :; do :; done & wait; echo after > /work/after", 50);
    ended_on_loops(&outcome);
    assert!(!host.exists("/work/after"), "{:?}", outcome.requests);
}

#[test]
fn a_spent_budget_in_a_job_ends_a_foreground_that_never_asks_again() {
    let (_, outcome) = run("while :; do :; done & x=1; echo $x", 50);
    ended_on_loops(&outcome);
}

#[test]
fn a_job_a_budget_ended_keeps_what_it_wrote_before_the_stop() {
    let (host, outcome) = run(
        "{ echo partial; while :; do :; done; } > /work/out & wait",
        50,
    );
    ended_on_loops(&outcome);
    assert_eq!(
        host.file("/work/out"),
        Some(&b"partial\n"[..]),
        "{:?}",
        outcome.requests
    );
}

#[test]
fn a_job_that_ends_on_its_own_status_leaves_the_line_running() {
    let (host, outcome) = run("( exit 3 ) & wait $!; echo $? > /work/after", 50);
    assert_eq!(outcome.status, 0, "{outcome:?}");
    assert_eq!(host.file("/work/after"), Some(&b"3\n"[..]));
}

/// Steps a busy line until it ends, counting the steps that handed control back.
fn yields(slice: u64, probe: Option<Rc<Cell<u64>>>) -> (u64, Status, Vec<u8>) {
    let mut config = Config::default();
    config.limits.slice = slice;
    let mut machine =
        Machine::new("for i in 1 2 3 4 5 6 7 8; do :; done; echo done", config).unwrap();
    if let Some(asked) = probe {
        machine.set_slice_probe(Box::new(move || {
            asked.set(asked.get() + 1);
            false
        }));
    }
    let mut steps = 0;
    let mut output = Vec::new();
    loop {
        let step = machine.step(Vec::new());
        for (_, bytes) in step.output {
            output.extend(bytes);
        }
        if !matches!(step.status, Status::Running) {
            return (steps, step.status, output);
        }
        steps += 1;
    }
}

#[test]
fn the_slice_is_kept_beside_a_host_probe_that_never_says_spent() {
    let asked = Rc::new(Cell::new(0));
    let (with_probe, status, output) = yields(1, Some(Rc::clone(&asked)));
    let (without, _, _) = yields(1, None);
    let (_, _, _) = yields(u64::MAX, Some(Rc::clone(&asked)));
    assert!(
        asked.get() > 0,
        "the probe is asked while the machine's own count is not spent"
    );
    assert!(with_probe > 0, "a slice of one hands control back");
    assert_eq!(
        with_probe, without,
        "the probe adds no yield and takes none away"
    );
    assert!(matches!(status, Status::Done(0)));
    assert_eq!(output, b"done\n");
}

#[test]
fn a_slice_of_zero_still_makes_progress() {
    let (steps, status, output) = yields(0, None);
    let (one, _, _) = yields(1, None);
    assert!(steps >= one, "zero yields at least as often as one");
    assert!(matches!(status, Status::Done(0)));
    assert_eq!(output, b"done\n");
}
