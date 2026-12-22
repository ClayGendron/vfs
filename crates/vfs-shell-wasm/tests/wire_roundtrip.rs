//! Every request the module writes, the host reads back as the same request, and every reply
//! the host writes, the module reads back as the same reply.
#![allow(clippy::unwrap_used, clippy::panic)]

use shell::machine::{
    BudgetKey, Entry, EntryKind, Fatal, HostError, Reply, Request, RequestKey, StartError, Status,
    Step, ValueKind, WriteMode,
};
use shell::syntax::{ParseError, Position, SyntaxError};
use shell_wasm::wire::{self, StartField};

fn key(ordinal: u32) -> RequestKey {
    RequestKey {
        task: vec![0, 2],
        ordinal,
    }
}

#[test]
fn every_request_reads_back_as_itself() {
    let requests = vec![
        Request::Read {
            path: "/a b".to_owned(),
            open: key(4),
            offset: 3,
            length: 9,
            terminal: true,
        },
        Request::Write {
            path: "/w".to_owned(),
            data: vec![0, 255, 10],
            mode: WriteMode::Append,
        },
        Request::Touch {
            path: "/t".to_owned(),
        },
        Request::Stat {
            path: "/s\"q".to_owned(),
        },
        Request::List {
            path: "/".to_owned(),
            after: None,
        },
        Request::List {
            path: "/d".to_owned(),
            after: Some("/d/a \"b\"".to_owned()),
        },
        Request::Mkdir {
            path: "/m".to_owned(),
            parents: true,
        },
        Request::Remove {
            path: "/r".to_owned(),
            recursive: false,
        },
        Request::Copy {
            from: "/c".to_owned(),
            to: "/d".to_owned(),
            recursive: true,
            replace: false,
        },
        Request::Copy {
            from: "/c".to_owned(),
            to: "/d".to_owned(),
            recursive: false,
            replace: true,
        },
        Request::Move {
            from: "/m".to_owned(),
            to: "/n".to_owned(),
            replace: false,
        },
        Request::Move {
            from: "/m".to_owned(),
            to: "/n".to_owned(),
            replace: true,
        },
        Request::Chmod {
            path: "/s.sh".to_owned(),
            executable: true,
        },
        Request::Chmod {
            path: "/s.sh".to_owned(),
            executable: false,
        },
        Request::Value {
            kind: ValueKind::Time,
        },
        Request::Wait { millis: 2_500 },
        Request::Start {
            name: "search".to_owned(),
            args: vec!["x y".to_owned(), String::new()],
            cwd: "/work".to_owned(),
            piped: false,
        },
        Request::Start {
            name: "search".to_owned(),
            args: Vec::new(),
            cwd: "/".to_owned(),
            piped: true,
        },
        Request::Feed {
            program: key(4),
            data: b"chunk\n".to_vec(),
            eof: true,
        },
        Request::Drop { program: key(4) },
    ];
    for (ordinal, request) in requests.into_iter().enumerate() {
        let key = key(u32::try_from(ordinal).unwrap());
        let text = wire::encode_request(&key, &request);
        let parsed = wire::parse(&text).unwrap();
        assert_eq!(
            wire::decode_request(&parsed),
            Some((key, request)),
            "{text}"
        );
    }
}

#[test]
fn every_reply_reads_back_as_itself() {
    let replies = vec![
        (
            key(0),
            Reply::Data {
                bytes: vec![1, 2, 200],
                eof: true,
            },
        ),
        (key(1), Reply::Done),
        (
            key(2),
            Reply::Stat {
                kind: EntryKind::Directory,
                size: 7,
                executable: false,
                readable: true,
                writable: false,
                modified: None,
            },
        ),
        (
            key(3),
            Reply::Entries {
                entries: vec![
                    Entry {
                        name: "a".to_owned(),
                        kind: EntryKind::File,
                        executable: false,
                        readable: true,
                        writable: true,
                    },
                    Entry {
                        name: "s.sh".to_owned(),
                        kind: EntryKind::File,
                        executable: true,
                        readable: false,
                        writable: true,
                    },
                ],
                next: Some("/d/s.sh".to_owned()),
            },
        ),
        (
            key(12),
            Reply::Entries {
                entries: Vec::new(),
                next: None,
            },
        ),
        (
            key(11),
            Reply::Stat {
                kind: EntryKind::File,
                size: 3,
                executable: true,
                readable: false,
                writable: false,
                modified: Some(1_765_000_000_123_456),
            },
        ),
        (key(4), Reply::Text("t".to_owned())),
        (key(5), Reply::Error(HostError::NotEmpty)),
        (key(12), Reply::Error(HostError::Io)),
        (key(13), Reply::Error(HostError::CrossDevice)),
        (key(6), Reply::Library),
        (key(7), Reply::Started { input: true }),
        (key(11), Reply::Started { input: false }),
        (
            key(8),
            Reply::Output {
                stdout: b"o".to_vec(),
                stderr: b"e".to_vec(),
                status: Some(3),
            },
        ),
        (
            key(9),
            Reply::Output {
                stdout: Vec::new(),
                stderr: Vec::new(),
                status: None,
            },
        ),
        (
            key(10),
            Reply::Refused {
                status: 126,
                message: "no \"net\"".to_owned(),
            },
        ),
    ];
    let text = wire::encode_replies(&replies);
    assert_eq!(wire::decode_replies(&text).unwrap(), replies, "{text}");
}

#[test]
fn a_reply_without_the_bit_the_rights_or_a_key_reads_as_a_file_without_them_and_a_last_page() {
    let text = concat!(
        r#"[{"key":"0.2#0","reply":"stat","kind":"file","size":3},"#,
        r#"{"key":"0.2#1","reply":"entries","entries":[{"name":"a","kind":"file"}]}]"#
    );
    assert_eq!(
        wire::decode_replies(text).unwrap(),
        vec![
            (
                key(0),
                Reply::Stat {
                    kind: EntryKind::File,
                    size: 3,
                    executable: false,
                    readable: false,
                    writable: false,
                    modified: None,
                },
            ),
            (
                key(1),
                Reply::Entries {
                    entries: vec![Entry {
                        name: "a".to_owned(),
                        kind: EntryKind::File,
                        executable: false,
                        readable: false,
                        writable: false,
                    }],
                    next: None,
                },
            ),
        ]
    );
}

#[test]
fn a_steps_statuses_read_back_as_themselves() {
    use shell::machine::{Status, Step};
    let step = Step {
        output: Vec::new(),
        requests: Vec::new(),
        status: Status::Done(3),
        statuses: vec![vec![1, 0], vec![255], Vec::new()],
        terminal: None,
        end: None,
    };
    let read = wire::decode_step(&wire::encode_step(&step, 7)).unwrap();
    assert_eq!(read.statuses, step.statuses);
    assert_eq!(read.status, wire::WireStatus::Done(3));
    assert_eq!(read.memory, 7);
}

#[test]
fn every_host_error_reads_back_as_itself() {
    let every = [
        HostError::NotFound,
        HostError::NotADirectory,
        HostError::IsADirectory,
        HostError::Exists,
        HostError::NotEmpty,
        HostError::PermissionDenied,
        HostError::Invalid,
        HostError::Unsupported,
        HostError::Io,
        HostError::Busy,
        HostError::CrossDevice,
        HostError::TimedOut,
        HostError::TemporarilyUnavailable,
    ];
    for error in every {
        // A variant added to the enum and not to this list fails to compile here.
        match error {
            HostError::NotFound
            | HostError::NotADirectory
            | HostError::IsADirectory
            | HostError::Exists
            | HostError::NotEmpty
            | HostError::PermissionDenied
            | HostError::Invalid
            | HostError::Unsupported
            | HostError::Io
            | HostError::Busy
            | HostError::CrossDevice
            | HostError::TimedOut
            | HostError::TemporarilyUnavailable => {}
        }
    }
    let replies: Vec<(RequestKey, Reply)> = (0u32..)
        .zip(every)
        .map(|(ordinal, error)| (key(ordinal), Reply::Error(error)))
        .collect();
    let text = wire::encode_replies(&replies);
    assert_eq!(wire::decode_replies(&text).unwrap(), replies, "{text}");
    assert_eq!(HostError::Io.message(), "Input/output error");
    assert_eq!(HostError::Busy.message(), "Device or resource busy");
    assert_eq!(
        HostError::CrossDevice.message(),
        "Invalid cross-device link"
    );
    assert_eq!(HostError::TimedOut.as_wire(), "timed_out");
    assert_eq!(HostError::TimedOut.message(), "Connection timed out");
    assert_eq!(
        HostError::TemporarilyUnavailable.as_wire(),
        "temporarily_unavailable"
    );
    assert_eq!(
        HostError::TemporarilyUnavailable.message(),
        "Resource temporarily unavailable"
    );
}

#[test]
fn every_start_refusal_reads_back_with_exactly_its_fields() {
    let at = Position {
        line: 2,
        column: 6,
        offset: 13,
    };
    let count = |name: &str, n: u64| (name.to_owned(), StartField::Count(n));
    let place = vec![count("line", 2), count("column", 6), count("offset", 13)];
    let syntax = StartError::Parse(ParseError::Syntax(SyntaxError {
        at,
        message: "unexpected EOF while looking for matching `''".to_owned(),
        expected: &["'"],
        incomplete: true,
    }));
    let mut syntax_fields = place.clone();
    syntax_fields.push((
        "expected".to_owned(),
        StartField::Texts(vec!["'".to_owned()]),
    ));
    syntax_fields.push(("incomplete".to_owned(), StartField::Flag(true)));
    let refused = StartError::Parse(ParseError::Refused(at, "eval", "dynamic evaluation"));
    let mut refused_fields = place;
    refused_fields.push(("construct".to_owned(), StartField::Text("eval".to_owned())));
    refused_fields.push((
        "reason".to_owned(),
        StartField::Text("dynamic evaluation".to_owned()),
    ));
    let budget_fields = vec![
        (
            "budget".to_owned(),
            StartField::Text("source_bytes".to_owned()),
        ),
        ("limit".to_owned(), StartField::Count(10)),
    ];
    let cases = [
        (syntax, "syntax", syntax_fields),
        (refused, "refused", refused_fields),
        (
            StartError::Budget(BudgetKey::SourceBytes, 10),
            "budget",
            budget_fields,
        ),
    ];
    for (error, kind, fields) in cases {
        let refusal = wire::decode_started(&wire::encode_start_error(&error)).unwrap_err();
        assert_eq!((refusal.kind.as_str(), refusal.fields), (kind, fields));
    }
}

#[test]
fn a_transfer_without_the_replace_mark_reads_as_unmarked() {
    for (text, request) in [
        (
            r#"{"key":"0#1","op":"copy","from":"/a","to":"/b","recursive":false}"#,
            Request::Copy {
                from: "/a".to_owned(),
                to: "/b".to_owned(),
                recursive: false,
                replace: false,
            },
        ),
        (
            r#"{"key":"0#1","op":"move","from":"/a","to":"/b"}"#,
            Request::Move {
                from: "/a".to_owned(),
                to: "/b".to_owned(),
                replace: false,
            },
        ),
    ] {
        let parsed = wire::parse(text).unwrap();
        let (_, read) = wire::decode_request(&parsed).unwrap();
        assert_eq!(read, request, "{text}");
    }
}

#[test]
fn integers_above_2_to_53_and_negative_values_cross_the_wire_unchanged() {
    let huge_u64 = (1u64 << 53) + 7;
    let huge_neg_i64 = -((1i64 << 53) + 9);

    let read_req = Request::Read {
        path: "/café/🚀".to_owned(),
        open: key(1),
        offset: huge_u64,
        length: u64::MAX - 1,
        terminal: false,
    };
    let span = shell::machine::TerminalSpan {
        open: key(1),
        start: 12,
        end: huge_u64,
    };
    let step = Step {
        output: Vec::new(),
        requests: vec![(key(2), read_req.clone())],
        status: Status::Done(-1),
        statuses: vec![vec![-1, 0, 127]],
        terminal: Some(span.clone()),
        end: None,
    };
    let decoded_step = wire::decode_step(&wire::encode_step(&step, 0)).unwrap();
    assert_eq!(decoded_step.requests, vec![(key(2), read_req)]);
    assert_eq!(decoded_step.status, wire::WireStatus::Done(-1));
    assert_eq!(decoded_step.statuses, vec![vec![-1, 0, 127]]);
    assert_eq!(decoded_step.terminal, Some(span));

    let replies = vec![
        (
            key(3),
            Reply::Stat {
                kind: EntryKind::File,
                size: huge_u64,
                executable: false,
                modified: Some(huge_neg_i64),
                readable: true,
                writable: true,
            },
        ),
        (
            key(4),
            Reply::Output {
                stdout: Vec::new(),
                stderr: Vec::new(),
                status: Some(-1),
            },
        ),
        (
            key(5),
            Reply::Refused {
                status: -2,
                message: "nope".to_owned(),
            },
        ),
    ];
    let encoded = wire::encode_replies(&replies);
    assert_eq!(wire::decode_replies(&encoded).unwrap(), replies);
}

#[test]
fn every_value_kind_and_fatal_variant_roundtrips_as_structured_wire_data() {
    for &kind in ValueKind::ALL {
        let req = Request::Value { kind };
        let encoded = wire::encode_request(&key(0), &req);
        let parsed = wire::parse(&encoded).unwrap();
        assert_eq!(
            wire::decode_request(&parsed),
            Some((key(0), req)),
            "{encoded}"
        );
    }

    let mut fatals: Vec<(Fatal, i32)> = BudgetKey::ALL
        .iter()
        .enumerate()
        .map(|(i, &budget)| (Fatal::Budget(budget, (i as u64) + 42), 137))
        .collect();
    fatals.push((Fatal::Cancelled, 130));
    fatals.push((Fatal::Internal("something \"went\" wrong".to_owned()), 1));

    for (fatal, code) in fatals {
        let step = Step {
            output: Vec::new(),
            requests: Vec::new(),
            status: Status::Ended(fatal.clone(), code),
            statuses: Vec::new(),
            terminal: None,
            end: None,
        };
        let encoded = wire::encode_step(&step, 12);
        assert!(
            !encoded.contains("Budget("),
            "ended status must be structured JSON, not Debug output: {encoded}"
        );
        let decoded = wire::decode_step(&encoded).unwrap();
        assert_eq!(
            decoded.status,
            wire::WireStatus::Ended(fatal, code),
            "{encoded}"
        );
    }
}

#[test]
fn start_config_roundtrips_brand_host_manuals_and_spellings() {
    let config = shell::machine::Config {
        brand: "acme shell".to_owned(),
        host_manuals: vec![(
            "walk".to_owned(),
            "Usage: walk PATH\nWalk \"quoted\" paths.\n".to_owned(),
        )],
        host_spellings: vec![("wk".to_owned(), "walk".to_owned())],
        ..Default::default()
    };
    let encoded = wire::encode_start("help wk", &config);
    let (source, decoded) = wire::decode_start(&encoded).unwrap();
    assert_eq!(source, "help wk");
    assert_eq!(decoded.brand, config.brand);
    assert_eq!(decoded.host_manuals, config.host_manuals);
    assert_eq!(decoded.host_spellings, config.host_spellings);
}

#[test]
fn a_done_steps_end_state_reads_back_as_itself_and_no_other_status_carries_one() {
    use shell::machine::{EndState, Status, Step};
    let step_with = |status: Status, end: Option<EndState>| Step {
        output: Vec::new(),
        requests: Vec::new(),
        status,
        statuses: Vec::new(),
        terminal: None,
        end,
    };
    let kept = EndState {
        cwd: "/caf\u{e9}/a \"b\"\\c\n".to_owned(),
        bytes: 21,
        exported: Some(vec![
            ("EMPTY".to_owned(), String::new()),
            ("K".to_owned(), "line\none\ttab \u{1}\u{1f680}".to_owned()),
        ]),
    };
    let done = step_with(Status::Done(0), Some(kept.clone()));
    let text = wire::encode_step(&done, 0);
    assert_eq!(wire::decode_step(&text).unwrap().end, Some(kept.clone()));

    let over = EndState {
        cwd: "/".to_owned(),
        bytes: 40_000,
        exported: None,
    };
    let text = wire::encode_step(&step_with(Status::Done(1), Some(over.clone())), 0);
    assert!(!text.contains("\"env\""));
    assert_eq!(wire::decode_step(&text).unwrap().end, Some(over));

    let running = wire::encode_step(&step_with(Status::Running, Some(kept)), 0);
    assert!(!running.contains("\"end\""));
    assert_eq!(wire::decode_step(&running).unwrap().end, None);
    let plain = wire::encode_step(&step_with(Status::Done(0), None), 0);
    assert_eq!(wire::decode_step(&plain).unwrap().end, None);
}

#[test]
fn lookup_and_execute_round_trip() {
    use shell::machine::LookupEntry;

    let requests = vec![
        Request::Lookup {
            candidates: vec!["/work/s.sh".to_owned(), "/bin/s.sh".to_owned()],
            command: Some("s.sh".to_owned()),
        },
        Request::Lookup {
            candidates: vec!["/work/a \"b\"".to_owned()],
            command: None,
        },
        Request::Execute {
            path: "/work/s.sh".to_owned(),
            args: vec!["one two".to_owned(), String::new()],
            cwd: "/work".to_owned(),
            piped: true,
            env: vec![
                ("PATH".to_owned(), "/bin".to_owned()),
                ("A".to_owned(), "1\"2".to_owned()),
            ],
            interpreter: false,
            arg0: None,
            timeout_ms: None,
        },
        Request::Execute {
            path: "/work/s.sh".to_owned(),
            args: vec!["arg1".to_owned()],
            cwd: "/work".to_owned(),
            piped: false,
            env: vec![],
            interpreter: true,
            arg0: Some("./s.sh".to_owned()),
            timeout_ms: Some(5_000),
        },
        Request::Feed {
            program: key(2),
            data: b"hello\x00world".to_vec(),
            eof: false,
        },
    ];
    for (ordinal, request) in requests.into_iter().enumerate() {
        let k = key(u32::try_from(ordinal).unwrap());
        let text = wire::encode_request(&k, &request);
        let parsed = wire::parse(&text).unwrap();
        assert_eq!(wire::decode_request(&parsed), Some((k, request)), "{text}");
    }

    let replies = vec![
        (
            key(0),
            Reply::Found {
                entries: vec![
                    LookupEntry {
                        index: 0,
                        kind: EntryKind::Directory,
                        executable: false,
                        readable: true,
                    },
                    LookupEntry {
                        index: 1,
                        kind: EntryKind::File,
                        executable: true,
                        readable: true,
                    },
                ],
            },
        ),
        (
            key(1),
            Reply::Refused {
                status: 126,
                message: "Permission denied".to_owned(),
            },
        ),
        (key(2), Reply::Error(HostError::Io)),
        (key(3), Reply::Started { input: true }),
        (key(4), Reply::Started { input: false }),
        (
            key(5),
            Reply::Output {
                stdout: b"\xff\x00\xfe".to_vec(),
                stderr: b"err\n".to_vec(),
                status: Some(0),
            },
        ),
        (
            key(6),
            Reply::Refused {
                status: 127,
                message: "No such file or directory".to_owned(),
            },
        ),
        (key(7), Reply::TimedOut),
    ];
    let text = wire::encode_replies(&replies);
    assert_eq!(wire::decode_replies(&text).unwrap(), replies, "{text}");

    let cfg = shell::machine::Config {
        default_path: "/custom/bin".to_owned(),
        refused_programs: vec!["curl".to_owned(), "wget".to_owned()],
        ..Default::default()
    };
    let encoded_start = wire::encode_start("command -p foo", &cfg);
    let (_, decoded_cfg) = wire::decode_start(&encoded_start).unwrap();
    assert_eq!(decoded_cfg.default_path, "/custom/bin");
    assert_eq!(
        decoded_cfg.refused_programs,
        vec!["curl".to_owned(), "wget".to_owned()]
    );
}
