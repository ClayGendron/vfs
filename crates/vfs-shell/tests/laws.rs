//! The laws the machine holds on its native build: one line over one world
//! asks one list of keys whatever order its replies arrive in; its output is
//! the same whatever chunks its files are read in; each budget ends a
//! counted input at exactly its count; a slice hands control back; and no
//! input, of text or of replies, makes the machine panic.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]
#![allow(clippy::arithmetic_side_effects)]

use shell::host::{MemoryHost, Outcome};
use shell::machine::{
    BudgetKey, Config, Fatal, Limits, Machine, ProgramKind, Reply, Request, Status,
};
use shell::syntax::{ParseError, ParseLimits, parse};

fn world() -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_file("/work/a.txt", b"alpha\nbeta\ngamma\ndelta\n");
    host.add_file("/work/b.txt", b"one two three\nfour five\n");
    host
}

fn config(host: &MemoryHost, limits: Limits) -> Config {
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    config.limits = limits;
    config
}

fn run(source: &str, limits: Limits, setup: impl Fn(&mut MemoryHost)) -> Outcome {
    let mut host = world();
    setup(&mut host);
    let config = config(&host, limits);
    host.run(source, config)
}

// A debug build's frames carry 50 nested shell functions, and the regex walk's `SEARCH_DEPTH`
// of 4,000 frames, past the default 2 MiB stack.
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

const LINE: &str = "for f in *.txt; do wc -l < \"$f\"; done | sort -n; cat a.txt | head -2 | tr a-z A-Z; \
    while read -r w; do echo \"[$w]\"; done < b.txt; x=$(grep -c a a.txt); echo $x > out.txt; cat out.txt";

// ---------------------------------------------------------------------------
// Keys and arrival order
// ---------------------------------------------------------------------------

#[test]
fn two_runs_of_one_line_ask_equal_key_lists() {
    let first = run(LINE, Limits::default(), |_| {});
    let second = run(LINE, Limits::default(), |_| {});
    assert!(!first.requests.is_empty());
    assert_eq!(first.requests, second.requests);
    assert_eq!(first.stdout, second.stdout);
}

#[test]
fn the_order_replies_arrive_in_changes_nothing() {
    let ordered = run(LINE, Limits::default(), |_| {});
    let reversed = run(LINE, Limits::default(), |host| host.reverse_replies = true);
    assert_eq!(ordered.stdout, reversed.stdout);
    assert_eq!(ordered.requests, reversed.requests);
}

#[test]
fn output_is_the_same_whatever_the_chunk_boundaries() {
    let line = "cat a.txt b.txt | wc -c; while read -r l; do echo \"<$l>\"; done < a.txt; head -c 7 b.txt; echo; x=$(<a.txt); echo ${#x}";
    let whole = run(line, Limits::default(), |_| {});
    for chunk in [1, 2, 3, 5, 64] {
        let chunked = run(line, Limits::default(), |host| {
            host.read_chunk = Some(chunk)
        });
        assert_eq!(whole.stdout, chunked.stdout, "chunk {chunk}");
        if chunk == 1 {
            assert!(
                chunked.requests.len() > whole.requests.len(),
                "read_chunk=1 did not split reads ({} vs {})",
                chunked.requests.len(),
                whole.requests.len()
            );
        }
    }
    assert_eq!(
        String::from_utf8_lossy(&whole.stdout).lines().next(),
        Some("47")
    );
}

#[test]
fn a_host_error_on_a_later_read_chunk_is_reported_and_exits_non_zero() {
    let host = world();
    for line in [
        "cat < a.txt",
        "tr a-z A-Z < a.txt",
        "head -n 10 < a.txt",
        "grep a < a.txt",
        "{ read -r a; read -r b; } < a.txt",
        "mapfile -t arr < a.txt",
    ] {
        let mut machine = Machine::new(line, config(&host, Limits::default())).unwrap();
        let mut replies = Vec::new();
        let mut stderr = Vec::new();
        let status = loop {
            let step = machine.step(std::mem::take(&mut replies));
            for (stream, bytes) in step.output {
                if stream == shell::machine::Stream::Stderr {
                    stderr.extend_from_slice(&bytes);
                }
            }
            match step.status {
                Status::Running => {
                    for (key, request) in step.requests {
                        let reply = match request {
                            Request::Read { offset: 0, .. } => Reply::Data {
                                bytes: b"alpha\n".to_vec(),
                                eof: false,
                            },
                            Request::Read { .. } => {
                                Reply::Error(shell::machine::HostError::Invalid)
                            }
                            _ => Reply::Done,
                        };
                        replies.push((key, reply));
                    }
                }
                Status::Done(code) => break code,
                Status::Ended(fatal, _) => panic!("{line} ended fatally: {fatal:?}"),
            }
        };
        assert_ne!(status, 0, "{line} exited 0 despite mid-read host error");
        assert!(
            !stderr.is_empty(),
            "{line} printed nothing to stderr on mid-read host error"
        );
    }
}

// ---------------------------------------------------------------------------
// Budgets end a counted input at exactly its count
// ---------------------------------------------------------------------------

#[test]
fn the_source_budget_admits_its_count_and_refuses_one_more() {
    let limits = ParseLimits {
        source_bytes: 10,
        ..ParseLimits::default()
    };
    assert!(parse("echo 12345", &limits).is_ok());
    assert_eq!(
        parse("echo 123456", &limits).err(),
        Some(ParseError::Budget(BudgetKey::SourceBytes, 10))
    );
}

#[test]
fn the_token_budget_admits_its_count_and_refuses_one_more() {
    let limits = ParseLimits {
        tokens: 5,
        ..ParseLimits::default()
    };
    assert!(parse("a b c d e", &limits).is_ok());
    assert_eq!(
        parse("a b c d e f", &limits).err(),
        Some(ParseError::Budget(BudgetKey::Tokens, 5))
    );
}

#[test]
fn the_depth_budget_refuses_deep_input_before_the_stack_does() {
    let limits = ParseLimits::default();
    for (depth, ok) in [(40, true), (100_000, false)] {
        let line = format!("{}true{}", "( ".repeat(depth), " )".repeat(depth));
        let result = parse(&line, &limits);
        assert_eq!(result.is_ok(), ok, "depth {depth}");
        if !ok {
            assert_eq!(
                result.err(),
                Some(ParseError::Budget(
                    BudgetKey::Depth,
                    u64::from(limits.depth)
                ))
            );
        }
    }
    let deep_word = format!("echo {}x{}", "\"$(".repeat(50_000), ")\"".repeat(50_000));
    assert!(matches!(
        parse(&deep_word, &limits),
        Err(ParseError::Budget(BudgetKey::Depth, _))
    ));
}

#[test]
fn the_pipeline_budget_admits_its_count_and_refuses_one_more() {
    let limits = ParseLimits::default();
    let stages = |n: usize| vec!["true"; n].join(" | ");
    assert!(parse(&stages(64), &limits).is_ok());
    assert_eq!(
        parse(&stages(65), &limits).err(),
        Some(ParseError::Budget(BudgetKey::PipelineStages, 64))
    );
}

#[test]
fn the_loop_budget_admits_its_count_and_refuses_one_more() {
    let limits = Limits {
        loop_iterations: 100,
        ..Limits::default()
    };
    let exactly = run(
        "i=0; while (( i < 100 )); do i=$((i+1)); done; echo $i",
        limits,
        |_| {},
    );
    assert_eq!(String::from_utf8_lossy(&exactly.stdout), "100\n");
    let over = run(
        "i=0; while (( i < 101 )); do i=$((i+1)); done; echo $i",
        limits,
        |_| {},
    );
    assert_eq!(over.status, 137);
    assert_eq!(
        over.ended,
        Some(Fatal::Budget(BudgetKey::LoopIterations, 100))
    );
}

#[test]
fn the_verb_call_budget_admits_its_count_and_refuses_one_more() {
    let limits = Limits {
        verb_calls: 50,
        ..Limits::default()
    };
    let touches = |n: u32| {
        format!("i=0; while (( i < {n} )); do i=$((i+1)); touch /work/f$i; done; echo done")
    };
    let exactly = run(&touches(50), limits, |_| {});
    assert_eq!(exactly.status, 0);
    assert_eq!(String::from_utf8_lossy(&exactly.stdout), "done\n");
    assert_eq!(exactly.requests.len(), 50);
    let over = run(&touches(1000), limits, |_| {});
    assert_eq!(over.status, 137);
    assert_eq!(over.requests.len(), 50, "the line sends exactly its budget");
    assert_eq!(over.stdout, b"");
    assert_eq!(over.ended, Some(Fatal::Budget(BudgetKey::VerbCalls, 50)));
}

#[test]
fn a_value_is_no_verb_call() {
    let limits = Limits {
        verb_calls: 0,
        ..Limits::default()
    };
    let values = run(
        "for i in 1 2 3; do printf '%(%s)T' -1 > /dev/null; done; echo $i",
        limits,
        |_| {},
    );
    assert_eq!(values.status, 0);
    assert_eq!(values.requests.len(), 3);
    assert!(values.requests.iter().all(|r| r.contains("Value")));
    let refused = run("cat a.txt", limits, |_| {});
    assert_eq!(refused.status, 137);
    assert!(refused.requests.is_empty());
}

#[test]
fn a_spent_verb_budget_ends_every_job_of_the_line() {
    let limits = Limits {
        verb_calls: 5,
        ..Limits::default()
    };
    let line = "{ for i in 1 2 3 4 5 6 7 8; do touch /work/b$i; done; } & wait; echo done";
    let over = run(line, limits, |_| {});
    assert_eq!(over.status, 137);
    assert_eq!(over.requests.len(), 5);
    assert_eq!(over.stdout, b"");
    assert_eq!(over.ended, Some(Fatal::Budget(BudgetKey::VerbCalls, 5)));
}

#[test]
fn the_function_budget_admits_its_count_and_refuses_one_more() {
    on_a_named_stack(the_function_budget_admits_its_count);
}

fn the_function_budget_admits_its_count() {
    let limits = Limits {
        function_depth: 50,
        ..Limits::default()
    };
    let line =
        |n: u32| format!("f() {{ if (( $1 > 1 )); then f $(( $1 - 1 )); fi; }}; f {n}; echo done");
    let exactly = run(&line(50), limits, |_| {});
    assert_eq!(String::from_utf8_lossy(&exactly.stdout), "done\n");
    let over = run(&line(51), limits, |_| {});
    assert_eq!(over.status, 137);
    assert_eq!(
        over.ended,
        Some(Fatal::Budget(BudgetKey::FunctionDepth, 50))
    );
}

#[test]
fn the_memory_budget_ends_a_line_before_it_holds_more() {
    let limits = Limits {
        memory_bytes: 1 << 20,
        ..Limits::default()
    };
    let over = run("x=a; while :; do x=$x$x; done", limits, |_| {});
    assert_eq!(over.status, 137);
    assert_eq!(
        over.ended,
        Some(Fatal::Budget(BudgetKey::MemoryBytes, 1_048_576))
    );
    let brace = run("echo {1..2000000000}", Limits::default(), |_| {});
    assert_eq!(
        brace.status, 137,
        "a brace expansion is refused before it is built"
    );
}

#[test]
fn the_output_budget_admits_its_count_and_refuses_one_more() {
    let limits = Limits {
        output_bytes: 100,
        loop_iterations: u64::MAX,
        ..Limits::default()
    };
    let exactly = run(
        "for i in 1 2 3 4 5 6 7 8 9 10; do echo 123456789; done",
        limits,
        |_| {},
    );
    assert_eq!(exactly.stdout.len(), 100);
    assert_eq!(exactly.status, 0);
    let over = run("while :; do echo 123456789; done", limits, |_| {});
    assert_eq!(over.status, 137);
    assert_eq!(
        over.stdout.len(),
        100,
        "what fits is kept, and nothing past it"
    );
    assert_eq!(over.ended, Some(Fatal::Budget(BudgetKey::OutputBytes, 100)));
}

#[test]
fn a_width_or_precision_past_the_formatters_limit_is_written_not_a_panic() {
    let line = format!(
        "printf %.65536f 1 | wc -c; printf %.70000e 1 | wc -c; printf %.70000g 1; echo; echo {{{}1..2}} | wc -c",
        "0".repeat(70_000)
    );
    let outcome = run(&line, Limits::default(), |_| {});
    assert_eq!(outcome.ended, None);
    assert_eq!(
        String::from_utf8_lossy(&outcome.stdout),
        "65538\n70006\n1\n140004\n"
    );
}

#[test]
fn a_regex_search_that_spends_its_budget_fails_and_never_answers_no_match() {
    on_a_named_stack(a_regex_search_that_spends_its_budget);
}

fn a_regex_search_that_spends_its_budget() {
    // Past the program limit an expression is walked, and the walk can spend its budget.
    let line = "x=$(printf 'a%.0s' {1..5000}); [[ $x =~ ((a{255}){255}){2} ]]; echo $?; echo $x > big; grep -cE '((a{255}){255}){2}' big; echo $?";
    let outcome = run(line, Limits::default(), |_| {});
    assert_eq!(String::from_utf8_lossy(&outcome.stdout), "2\n2\n");
    let stderr = String::from_utf8_lossy(&outcome.stderr);
    assert!(stderr.contains("too complex"), "{stderr}");
}

#[test]
fn a_long_text_matches_a_repetition_without_spending_the_budget() {
    let line = "x=$(printf 'a%.0s' {1..5000}); [[ $x =~ ^a*$ ]]; echo $?; echo $x > big; grep -c '^a*$' big; echo $?";
    let outcome = run(line, Limits::default(), |_| {});
    assert_eq!(String::from_utf8_lossy(&outcome.stdout), "0\n1\n0\n");
}

// ---------------------------------------------------------------------------
// Writes
// ---------------------------------------------------------------------------

#[test]
fn a_command_that_only_prints_writes_its_file_once_and_any_other_opens_it_first() {
    let line = "echo x > f; echo y >> f; echo z >> new; { echo a; echo b; } > g; set -C; echo n > fresh; set +C; : > empty; cat f g new fresh";
    let outcome = run(line, Limits::default(), |_| {});
    assert_eq!(
        String::from_utf8_lossy(&outcome.stdout),
        "x\ny\na\nb\nz\nn\n"
    );
    let writes: Vec<&String> = outcome
        .requests
        .iter()
        .filter(|r| r.contains("Write"))
        .collect();
    // The group opens its file with a write of its own, as bash opens it before the group runs.
    assert_eq!(writes.len(), 7, "{writes:#?}");
    assert!(writes[3].contains("data: []"), "{writes:#?}");
    assert!(
        writes[1].contains("Append") && writes[5].contains("CreateNew"),
        "{writes:#?}"
    );
}

#[test]
fn a_read_of_a_file_its_own_command_truncates_sees_it_empty() {
    let outcome = run(
        "echo old > f; cat f > f; wc -c < f",
        Limits::default(),
        |_| {},
    );
    assert_eq!(String::from_utf8_lossy(&outcome.stdout), "0\n");
}

// ---------------------------------------------------------------------------
// Programs the host resolves
// ---------------------------------------------------------------------------

fn shout(args: &[String], input: &[u8]) -> (Vec<u8>, Vec<u8>, i32) {
    let mut out = input.to_ascii_uppercase();
    for arg in args {
        out.extend_from_slice(arg.as_bytes());
        out.push(b'\n');
    }
    (out, b"shout: done\n".to_vec(), 3)
}

#[test]
fn a_name_the_host_resolves_runs_as_the_host_answers() {
    let line = "printf 'a\\nb\\n' | shout x y; echo $?; x=$(printf %070000d 0); echo $x | shout | wc -c; \
        curl http://example.com; echo $?; nosuch; echo $?";
    let outcome = run(line, Limits::default(), |host| {
        host.add_program("shout", shout);
        host.refuse_program("curl", 126, "network access is not available here");
    });
    assert_eq!(
        String::from_utf8_lossy(&outcome.stdout),
        "A\nB\nx\ny\n3\n70001\n126\n127\n"
    );
    let stderr = String::from_utf8_lossy(&outcome.stderr);
    assert!(stderr.contains("shout: done"), "{stderr}");
    assert!(
        stderr.contains("bash: line 1: curl: network access is not available here"),
        "{stderr}"
    );
    assert!(
        stderr.contains("bash: line 1: nosuch: command not found"),
        "{stderr}"
    );
    let feeds = outcome
        .requests
        .iter()
        .filter(|r| r.contains("Feed"))
        .count();
    assert!(
        feeds >= 3,
        "a program's input is fed a chunk at a time: {feeds} feeds"
    );
    assert_eq!(
        outcome
            .requests
            .iter()
            .filter(|r| r.contains("Start"))
            .count(),
        4
    );
}

#[test]
fn a_refused_or_hinted_program_under_timeout_env_or_xargs_keeps_its_hosts_words() {
    let setup = |host: &mut MemoryHost| {
        host.refuse_program("curl", 126, "network access is not available here");
        host.refuse_program("git", 127, "command not found; versions are kept by host");
        host.refuse_program("rg", 127, "command not found; use grep -r");
    };
    let cases = [
        (
            "timeout 5 curl x",
            126,
            "timeout: curl: network access is not available here\n",
        ),
        (
            "env git status",
            127,
            "env: git: command not found; versions are kept by host\n",
        ),
        (
            "echo a | xargs rg",
            127,
            "xargs: rg: command not found; use grep -r\n",
        ),
        (
            "timeout 5 nosuchprog",
            127,
            "timeout: failed to run command ‘nosuchprog’: No such file or directory\n",
        ),
        (
            "env nosuchprog",
            127,
            "env: ‘nosuchprog’: No such file or directory\n",
        ),
        (
            "echo a | xargs nosuchprog",
            127,
            "xargs: failed to run command ‘nosuchprog’: No such file or directory\n",
        ),
    ];
    for (line, expected_status, expected_stderr) in cases {
        let outcome = run(line, Limits::default(), setup);
        assert_eq!(outcome.status, expected_status, "{line}");
        assert_eq!(
            String::from_utf8_lossy(&outcome.stderr),
            expected_stderr,
            "{line}"
        );
    }
}

#[test]
fn a_name_the_host_starts_is_a_builtin_to_type_and_is_asked_of_the_host_each_time() {
    let line =
        "type grep; command -v grep; grep -c a a.txt; grep -c o b.txt; type shout; shout; echo $?";
    let mut host = world();
    host.add_program("shout", shout);
    host.hand_back_program("grep");
    let mut config = config(&host, Limits::default());
    config.programs.retain(|(name, _)| name != "grep");
    config.programs.push(("grep".to_owned(), ProgramKind::Host));
    config
        .programs
        .push(("shout".to_owned(), ProgramKind::Host));
    let outcome = host.run(line, config);
    assert_eq!(
        String::from_utf8_lossy(&outcome.stdout),
        "grep is a shell builtin\ngrep\n4\n2\nshout is a shell builtin\n3\n"
    );
    let starts = outcome
        .requests
        .iter()
        .filter(|r| r.contains("Start"))
        .count();
    assert_eq!(starts, 3, "each start of a host-started name asks the host");
}

// ---------------------------------------------------------------------------
// The slice and cancel
// ---------------------------------------------------------------------------

#[test]
fn a_slice_hands_control_back_and_cancel_ends_the_line() {
    let limits = Limits {
        slice: 1_000,
        loop_iterations: u64::MAX,
        ..Limits::default()
    };
    let mut machine = Machine::new(
        "while :; do :; done",
        Config {
            limits,
            ..Config::default()
        },
    )
    .unwrap();
    for _ in 0..5 {
        let step = machine.step(Vec::new());
        assert_eq!(step.status, Status::Running);
        assert!(step.requests.is_empty());
    }
    machine.cancel();
    let step = machine.step(Vec::new());
    assert_eq!(step.status, Status::Ended(Fatal::Cancelled, 130));
}

// ---------------------------------------------------------------------------
// Fuzz targets: seeded, a declared number of iterations, the stable compiler
// ---------------------------------------------------------------------------

/// A small seeded generator, so a failure names its seed and repeats.
struct Rng(u64);

impl Rng {
    fn next(&mut self) -> u64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        self.0
    }

    fn below(&mut self, n: usize) -> usize {
        (self.next() % n.max(1) as u64) as usize
    }

    fn pick<'a>(&mut self, items: &[&'a str]) -> &'a str {
        items[self.below(items.len())]
    }
}

const FRAGMENTS: &[&str] = &[
    "echo", " ", "$", "${", "}", "(", ")", "((", "))", "[[", "]]", "'", "\"", "`", "\\", "\n", ";",
    "&", "|", "&&", "||", "<", ">", ">>", "<<", "<<<", "EOF", "<(", ">(", "$(", "$((", "{", ",",
    "..", "*", "?", "[", "]", "!", "#", "=", "+=", "x", "1", "-", "if", "then", "fi", "for", "in",
    "do", "done", "while", "case", "esac", ";;", "function", "a[", "@", ":-", "##", "%%", "//",
    "^^", "~", "\t", "declare", "read", "printf", "%s", "cat", "f()", "{ ", " }", "\u{e9}",
];

/// Iterations of each fuzz target in the gate.
const PARSE_ITERATIONS: u64 = 20_000;
const MACHINE_ITERATIONS: u64 = 1_500;

#[test]
fn the_parser_classifies_any_input_without_panicking() {
    let limits = ParseLimits::default();
    for seed in 1..=PARSE_ITERATIONS {
        let mut rng = Rng(seed.wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1);
        let mut text = String::new();
        let pieces = rng.below(40);
        for _ in 0..pieces {
            if rng.below(8) == 0 {
                text.push(char::from((rng.below(95) + 32) as u8));
            } else {
                text.push_str(rng.pick(FRAGMENTS));
            }
        }
        let result = std::panic::catch_unwind(|| parse(&text, &limits));
        assert!(result.is_ok(), "seed {seed} panicked on {text:?}");
    }
}

const SCRIPTS: &[&str] = &[
    "echo hi",
    "x=$(cat a.txt)",
    "for i in 1 2 3; do echo $i; done",
    "while read -r l; do echo $l; done < a.txt",
    "cat a.txt | sort | uniq -c | head -3",
    "grep -n a *.txt",
    "ls; find . -name '*.txt'",
    "echo $(( RANDOM % 3 ))",
    "printf '%s\\n' \"${arr[@]}\"",
    "arr=(a b c); echo ${#arr[@]}",
    "f() { echo \"$@\"; return 3; }; f a b",
    "cp a.txt c.txt && mv c.txt d.txt; rm -f d.txt",
    "echo x > out.txt; cat out.txt >> out.txt",
    "case $x in a*) echo a;; *) echo other;; esac",
    "[[ -f a.txt ]] && echo yes",
    "set -e; false; echo no",
    "read x <<< \"$(cat b.txt)\"; echo $x",
    "echo {1..5} | wc -w",
    "cat <(echo procsub)",
    "mkdir -p d/e; touch d/e/f; ls -R d",
    "sed -n 1p a.txt",
    "cd /work && pwd",
];

/// A host that answers truly, with an error, or with junk, at random.
fn random_reply(rng: &mut Rng, host: &mut MemoryHost, request: &Request) -> Reply {
    match rng.below(6) {
        0 => Reply::Error(shell::machine::HostError::PermissionDenied),
        1 => Reply::Data {
            bytes: (0..rng.below(64)).map(|_| rng.below(256) as u8).collect(),
            eof: rng.below(2) == 0,
        },
        2 => match request {
            Request::List { .. } => Reply::Entries {
                entries: Vec::new(),
                next: match rng.below(3) {
                    0 => None,
                    _ => Some(
                        (0..rng.below(4))
                            .map(|_| (b'a' + rng.below(3) as u8) as char)
                            .collect(),
                    ),
                },
            },
            _ => Reply::Done,
        },
        _ => host.answer(request),
    }
}

#[test]
fn the_machine_ends_under_any_replies_without_panicking() {
    let limits = Limits {
        memory_bytes: 4 << 20,
        loop_iterations: 2_000,
        function_depth: 32,
        slice: 500,
        ..Limits::default()
    };
    let mut started = 0u64;
    let mut asked = 0u64;
    for seed in 1..=MACHINE_ITERATIONS {
        let mut rng = Rng(seed.wrapping_mul(0x2545_F491_4F6C_DD1D) | 1);
        let mut text = String::new();
        for index in 0..1 + rng.below(4) {
            if index > 0 {
                text.push_str(rng.pick(&["; ", "\n", " | ", " && ", " || "]));
            }
            text.push_str(rng.pick(SCRIPTS));
        }
        let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let mut host = world();
            let config = config(&host, limits);
            let Ok(mut machine) = Machine::new(&text, config) else {
                return true;
            };
            started += 1;
            let mut replies = Vec::new();
            for _ in 0..20_000 {
                let step = machine.step(std::mem::take(&mut replies));
                for (key, request) in step.requests {
                    asked += 1;
                    let reply = random_reply(&mut rng, &mut host, &request);
                    replies.push((key, reply));
                }
                if step.status != Status::Running {
                    return true;
                }
            }
            false
        }));
        match outcome {
            Ok(ended) => assert!(ended, "seed {seed} did not end: {text:?}"),
            Err(_) => panic!("seed {seed} panicked on {text:?}"),
        }
    }
    // The target is only worth its iterations if the lines start and ask.
    assert!(
        started * 10 >= MACHINE_ITERATIONS * 9,
        "{started} of {MACHINE_ITERATIONS} lines started"
    );
    assert!(asked >= MACHINE_ITERATIONS * 2, "{asked} requests asked");
}

#[test]
fn a_program_writing_into_a_pipe_hands_control_back_within_its_slice() {
    let host = world();
    let slice = 100;
    let limits = Limits {
        slice,
        ..Limits::default()
    };
    for line in ["seq 1 2000000 | wc -l", "seq 1 300000 | nl | wc -l"] {
        let mut machine = Machine::new(line, config(&host, limits)).unwrap();
        let mut steps = 0;
        while matches!(machine.step(Vec::new()).status, Status::Running) {
            steps += 1;
            assert!(steps < 100_000, "{line} never ended");
        }
        assert!(steps > 1, "{line} ran in one step");
    }
    let mut machine = Machine::new("seq 1 2000000", config(&host, limits)).unwrap();
    let bound = (slice as usize + 1) * 8192;
    loop {
        let step = machine.step(Vec::new());
        let written: usize = step.output.iter().map(|(_, bytes)| bytes.len()).sum();
        assert!(written <= bound, "one step wrote {written} bytes");
        if !matches!(step.status, Status::Running) {
            break;
        }
    }
    let mut machine = Machine::new("seq 1 1000000000000 | wc -l", config(&host, limits)).unwrap();
    for _ in 0..3 {
        assert_eq!(machine.step(Vec::new()).status, Status::Running);
    }
    machine.cancel();
    assert!(matches!(
        machine.step(Vec::new()).status,
        Status::Ended(Fatal::Cancelled, _)
    ));
}

#[test]
fn every_library_program_hands_control_back_within_its_slice() {
    let host = world();
    let limits = Limits {
        slice: 100,
        ..Limits::default()
    };
    let mut in_one_step = Vec::new();
    for program in [
        "cat",
        "tr 0 1",
        "sort",
        "grep 0",
        "sed s/0/1/",
        "head -c 7000000",
        "tail -c 1",
    ] {
        let line = format!("printf %08000000d 0 | {program}");
        let steps = steps_to_end(&line, config(&host, limits));
        if steps <= 1 {
            in_one_step.push(program);
        }
    }
    assert!(in_one_step.is_empty(), "ran in one step: {in_one_step:?}");
}

#[test]
fn a_program_reading_a_here_string_hands_control_back_within_its_slice() {
    let host = world();
    let limits = Limits {
        slice: 10,
        ..Limits::default()
    };
    let assign = "x=$(printf %08000000d 0)";
    let alone = steps_to_end(assign, config(&host, limits));
    let mut within_the_assignment = Vec::new();
    for line in [
        format!("{assign}; cat <<<\"$x\""),
        format!("{assign}; tr 0 1 <<<\"$x\""),
        format!("{assign}; sort <<<\"$x\""),
        format!("{assign}; grep 0 <<<\"$x\""),
        format!("{assign}; sed s/0/1/ <<<\"$x\""),
        format!("{assign}; head -c 7000000 <<<\"$x\""),
        format!("{assign}; tail -c 1 <<<\"$x\""),
        format!("{assign}; cat <<EOF\n$x\nEOF\n"),
    ] {
        let steps = steps_to_end(&line, config(&host, limits));
        if steps <= alone + 2 {
            within_the_assignment.push((line.replace(assign, "x=..."), alone, steps));
        }
    }
    assert!(
        within_the_assignment.is_empty(),
        "(line, steps of the assignment alone, steps): {within_the_assignment:?}"
    );
}

/// The steps a line takes to end over a host that is never asked, and that it ends with 0.
fn steps_to_end(line: &str, config: Config) -> usize {
    let mut machine = Machine::new(line, config).unwrap();
    let mut steps = 0;
    loop {
        let step = machine.step(Vec::new());
        steps += 1;
        assert!(step.requests.is_empty(), "{line} asked the host");
        if !matches!(step.status, Status::Running) {
            assert_eq!(step.status, Status::Done(0), "{line}");
            return steps;
        }
        assert!(steps < 100_000, "{line} never ended");
    }
}

#[test]
fn a_lastpipe_stage_that_stops_reading_ends_its_writer() {
    for (line, stdout) in [
        (
            "shopt -s lastpipe; seq 1 200000 | head -1; echo ${PIPESTATUS[@]}",
            "1\n141 0\n",
        ),
        (
            "shopt -s lastpipe; seq 1 200000 | true; echo ${PIPESTATUS[@]}",
            "141 0\n",
        ),
        (
            "shopt -s lastpipe; seq 1 200000 | while read l; do :; done; echo ${PIPESTATUS[@]}",
            "0 0\n",
        ),
        (
            "shopt -s lastpipe; seq 1 200000 | { read a; x=$a; }; echo ${PIPESTATUS[@]} $x",
            "141 0 1\n",
        ),
    ] {
        let outcome = run(line, Limits::default(), |_| {});
        assert_eq!(outcome.ended, None, "{line}");
        assert_eq!(String::from_utf8(outcome.stdout).unwrap(), stdout, "{line}");
        assert_eq!(outcome.status, 0, "{line}");
    }
}

#[test]
fn grep_q_and_m_stop_reading_a_pipe_at_their_answer() {
    for (line, stdout) in [
        ("seq 1 200000 | grep -q 5; echo ${PIPESTATUS[@]}", "141 0\n"),
        (
            "seq 1 200000 | grep -m1 5; echo ${PIPESTATUS[@]}",
            "5\n141 0\n",
        ),
        (
            "seq 1 200000 | grep -m2 5; echo ${PIPESTATUS[@]}",
            "5\n15\n141 0\n",
        ),
        ("seq 1 10 | grep -q 5; echo ${PIPESTATUS[@]}", "0 0\n"),
        (
            "seq 1 200000 | grep -l -m1 5; echo ${PIPESTATUS[@]}",
            "(standard input)\n0 0\n",
        ),
        (
            "seq 1 200000 | grep -L -m1 5; echo ${PIPESTATUS[@]}",
            "0 0\n",
        ),
        (
            "shopt -s lastpipe; seq 1 200000 | grep -q 5; echo ${PIPESTATUS[@]}",
            "141 0\n",
        ),
    ] {
        let outcome = run(line, Limits::default(), |_| {});
        assert_eq!(outcome.ended, None, "{line}");
        assert_eq!(String::from_utf8(outcome.stdout).unwrap(), stdout, "{line}");
    }
}

#[test]
fn grep_q_reads_a_bounded_number_of_chunks_whatever_its_writer_has_left() {
    // With a slice of 1 each chunk read is a step, so the steps count the chunks.
    let host = world();
    let limits = Limits {
        slice: 1,
        ..Limits::default()
    };
    for line in [
        "seq 1 1000000000000 | grep -q 5",
        "seq 1 1000000000000 | grep -m3 5 >/dev/null",
        "seq 1 1000000000000 | grep -m2 -A1 -c 5 >/dev/null",
    ] {
        let steps = steps_to_end(line, config(&host, limits));
        assert!(steps < 20, "{line} took {steps} steps");
    }
}

#[test]
fn grep_m_matches_a_line_that_spans_two_chunks_whole() {
    let x = "x=$(printf %070000d 0); f() { echo a; echo \"${x}5\"; echo b5; }";
    for (line, stdout) in [
        (format!("{x}; f | grep -m1 5 | wc -c"), "70002\n"),
        (format!("{x}; f | grep -m1 -c 5"), "1\n"),
        (format!("{x}; f | grep -m2 -o 5"), "5\n5\n"),
        ("printf '1\\n25' | grep -m1 5".to_owned(), "25\n"),
        ("printf '1\\n25' | grep -q 5; echo $?".to_owned(), "0\n"),
    ] {
        let outcome = run(&line, Limits::default(), |_| {});
        assert_eq!(outcome.ended, None, "{line}");
        assert_eq!(String::from_utf8(outcome.stdout).unwrap(), stdout, "{line}");
    }
}

#[test]
fn list_all_respects_the_memory_budget() {
    let mut host = MemoryHost::new();
    host.add_dir("/big");
    for i in 0..200 {
        host.add_file(&format!("/big/entry_{i:04}_with_a_long_name.txt"), b"x");
    }
    let limits = Limits {
        memory_bytes: 512,
        ..Limits::default()
    };
    for line in ["ls -r /big >/dev/null", "echo /big/* >/dev/null"] {
        let mut cfg = config(&host, limits);
        cfg.cwd = "/big".to_owned();
        let outcome = host.run(line, cfg);
        assert_eq!(
            outcome.ended,
            Some(Fatal::Budget(BudgetKey::MemoryBytes, 512)),
            "{line}: expected memory budget stop, got ended={:?} status={}",
            outcome.ended,
            outcome.status
        );
    }
}

#[test]
fn pipeline_stages_keep_their_own_substitution_status() {
    let line = "x=$(cat a.txt >/dev/null; exit 7) | y=$(exit 3); echo \"${PIPESTATUS[@]}\"";
    let normal = run(line, Limits::default(), |_| {});
    let reversed = run(line, Limits::default(), |host| host.reverse_replies = true);
    assert_eq!(String::from_utf8(normal.stdout).unwrap(), "7 3\n");
    assert_eq!(String::from_utf8(reversed.stdout).unwrap(), "7 3\n");

    let trace = run(
        "set -x; x=$(cat a.txt >/dev/null) | y=$(cat b.txt >/dev/null)",
        Limits::default(),
        |_| {},
    );
    let stderr = String::from_utf8(trace.stderr).unwrap();
    assert!(
        !stderr.contains("+++"),
        "sibling pipeline substitutions inflated each other's xtrace depth:\n{stderr}"
    );
}

#[test]
fn a_command_word_is_looked_up_after_a_function_and_a_builtin() {
    let mut host = MemoryHost::new();
    host.add_dir("/work/sub");
    host.add_executable("/work/echo", b"echo from-file\n");
    host.add_executable("/work/myfn", b"echo from-file\n");
    host.add_executable("/work/hostcmd", b"echo from-file\n");
    host.add_executable("/work/curl", b"echo from-file\n");
    host.add_executable("/work/tool", b"echo from-work\n");
    host.add_executable("/work/sub/tool", b"echo from-sub\n");
    host.add_executable("/alt/tool", b"echo from-alt\n");
    host.add_executable("/bin/tool", b"echo from-bin\n");
    host.add_program_without_input("hostcmd", |_, _| (b"from-host\n".to_vec(), Vec::new(), 0));
    host.refuse_program("curl", 126, "network access is not available");

    let run_with = |host: &mut MemoryHost, line: &str| {
        let mut cfg = config(host, Limits::default());
        cfg.cwd = "/work".to_owned();
        cfg.env.push(("PATH".to_owned(), "/bin".to_owned()));
        cfg.programs
            .push(("hostcmd".to_owned(), shell::machine::ProgramKind::Host));
        host.run(line, cfg)
    };

    // Function beats file; builtin beats file; host program & refused curl send no Lookup.
    let out = run_with(
        &mut host,
        "PATH=/work:/bin; myfn() { echo from-fn; }; myfn; echo from-builtin; hostcmd; curl; echo $?",
    );
    assert_eq!(
        String::from_utf8(out.stdout).unwrap(),
        "from-fn\nfrom-builtin\nfrom-host\n126\n"
    );
    assert!(
        !out.requests.iter().any(|r| r.contains("Lookup")),
        "expected no Lookup for fn/builtin/host/curl: {:?}",
        out.requests
    );

    // Prefix assignment of PATH searches only that PATH for that command.
    let prefix = run_with(&mut host, "PATH=/alt tool");
    assert_eq!(String::from_utf8(prefix.stdout).unwrap(), "from-alt\n");
    assert!(
        prefix
            .requests
            .iter()
            .any(|r| r.contains("Lookup { candidates: [\"/alt/tool\"]")),
        "{:?}",
        prefix.requests
    );

    // Empty component, empty PATH, unset PATH, relative component after cd, deduplication.
    let empty_comp = run_with(&mut host, "PATH=:/bin::/bin:/alt: tool");
    assert!(
        empty_comp
            .requests
            .iter()
            .any(|r| r
                .contains("Lookup { candidates: [\"/work/tool\", \"/bin/tool\", \"/alt/tool\"]")),
        "{:?}",
        empty_comp.requests
    );
    let empty_path = run_with(&mut host, "PATH= tool");
    assert!(
        empty_path
            .requests
            .iter()
            .any(|r| r.contains("Lookup { candidates: [\"/work/tool\"]")),
        "{:?}",
        empty_path.requests
    );
    let unset_path = run_with(&mut host, "unset PATH; tool");
    assert!(
        unset_path
            .requests
            .iter()
            .any(|r| r.contains("Lookup { candidates: [\"/work/tool\"]")),
        "{:?}",
        unset_path.requests
    );
    let rel = run_with(&mut host, "cd /work; PATH=sub:/bin tool");
    assert_eq!(String::from_utf8(rel.stdout).unwrap(), "from-sub\n");
    assert!(
        rel.requests
            .iter()
            .any(|r| r.contains("Lookup { candidates: [\"/work/sub/tool\", \"/bin/tool\"]")),
        "{:?}",
        rel.requests
    );

    // command -p uses config.default_path even after PATH changed.
    let cmd_p = run_with(&mut host, "PATH=/alt; command -p tool");
    assert_eq!(String::from_utf8(cmd_p.stdout).unwrap(), "from-bin\n");
    assert!(
        cmd_p
            .requests
            .iter()
            .any(|r| r.contains("Lookup { candidates: [\"/bin/tool\"]")),
        "{:?}",
        cmd_p.requests
    );

    // Slash word names one candidate and sends no Start.
    let slash = run_with(&mut host, "./sub/tool");
    assert_eq!(String::from_utf8(slash.stdout).unwrap(), "from-sub\n");
    assert!(
        slash
            .requests
            .iter()
            .any(|r| r.contains("Lookup { candidates: [\"/work/sub/tool\"]")),
        "{:?}",
        slash.requests
    );
    assert!(
        !slash.requests.iter().any(|r| r.contains("Start {")),
        "{:?}",
        slash.requests
    );
}

#[test]
fn the_candidates_of_a_lookup_are_held_against_the_memory_budget() {
    // 1,000 distinct components and a 200-byte name form about 207 KB of candidates from a
    // line of about 8 KB, so the candidates alone pass a 64 KiB budget.
    let path: Vec<String> = (0..1000).map(|i| format!("/d{i:04}")).collect();
    let path = path.join(":");
    let name = "t".repeat(200);
    let small = Limits {
        memory_bytes: 64 << 10,
        ..Limits::default()
    };
    for line in [
        format!("PATH={path}; {name}"),
        format!("PATH={path}; type {name}"),
    ] {
        let outcome = run(&line, small, |_| {});
        assert_eq!(
            outcome.ended,
            Some(Fatal::Budget(BudgetKey::MemoryBytes, 64 << 10)),
            "status {}",
            outcome.status
        );
        assert!(
            !outcome.requests.iter().any(|r| r.contains("Lookup {")),
            "the candidates are refused before they are sent"
        );
    }

    // Under a budget that holds one lookup's candidates but not ten, ten lookups run: each
    // lookup's candidates are given back once it is answered.
    let one = Limits {
        memory_bytes: 512 << 10,
        ..Limits::default()
    };
    let outcome = run(
        &format!("PATH={path}; for i in 1 2 3 4 5 6 7 8 9 10; do {name}; done; echo $?"),
        one,
        |_| {},
    );
    assert_eq!(outcome.ended, None, "status {}", outcome.status);
    assert_eq!(String::from_utf8(outcome.stdout).unwrap(), "127\n");
    assert_eq!(
        outcome
            .requests
            .iter()
            .filter(|r| r.contains("Lookup {"))
            .count(),
        10
    );

    // The same holds for `type`, which looks up every runnable candidate.
    let outcome = run(
        &format!("PATH={path}; for i in 1 2 3 4 5 6 7 8 9 10; do type {name}; done"),
        one,
        |_| {},
    );
    assert_eq!(outcome.ended, None, "status {}", outcome.status);
    assert_eq!(
        outcome
            .requests
            .iter()
            .filter(|r| r.contains("Lookup {"))
            .count(),
        10
    );
}

#[test]
fn type_command_which_and_hash_report_what_a_command_would_run() {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_executable("/first/tool", b"echo 1\n");
    host.add_executable("/second/tool", b"echo 2\n");
    host.add_executable("/first/echo", b"echo file-echo\n");
    host.add_file("/first/nobit", b"echo no\n");
    host.add_executable("/work/local.sh", b"echo local\n");

    let mut cfg = config(&host, Limits::default());
    cfg.cwd = "/work".to_owned();
    cfg.env
        .push(("PATH".to_owned(), "/first:/second:/first".to_owned()));

    let script = concat!(
        "f() { :; }\n",
        "type tool; echo s1=$?\n",
        "type -t tool; echo s2=$?\n",
        "type -p tool; echo s3=$?\n",
        "type -P tool; echo s4=$?\n",
        "type -a tool; echo s5=$?\n",
        "type -P echo; echo s6=$?\n",
        "type -a echo; echo s7=$?\n",
        "type ./local.sh; type -p ./local.sh; command -v ./local.sh; which ./local.sh\n",
        "command -v tool; command -V tool\n",
        "which tool; echo w1=$?; which echo; echo w2=$?; which nobit; echo w3=$?\n",
        "type nobit 2>/dev/null; echo nb=$?\n",
        "hash; echo h0=$?\n",
        "hash tool; echo h1=$?\n",
        "hash echo; echo h2=$?\n",
        "hash f; echo h3=$?\n",
        "hash -t tool; echo h4=$?\n",
        "hash -t missing 2>&1; echo h5=$?\n",
        "hash missing 2>&1; echo h6=$?\n",
        "hash -r; echo h7=$?\n",
    );
    let out = host.run(script, cfg);
    let stdout = String::from_utf8(out.stdout).unwrap();
    let stderr = String::from_utf8(out.stderr).unwrap();
    assert!(stdout.contains("tool is /first/tool\ns1=0\n"), "{stdout}");
    assert!(stdout.contains("file\ns2=0\n"), "{stdout}");
    assert!(stdout.contains("/first/tool\ns3=0\n"), "{stdout}");
    assert!(stdout.contains("/first/tool\ns4=0\n"), "{stdout}");
    // type -a deduplicates repeated /first on PATH.
    assert!(
        stdout.contains("tool is /first/tool\ntool is /second/tool\ns5=0\n"),
        "{stdout}"
    );
    assert!(stdout.contains("/first/echo\ns6=0\n"), "{stdout}");
    assert!(
        stdout.contains("echo is a shell builtin\necho is /first/echo\ns7=0\n"),
        "{stdout}"
    );
    assert!(
        stdout.contains("./local.sh is ./local.sh\n./local.sh\n./local.sh\n./local.sh\n"),
        "{stdout}"
    );
    assert!(
        stdout.contains("/first/tool\ntool is /first/tool\n"),
        "{stdout}"
    );
    assert!(
        stdout.contains("/first/tool\nw1=0\n/first/echo\nw2=0\nw3=1\n"),
        "{stdout}"
    );
    assert!(stdout.contains("nb=1\n"), "{stdout}");
    assert!(
        stdout.contains("hash: hash table empty\nh0=0\n"),
        "{stdout}"
    );
    assert!(stdout.contains("h1=0\nh2=0\nh3=0\n"), "{stdout}");
    assert!(stdout.contains("/first/tool\nh4=0\n"), "{stdout}");
    assert!(
        stdout.contains("hash: missing: not found\nh5=1\n"),
        "{stdout}"
    );
    assert!(
        stdout.contains("hash: missing: not found\nh6=1\n"),
        "{stdout}"
    );
    assert!(stdout.contains("h7=0\n"), "{stdout}");
    assert!(stderr.is_empty(), "unexpected stderr: {stderr}");
}

/// Run `source` on a host that misses every `Start` and answers every `Lookup` with `refusal`.
fn run_refused_lookup(source: &str, refusal: &Reply) -> (i32, String) {
    use shell::machine::HostError;
    use shell::programs;

    let cfg = Config {
        cwd: "/work".to_owned(),
        env: vec![("PATH".to_owned(), "/w".to_owned())],
        programs: programs::NAMES
            .iter()
            .map(|n| ((*n).to_owned(), ProgramKind::Library))
            .collect(),
        ..Config::default()
    };
    let mut m = Machine::with_library(source, cfg, Some(programs::run_boxed)).unwrap();
    let mut replies = Vec::new();
    let mut stdout = Vec::new();
    loop {
        let step = m.step(std::mem::take(&mut replies));
        for (stream, bytes) in step.output {
            if stream == shell::machine::Stream::Stdout {
                stdout.extend_from_slice(&bytes);
            }
        }
        match step.status {
            Status::Running => {
                for (key, req) in step.requests {
                    let reply = match req {
                        Request::Start { .. } => Reply::Error(HostError::NotFound),
                        Request::Lookup { .. } => refusal.clone(),
                        _ => Reply::Done,
                    };
                    replies.push((key, reply));
                }
            }
            Status::Done(code) | Status::Ended(_, code) => {
                return (code, String::from_utf8_lossy(&stdout).into_owned());
            }
        }
    }
}

#[test]
fn type_command_which_and_hash_say_a_refused_lookup_was_refused() {
    use shell::machine::HostError;

    let script = concat!(
        "type s.sh 2>&1; echo t=$?\n",
        "type -t s.sh 2>&1; echo tt=$?\n",
        "type -P s.sh 2>&1; echo tp=$?\n",
        "type -a echo 2>&1; echo ta=$?\n",
        "command -v s.sh 2>&1; echo cv=$?\n",
        "command -V s.sh 2>&1; echo cw=$?\n",
        "which s.sh 2>&1; echo w=$?\n",
        "hash -t s.sh 2>&1; echo ht=$?\n",
        "hash s.sh 2>&1; echo h=$?\n",
    );
    let refusals = [
        (
            Reply::Refused {
                status: 126,
                message: "Permission denied".to_owned(),
            },
            "Permission denied",
        ),
        (Reply::Error(HostError::Io), "Input/output error"),
    ];
    for (refusal, words) in &refusals {
        let (status, stdout) = run_refused_lookup(script, refusal);
        assert_eq!(status, 0, "{stdout}");
        assert!(!stdout.contains("not found"), "{stdout}");
        for (command, marker) in [
            ("type", "t=1"),
            ("type", "tt=1"),
            ("type", "tp=1"),
            ("command", "cv=1"),
            ("command", "cw=1"),
            ("which", "w=1"),
            ("hash", "ht=1"),
            ("hash", "h=1"),
        ] {
            let said = format!("{command}: s.sh: {words}\n{marker}\n");
            assert!(stdout.contains(&said), "{said:?} in {stdout}");
        }
        // A builtin found before the lookup keeps its line and status; the refusal is said after it.
        let said = format!("echo is a shell builtin\nbash: line 4: type: echo: {words}\nta=0\n");
        assert!(stdout.contains(&said), "{said:?} in {stdout}");
    }
}

#[test]
fn xargs_env_and_timeout_resolve_a_command_as_a_line_does() {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_executable("/work/s.sh", b"echo \"A=$A args=$*\"\n");

    let run_with = |host: &mut MemoryHost, line: &str| {
        let mut cfg = config(host, Limits::default());
        cfg.cwd = "/work".to_owned();
        cfg.env.push(("PATH".to_owned(), "/bin".to_owned()));
        host.run(line, cfg)
    };

    let env_out = run_with(&mut host, "env A=1 ./s.sh hi");
    assert_eq!(
        env_out.status,
        0,
        "stderr: {:?}",
        String::from_utf8_lossy(&env_out.stderr)
    );
    assert_eq!(String::from_utf8(env_out.stdout).unwrap(), "A=1 args=hi\n");
    assert!(
        env_out
            .requests
            .iter()
            .any(|r| r.contains("Lookup { candidates: [\"/work/s.sh\"]"))
    );
    assert!(
        env_out
            .requests
            .iter()
            .any(|r| r.contains("Execute { path: \"/work/s.sh\""))
    );

    let xargs_out = run_with(&mut host, "printf 'one two\\n' | xargs ./s.sh");
    assert_eq!(
        xargs_out.status,
        0,
        "stderr: {:?}",
        String::from_utf8_lossy(&xargs_out.stderr)
    );
    assert_eq!(
        String::from_utf8(xargs_out.stdout).unwrap(),
        "A= args=one two\n"
    );
    assert!(
        xargs_out
            .requests
            .iter()
            .any(|r| r.contains("Execute { path: \"/work/s.sh\""))
    );

    let timeout_out = run_with(&mut host, "timeout 5 ./s.sh ok");
    assert_eq!(
        timeout_out.status,
        0,
        "stderr: {:?}",
        String::from_utf8_lossy(&timeout_out.stderr)
    );
    assert_eq!(
        String::from_utf8(timeout_out.stdout).unwrap(),
        "A= args=ok\n"
    );
    assert!(
        timeout_out
            .requests
            .iter()
            .any(|r| r.contains("Execute { path: \"/work/s.sh\"")
                && r.contains("timeout_ms: Some(5000)")),
        "{:?}",
        timeout_out.requests
    );

    // find -exec stays refused.
    let find_out = run_with(&mut host, "find /work -exec ./s.sh {} \\;");
    assert_ne!(find_out.status, 0);

    // Trailing slash on a regular file is 126 Not a directory, not executable, and bash refuses it too.
    let slash_out = run_with(&mut host, "./s.sh/");
    assert_eq!(slash_out.status, 126);
    assert!(
        String::from_utf8_lossy(&slash_out.stderr).contains("Not a directory"),
        "{:?}",
        String::from_utf8_lossy(&slash_out.stderr)
    );
    let type_slash = run_with(&mut host, "type ./s.sh/");
    assert_eq!(type_slash.status, 1);
    let bash_slash = run_with(&mut host, "bash ./s.sh/");
    assert_eq!(bash_slash.status, 126);
    assert!(
        String::from_utf8_lossy(&bash_slash.stderr).contains("Not a directory"),
        "{:?}",
        String::from_utf8_lossy(&bash_slash.stderr)
    );

    // Bare `..` never lexically collapses a PATH component to execute a regular file.
    let dotdot_out = run_with(&mut host, "PATH=/work/s.sh/anything ..");
    assert_eq!(dotdot_out.status, 127);

    // hash -l with no operands prints nothing and exits 0.
    let hash_l = run_with(&mut host, "hash -l");
    assert_eq!(hash_l.status, 0);
    assert!(hash_l.stdout.is_empty());

    // refused_programs (e.g. curl) are never reported on PATH by type/which/command/hash.
    host.add_executable("/work/curl", b"echo no\n");
    let mut cfg = config(&host, Limits::default());
    cfg.cwd = "/work".to_owned();
    cfg.env.push(("PATH".to_owned(), "/work:/bin".to_owned()));
    cfg.refused_programs = vec!["curl".to_owned()];
    let refused_queries = host.run(
        "type curl 2>/dev/null; echo t=$?; which curl; echo w=$?; command -v curl; echo c=$?; hash -t curl 2>/dev/null; echo h=$?",
        cfg,
    );
    assert_eq!(
        String::from_utf8(refused_queries.stdout).unwrap(),
        "t=1\nw=1\nc=1\nh=1\n"
    );
    assert!(
        !refused_queries
            .requests
            .iter()
            .any(|r| r.contains("Lookup")),
        "{:?}",
        refused_queries.requests
    );
}

#[test]
fn execute_timed_out_marks_timeout_bounds_reached() {
    use shell::machine::{EntryKind, LookupEntry, Machine, Reply, Request, Status};
    use shell::programs;

    let run_timed = |source: &str| -> (i32, String, String, usize) {
        let cfg = Config {
            cwd: "/work".to_owned(),
            env: vec![("PATH".to_owned(), "/bin".to_owned())],
            programs: programs::NAMES
                .iter()
                .map(|n| ((*n).to_owned(), ProgramKind::Library))
                .collect(),
            ..Config::default()
        };
        let mut m = Machine::with_library(source, cfg, Some(programs::run_boxed)).unwrap();
        let mut replies = Vec::new();
        let mut stdout = Vec::new();
        let mut stderr = Vec::new();
        let mut exec_count = 0usize;
        loop {
            let step = m.step(std::mem::take(&mut replies));
            for (stream, bytes) in step.output {
                match stream {
                    shell::machine::Stream::Stdout => stdout.extend_from_slice(&bytes),
                    shell::machine::Stream::Stderr => stderr.extend_from_slice(&bytes),
                }
            }
            match step.status {
                Status::Running => {
                    for (key, req) in step.requests {
                        let reply = match req {
                            Request::Lookup { .. } => Reply::Found {
                                entries: vec![LookupEntry {
                                    index: 0,
                                    kind: EntryKind::File,
                                    executable: true,
                                    readable: true,
                                }],
                            },
                            Request::Execute { .. } => {
                                exec_count += 1;
                                Reply::TimedOut
                            }
                            _ => Reply::Done,
                        };
                        replies.push((key, reply));
                    }
                }
                Status::Done(code) | Status::Ended(_, code) => {
                    return (
                        code,
                        String::from_utf8_lossy(&stdout).into_owned(),
                        String::from_utf8_lossy(&stderr).into_owned(),
                        exec_count,
                    );
                }
            }
        }
    };

    let (rc_kill, _, _, _) = run_timed("timeout -s KILL 1 ./hang.sh");
    assert_eq!(rc_kill, 137);
    let (rc_pres, _, _, _) = run_timed("timeout --preserve-status 1 ./hang.sh");
    assert_eq!(rc_pres, 143);
    let (rc_verb, _, err_verb, _) = run_timed("timeout -v 1 ./hang.sh");
    assert_eq!(rc_verb, 124);
    assert!(err_verb.contains("sending signal TERM"), "{err_verb}");
    let (rc_xargs, _, _, execs) =
        run_timed("printf 'a\\nb\\nc\\n' | timeout 1 xargs -n1 ./hang.sh");
    assert_eq!(rc_xargs, 124);
    assert_eq!(execs, 1);
}

/// A host whose every `Execute` spends `cost` milliseconds of its clock, or is ended at its
/// `timeout_ms` when that is less, and whose clock answers `Value { Clock }`.
fn run_charged(source: &str, cost: u64) -> (i32, usize, usize, Vec<String>) {
    use shell::machine::{EntryKind, HostError, LookupEntry, ValueKind};
    use shell::programs;

    let cfg = Config {
        cwd: "/work".to_owned(),
        env: vec![("PATH".to_owned(), "/bin".to_owned())],
        programs: programs::NAMES
            .iter()
            .map(|n| ((*n).to_owned(), ProgramKind::Library))
            .collect(),
        ..Config::default()
    };
    let mut m = Machine::with_library(source, cfg, Some(programs::run_boxed)).unwrap();
    let mut replies = Vec::new();
    let (mut clock, mut started, mut finished) = (0u64, 0usize, 0usize);
    let mut asked = Vec::new();
    loop {
        let step = m.step(std::mem::take(&mut replies));
        match step.status {
            Status::Running => {
                for (key, req) in step.requests {
                    asked.push(format!("{req:?}"));
                    let reply = match req {
                        Request::Start { .. } => Reply::Error(HostError::NotFound),
                        Request::Lookup { .. } => Reply::Found {
                            entries: vec![LookupEntry {
                                index: 0,
                                kind: EntryKind::File,
                                executable: true,
                                readable: true,
                            }],
                        },
                        Request::Value {
                            kind: ValueKind::Clock,
                        } => Reply::Text(clock.to_string()),
                        Request::Execute { timeout_ms, .. } => {
                            started += 1;
                            match timeout_ms {
                                Some(left) if left < cost => {
                                    clock += left;
                                    Reply::TimedOut
                                }
                                _ => {
                                    clock += cost;
                                    Reply::Started { input: false }
                                }
                            }
                        }
                        Request::Feed { .. } => {
                            finished += 1;
                            Reply::Output {
                                stdout: Vec::new(),
                                stderr: Vec::new(),
                                status: Some(0),
                            }
                        }
                        _ => Reply::Done,
                    };
                    replies.push((key, reply));
                }
            }
            Status::Done(code) | Status::Ended(_, code) => return (code, started, finished, asked),
        }
    }
}

#[test]
fn timeout_charges_the_time_each_started_call_spent() {
    // 4 calls of 600 ms under 1 s: the first ends at 600, the second is given 400 and cut there.
    let (rc, started, finished, _) = run_charged(
        "printf '1\\n2\\n3\\n4\\n' | timeout 1 xargs -n1 ./s.sh",
        600,
    );
    assert_eq!((rc, started, finished), (124, 2, 1));

    // Two calls spend 1.2 s exactly: nothing is left, so no third call starts.
    let (rc, started, finished, _) = run_charged(
        "printf '1\\n2\\n3\\n4\\n' | timeout 1.2 xargs -n1 ./s.sh",
        600,
    );
    assert_eq!((rc, started, finished), (124, 2, 2));

    // A /bin tool by its bare word is charged the same way.
    let (rc, started, finished, asked) =
        run_charged("printf '1\\n2\\n3\\n' | timeout 1 xargs -n1 tool", 600);
    assert_eq!((rc, started, finished), (124, 2, 1));
    assert!(
        asked
            .iter()
            .any(|r| r.contains("Execute { path: \"/bin/tool\"")),
        "{asked:?}"
    );

    // Calls that fit run to the end; with no `timeout` the clock is never read.
    let (rc, started, finished, _) =
        run_charged("printf '1\\n2\\n3\\n' | timeout 2 xargs -n1 ./s.sh", 600);
    assert_eq!((rc, started, finished), (0, 3, 3));
    let (rc, started, finished, asked) =
        run_charged("printf '1\\n2\\n3\\n4\\n' | xargs -n1 ./s.sh", 600);
    assert_eq!((rc, started, finished), (0, 4, 4));
    assert!(!asked.iter().any(|r| r.contains("Clock")), "{asked:?}");
}

#[test]
fn which_finds_a_shell_word_and_type_names_it_a_builtin() {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_executable("/bin/grep", b"echo from-file\n");
    host.add_executable("/bin/cd", b"echo from-file\n");
    let make = |host: &MemoryHost| {
        let mut cfg = config(host, Limits::default());
        cfg.env.push(("PATH".to_owned(), "/bin".to_owned()));
        cfg
    };

    let script = concat!(
        "type grep; echo t1=$?\n",
        "type -t grep; echo t2=$?\n",
        "type -a grep; echo t3=$?\n",
        "type -P grep; echo t4=$?\n",
        "command -v grep; echo c1=$?\n",
        "which grep; echo w1=$?\n",
        "which cd; echo w2=$?\n",
        "PATH=/nowhere which grep; echo w3=$?\n",
    );
    let out = host.run(script, make(&host));
    let stdout = String::from_utf8(out.stdout).unwrap();
    assert_eq!(
        stdout,
        concat!(
            "grep is a shell builtin\nt1=0\n",
            "builtin\nt2=0\n",
            "grep is a shell builtin\ngrep is /bin/grep\nt3=0\n",
            "/bin/grep\nt4=0\n",
            "grep\nc1=0\n",
            "/bin/grep\nw1=0\n",
            "/bin/cd\nw2=0\n",
            "w3=1\n",
        )
    );

    // A bare word of the shell is the shell's own: no Lookup and no Execute.
    let bare = host.run("echo a | grep a", make(&host));
    assert_eq!(String::from_utf8(bare.stdout).unwrap(), "a\n");
    assert!(
        !bare
            .requests
            .iter()
            .any(|r| r.contains("Lookup") || r.contains("Execute")),
        "{:?}",
        bare.requests
    );

    // With its slash the word is the file at that path, started by one Execute.
    let slashed = host.run("/bin/grep a", make(&host));
    let executes = slashed
        .requests
        .iter()
        .filter(|r| r.contains("Execute { path: \"/bin/grep\""))
        .count();
    assert_eq!(executes, 1, "{:?}", slashed.requests);

    // A machine handed tables without the word looks it up once and runs the file on PATH.
    let mut trimmed = make(&host);
    trimmed.programs.retain(|(name, _)| name != "grep");
    let looked = host.run("grep a", trimmed);
    let lookups = looked
        .requests
        .iter()
        .filter(|r| r.contains("Lookup {"))
        .count();
    assert_eq!(lookups, 1, "{:?}", looked.requests);
    assert_eq!(String::from_utf8(looked.stdout).unwrap(), "from-file\n");
}

#[test]
fn a_refused_special_builtin_ends_the_shell_that_runs_it() {
    let special = [
        "break", ":", ".", "continue", "eval", "exec", "exit", "export", "readonly", "return",
        "set", "shift", "times", "trap", "unset",
    ];
    // A refused construct (`.`, `eval`, `exec`, `trap`) is refused when the line is parsed, before any word runs.
    let parsed = |word: &&str| !shell::syntax::REFUSED.iter().any(|(name, _)| name == word);
    for word in special.into_iter().filter(parsed) {
        let mut host = world();
        let make = |host: &MemoryHost| {
            let mut cfg = config(host, Limits::default());
            cfg.refused_builtins = vec![word.to_owned()];
            cfg
        };
        for script in [
            format!("{word}; echo after"),
            format!("f() {{ {word}; echo inner; }}; f; echo after"),
        ] {
            let cfg = make(&host);
            let out = host.run(&script, cfg);
            assert_eq!(
                (out.status, out.stdout.as_slice()),
                (126, &b""[..]),
                "{script}"
            );
        }
        let cfg = make(&host);
        let out = host.run(&format!("( {word} ); echo \"sub $?\""), cfg);
        assert_eq!(
            String::from_utf8(out.stdout).unwrap(),
            "sub 126\n",
            "{word}"
        );
    }
}

#[test]
fn a_refused_builtin_is_a_file_on_path() {
    let mut host = world();
    let mut cfg = config(&host, Limits::default());
    cfg.env.push(("PATH".to_owned(), "/bin".to_owned()));
    cfg.refused_builtins = vec!["cd".to_owned()];
    let out = host.run("cd /; echo after", cfg);
    assert_eq!(
        (out.status, String::from_utf8(out.stdout).unwrap().as_str()),
        (0, "after\n")
    );
    let lookups = |name: &str| {
        out.requests
            .iter()
            .filter(|r| r.contains("Lookup") && r.contains(&format!("/bin/{name}\"")))
            .count()
    };
    assert_eq!(
        (lookups("cd"), lookups("echo")),
        (1, 0),
        "{:?}",
        out.requests
    );
}

/// Every request `source` asks, on a host that starts `./s.sh` and `prog`, each reading its input, and
/// answers each feed with a chunk of standard output, and no status before the `last` feed.
fn asked_of_a_program_left(
    source: &str,
    last: usize,
    fails: impl Fn(&Request) -> bool,
) -> Vec<Request> {
    use shell::machine::{EntryKind, HostError, LookupEntry};
    use shell::programs;

    let cfg = Config {
        cwd: "/work".to_owned(),
        programs: programs::NAMES
            .iter()
            .map(|n| ((*n).to_owned(), ProgramKind::Library))
            .collect(),
        ..Config::default()
    };
    let mut m = Machine::with_library(source, cfg, Some(programs::run_boxed)).unwrap();
    let mut world = world();
    world.read_chunk = Some(4);
    let mut replies = Vec::new();
    let mut asked = Vec::new();
    let mut feeds = 0usize;
    loop {
        let step = m.step(std::mem::take(&mut replies));
        if step.status != Status::Running {
            return asked;
        }
        for (key, request) in step.requests {
            let reply = if fails(&request) {
                Reply::Error(HostError::Io)
            } else {
                match &request {
                    Request::Start { name, .. } if name != "prog" => {
                        Reply::Error(HostError::NotFound)
                    }
                    Request::Lookup { .. } => Reply::Found {
                        entries: vec![LookupEntry {
                            index: 0,
                            kind: EntryKind::File,
                            executable: true,
                            readable: true,
                        }],
                    },
                    Request::Start { piped, .. } | Request::Execute { piped, .. } => {
                        Reply::Started { input: *piped }
                    }
                    Request::Feed { eof, .. } => {
                        feeds += usize::from(*eof);
                        Reply::Output {
                            stdout: if *eof { b"line\n".to_vec() } else { Vec::new() },
                            stderr: Vec::new(),
                            status: (feeds >= last).then_some(0),
                        }
                    }
                    Request::Drop { .. } => Reply::Done,
                    other => world.answer_keyed(&key, other),
                }
            };
            asked.push(request);
            replies.push((key, reply));
        }
    }
}

#[test]
fn a_program_the_machine_leaves_is_dropped_once_and_a_finished_one_never() {
    let started = |asked: &[Request]| {
        asked
            .iter()
            .filter(|r| matches!(r, Request::Start { name, .. } if name == "prog"))
            .count()
            + asked
                .iter()
                .filter(|r| matches!(r, Request::Execute { .. }))
                .count()
    };
    let dropped = |asked: &[Request]| {
        asked
            .iter()
            .filter(|r| matches!(r, Request::Drop { .. }))
            .count()
    };
    let nothing = |_: &Request| false;
    for command in ["prog", "./s.sh", "bash s.sh"] {
        // Its reader has gone before the program said its last.
        let left = asked_of_a_program_left(&format!("{command} | :"), usize::MAX, nothing);
        assert_eq!(
            (started(&left), dropped(&left)),
            (1, 1),
            "{command}: {left:?}"
        );

        // Its input cannot be read to the end: the first chunk comes and the second does not.
        let source = format!("{command} < a.txt");
        let lost = asked_of_a_program_left(
            &source,
            1,
            |request| matches!(request, Request::Read { offset, .. } if *offset > 0),
        );
        assert_eq!(
            (started(&lost), dropped(&lost)),
            (1, 1),
            "{command}: {lost:?}"
        );

        // It said its status, so the host holds nothing: with a reader, and as its reader goes.
        for source in [command.to_owned(), format!("{command} | :")] {
            let ended = asked_of_a_program_left(&source, 1, nothing);
            assert_eq!(
                (started(&ended), dropped(&ended)),
                (1, 0),
                "{source}: {ended:?}"
            );
        }
    }
}

#[test]
fn a_script_reads_what_the_line_has_written_to_a_file_it_still_has_open() {
    let on_the_host = |line: &str| {
        let mut host = world();
        host.add_executable("/work/step.sh", b"echo detail >> log.txt\n");
        host.add_executable("/work/count.sh", b"grep -c . \"$1\"\n");
        let mut cfg = config(&host, Limits::default());
        cfg.env.push(("PATH".to_owned(), "/work".to_owned()));
        let out = host.run(line, cfg);
        (
            String::from_utf8(out.stdout).unwrap(),
            String::from_utf8(out.stderr).unwrap(),
            out.status,
        )
    };
    for (line, stdout, stderr) in [
        (
            "{ echo start; ./step.sh; echo end; } >> log.txt; cat log.txt",
            "start\ndetail\nend\n",
            "",
        ),
        (
            "{ echo a; echo b; ./count.sh out.txt >&2; } > out.txt",
            "",
            "2\n",
        ),
        (
            "{ echo a; echo b; count.sh out.txt >&2; } > out.txt",
            "",
            "2\n",
        ),
        ("{ echo 'echo hi'; bash o.sh >&2; } > o.sh", "", "hi\n"),
    ] {
        assert_eq!(
            on_the_host(line),
            (stdout.to_owned(), stderr.to_owned(), 0),
            "{line}"
        );
    }
}

#[test]
fn help_and_man_know_no_word_the_caller_does_not_hold() {
    let mut host = world();
    let mut cfg = config(&host, Limits::default());
    cfg.refused_builtins = vec!["cd".to_owned(), "eval".to_owned()];
    let script = concat!(
        "help cd; echo h=$?; man cd; echo m=$?; help eval; echo e=$?; help -d cd pwd; echo d=$?\n",
        "for word in $(help) $(help -d); do case $word in cd|eval|pwd) echo $word;; esac; done",
    );
    let out = host.run(script, cfg);
    let (stdout, stderr) = (
        String::from_utf8(out.stdout).unwrap(),
        String::from_utf8(out.stderr).unwrap(),
    );
    assert_eq!(
        stdout,
        "h=1\nm=16\ne=1\npwd - Print the working directory.\nd=0\npwd\npwd\n"
    );
    assert_eq!(
        stderr,
        concat!(
            "bash: line 1: help: no help topics match `cd'.  Try `help' to list the builtins.\n",
            "No manual entry for cd\n",
            "bash: line 1: help: no help topics match `eval'.  Try `help' to list the builtins.\n",
        )
    );
}
