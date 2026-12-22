//! The bytes that cross the module's boundary: JSON text, with every byte
//! string in base64. A host in any language can speak it with its own JSON.

use shell::machine::{
    BudgetKey, Config, EndState, Entry, EntryKind, Fatal, HostError, Limits, LookupEntry,
    ProgramKind, Reply, Request, RequestKey, StartError, Status, Step, Stream, TerminalSpan,
    ValueKind, WriteMode,
};
use shell::syntax::{ParseError, Position};

/// Nesting a document may have; deeper input is refused, never recursed into.
const DEPTH: u32 = 32;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Json {
    Null,
    Bool(bool),
    Int(i64),
    Uint(u64),
    Text(String),
    List(Vec<Json>),
    Object(Vec<(String, Json)>),
}

impl Json {
    pub fn get(&self, key: &str) -> Option<&Json> {
        match self {
            Json::Object(fields) => fields.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }

    pub fn text(&self) -> Option<&str> {
        match self {
            Json::Text(text) => Some(text),
            _ => None,
        }
    }

    pub fn as_u64(&self) -> Option<u64> {
        match self {
            Json::Uint(n) => Some(*n),
            Json::Int(n) => u64::try_from(*n).ok(),
            _ => None,
        }
    }

    pub fn as_i64(&self) -> Option<i64> {
        match self {
            Json::Int(n) => Some(*n),
            Json::Uint(n) => i64::try_from(*n).ok(),
            _ => None,
        }
    }

    pub fn list(&self) -> &[Json] {
        match self {
            Json::List(items) => items,
            _ => &[],
        }
    }

    pub fn bytes(&self) -> Vec<u8> {
        self.text().map(base64_decode).unwrap_or_default()
    }

    fn u64_or(&self, key: &str, default: u64) -> u64 {
        self.get(key).and_then(Json::as_u64).unwrap_or(default)
    }

    fn i32_or(&self, key: &str, default: i32) -> i32 {
        self.get(key)
            .and_then(Json::as_i64)
            .and_then(|n| i32::try_from(n).ok())
            .unwrap_or(default)
    }
}

// ---------------------------------------------------------------------------
// Decoding what the host sends
// ---------------------------------------------------------------------------

/// The line and its configuration.
pub fn decode_start(text: &str) -> Result<(String, Config), String> {
    let doc = parse(text)?;
    let source = doc
        .get("source")
        .and_then(Json::text)
        .unwrap_or_default()
        .to_owned();
    let mut config = Config::default();
    for pair in doc.get("env").map(Json::list).unwrap_or_default() {
        if let [Json::Text(k), Json::Text(v)] = pair.list() {
            config.env.push((k.clone(), v.clone()));
        }
    }
    if let Some(cwd) = doc.get("cwd").and_then(Json::text) {
        config.cwd = cwd.to_owned();
    }
    if let Some(name) = doc.get("name").and_then(Json::text) {
        config.name = name.to_owned();
    }
    config.args = doc
        .get("args")
        .map(Json::list)
        .unwrap_or_default()
        .iter()
        .filter_map(|a| a.text().map(str::to_owned))
        .collect();
    config.stdin = doc.get("stdin").map(Json::bytes).unwrap_or_default();
    config.programs = doc
        .get("programs")
        .map(Json::list)
        .unwrap_or_default()
        .iter()
        .filter_map(|p| p.text().map(|name| (name.to_owned(), ProgramKind::Library)))
        .chain(
            doc.get("host_programs")
                .map(Json::list)
                .unwrap_or_default()
                .iter()
                .filter_map(|p| p.text().map(|name| (name.to_owned(), ProgramKind::Host))),
        )
        .collect();
    config.pid = u32::try_from(doc.u64_or("pid", 1000)).unwrap_or(1000);
    if let Some(limits) = doc.get("limits") {
        let defaults = Limits::default();
        config.limits = Limits {
            memory_bytes: usize::try_from(
                limits.u64_or("memory_bytes", defaults.memory_bytes as u64),
            )
            .unwrap_or(usize::MAX),
            loop_iterations: limits.u64_or("loop_iterations", defaults.loop_iterations),
            function_depth: u32::try_from(
                limits.u64_or("function_depth", u64::from(defaults.function_depth)),
            )
            .unwrap_or(u32::MAX),
            nesting: u32::try_from(limits.u64_or("nesting", u64::from(defaults.nesting)))
                .unwrap_or(u32::MAX),
            slice: limits.u64_or("slice", defaults.slice),
            output_bytes: limits.u64_or("output_bytes", defaults.output_bytes),
            verb_calls: limits.u64_or("verb_calls", defaults.verb_calls),
            parse: shell::syntax::ParseLimits {
                source_bytes: usize::try_from(
                    limits.u64_or("source_bytes", defaults.parse.source_bytes as u64),
                )
                .unwrap_or(usize::MAX),
                tokens: u32::try_from(limits.u64_or("tokens", u64::from(defaults.parse.tokens)))
                    .unwrap_or(u32::MAX),
                depth: u32::try_from(limits.u64_or("depth", u64::from(defaults.parse.depth)))
                    .unwrap_or(u32::MAX),
                pipeline_stages: u32::try_from(
                    limits.u64_or("pipeline_stages", u64::from(defaults.parse.pipeline_stages)),
                )
                .unwrap_or(u32::MAX),
            },
        };
    }
    if let Some(brand) = doc.get("brand").and_then(Json::text) {
        config.brand = brand.to_owned();
    }
    for pair in doc.get("host_manuals").map(Json::list).unwrap_or_default() {
        if let [Json::Text(k), Json::Text(v)] = pair.list() {
            config.host_manuals.push((k.clone(), v.clone()));
        }
    }
    for pair in doc
        .get("host_spellings")
        .map(Json::list)
        .unwrap_or_default()
    {
        if let [Json::Text(k), Json::Text(v)] = pair.list() {
            config.host_spellings.push((k.clone(), v.clone()));
        }
    }
    if let Some(default_path) = doc.get("default_path").and_then(Json::text) {
        config.default_path = default_path.to_owned();
    }
    config.refused_programs = doc
        .get("refused_programs")
        .map(Json::list)
        .unwrap_or_default()
        .iter()
        .filter_map(|p| p.text().map(str::to_owned))
        .collect();
    config.refused_builtins = doc
        .get("refused_builtins")
        .map(Json::list)
        .unwrap_or_default()
        .iter()
        .filter_map(|p| p.text().map(str::to_owned))
        .collect();
    Ok((source, config))
}

pub fn parse_key(text: &str) -> Option<RequestKey> {
    let (task, ordinal) = text.split_once('#')?;
    let task = task
        .split('.')
        .map(|n| n.parse::<u32>().ok())
        .collect::<Option<Vec<u32>>>()?;
    Some(RequestKey {
        task,
        ordinal: ordinal.parse().ok()?,
    })
}

/// The replies to what the machine asked.
pub fn decode_replies(text: &str) -> Result<Vec<(RequestKey, Reply)>, String> {
    let doc = parse(text)?;
    let mut replies = Vec::new();
    for item in doc.list() {
        let key = item
            .get("key")
            .and_then(Json::text)
            .and_then(parse_key)
            .ok_or("a reply without a key")?;
        let reply = match item.get("reply").and_then(Json::text).unwrap_or_default() {
            "data" => Reply::Data {
                bytes: item.get("bytes").map(Json::bytes).unwrap_or_default(),
                eof: matches!(item.get("eof"), Some(Json::Bool(true))),
            },
            "done" => Reply::Done,
            "stat" => Reply::Stat {
                kind: item
                    .get("kind")
                    .and_then(Json::text)
                    .and_then(EntryKind::from_wire)
                    .unwrap_or(EntryKind::File),
                size: item.u64_or("size", 0),
                executable: matches!(item.get("executable"), Some(Json::Bool(true))),
                readable: matches!(item.get("readable"), Some(Json::Bool(true))),
                writable: matches!(item.get("writable"), Some(Json::Bool(true))),
                modified: item.get("modified").and_then(Json::as_i64),
            },
            "entries" => Reply::Entries {
                entries: item
                    .get("entries")
                    .map(Json::list)
                    .unwrap_or_default()
                    .iter()
                    .filter_map(|e| {
                        Some(Entry {
                            name: e.get("name")?.text()?.to_owned(),
                            kind: e
                                .get("kind")
                                .and_then(Json::text)
                                .and_then(EntryKind::from_wire)
                                .unwrap_or(EntryKind::File),
                            executable: matches!(e.get("executable"), Some(Json::Bool(true))),
                            readable: matches!(e.get("readable"), Some(Json::Bool(true))),
                            writable: matches!(e.get("writable"), Some(Json::Bool(true))),
                        })
                    })
                    .collect(),
                next: item.get("next").and_then(Json::text).map(str::to_owned),
            },
            "found" => Reply::Found {
                entries: item
                    .get("entries")
                    .map(Json::list)
                    .unwrap_or_default()
                    .iter()
                    .filter_map(|e| {
                        let index = usize::try_from(e.get("index")?.as_u64()?).ok()?;
                        Some(LookupEntry {
                            index,
                            kind: e
                                .get("kind")
                                .and_then(Json::text)
                                .and_then(EntryKind::from_wire)
                                .unwrap_or(EntryKind::File),
                            executable: matches!(e.get("executable"), Some(Json::Bool(true))),
                            readable: matches!(e.get("readable"), Some(Json::Bool(true))),
                        })
                    })
                    .collect(),
            },
            "text" => Reply::Text(
                item.get("text")
                    .and_then(Json::text)
                    .unwrap_or_default()
                    .to_owned(),
            ),
            "library" => Reply::Library,
            "started" => Reply::Started {
                input: matches!(item.get("input"), Some(Json::Bool(true))),
            },
            "output" => Reply::Output {
                stdout: item.get("stdout").map(Json::bytes).unwrap_or_default(),
                stderr: item.get("stderr").map(Json::bytes).unwrap_or_default(),
                status: item
                    .get("status")
                    .and_then(Json::as_i64)
                    .and_then(|n| i32::try_from(n).ok()),
            },
            "refused" => Reply::Refused {
                status: item.i32_or("status", 126),
                message: item
                    .get("message")
                    .and_then(Json::text)
                    .unwrap_or_default()
                    .to_owned(),
            },
            "timed_out" => Reply::TimedOut,
            _ => Reply::Error(
                item.get("error")
                    .and_then(Json::text)
                    .and_then(HostError::from_wire)
                    .unwrap_or(HostError::Invalid),
            ),
        };
        replies.push((key, reply));
    }
    Ok(replies)
}

// ---------------------------------------------------------------------------
// Encoding what the machine returns
// ---------------------------------------------------------------------------

pub fn encode_step(step: &Step, memory: usize) -> String {
    let mut out = String::from("{\"output\":[");
    for (index, (stream, bytes)) in step.output.iter().enumerate() {
        if index > 0 {
            out.push(',');
        }
        let fd = if *stream == Stream::Stdout { 1 } else { 2 };
        out.push_str(&format!("[{fd},\"{}\"]", base64_encode(bytes)));
    }
    out.push_str("],\"requests\":[");
    for (index, (key, request)) in step.requests.iter().enumerate() {
        if index > 0 {
            out.push(',');
        }
        out.push_str(&encode_request(key, request));
    }
    out.push_str("],\"status\":");
    match &step.status {
        Status::Running => out.push_str("{\"running\":true}"),
        Status::Done(status) => out.push_str(&format!("{{\"done\":{status}}}")),
        Status::Ended(fatal, status) => match fatal {
            Fatal::Budget(budget, limit) => out.push_str(&format!(
                "{{\"ended\":\"budget\",\"budget\":{},\"limit\":{limit},\"status\":{status}}}",
                quote(budget.as_str())
            )),
            Fatal::Cancelled => {
                out.push_str(&format!("{{\"ended\":\"cancelled\",\"status\":{status}}}"))
            }
            Fatal::Internal(message) => out.push_str(&format!(
                "{{\"ended\":\"internal\",\"message\":{},\"status\":{status}}}",
                quote(message)
            )),
        },
    }
    out.push_str(",\"statuses\":[");
    for (index, entry) in step.statuses.iter().enumerate() {
        if index > 0 {
            out.push(',');
        }
        let stages: Vec<String> = entry.iter().map(i32::to_string).collect();
        out.push_str(&format!("[{}]", stages.join(",")));
    }
    out.push_str(&format!("],\"memory\":{memory}"));
    if matches!(step.status, Status::Done(_))
        && let Some(span) = &step.terminal
    {
        out.push_str(&format!(
            ",\"terminal\":{{\"open\":{},\"start\":{},\"end\":{}}}",
            quote(&span.open.to_string()),
            span.start,
            span.end
        ));
    }
    if matches!(step.status, Status::Done(_))
        && let Some(end) = &step.end
    {
        out.push_str(&format!(
            ",\"end\":{{\"cwd\":{},\"bytes\":{}",
            quote(&end.cwd),
            end.bytes
        ));
        if let Some(exported) = &end.exported {
            let pairs: Vec<String> = exported
                .iter()
                .map(|(name, value)| format!("[{},{}]", quote(name), quote(value)))
                .collect();
            out.push_str(&format!(",\"env\":[{}]", pairs.join(",")));
        }
        out.push('}');
    }
    out.push('}');
    out
}

pub fn encode_request(key: &RequestKey, request: &Request) -> String {
    let key = quote(&key.to_string());
    match request {
        Request::Read {
            path,
            open,
            offset,
            length,
            terminal,
        } => {
            format!(
                "{{\"key\":{key},\"op\":\"read\",\"path\":{},\"open\":{},\"offset\":{offset},\"length\":{length},\"terminal\":{terminal}}}",
                quote(path),
                quote(&open.to_string())
            )
        }
        Request::Write { path, data, mode } => {
            let mode = match mode {
                WriteMode::Truncate => "truncate",
                WriteMode::Append => "append",
                WriteMode::CreateNew => "create_new",
            };
            format!(
                "{{\"key\":{key},\"op\":\"write\",\"path\":{},\"data\":\"{}\",\"mode\":\"{mode}\"}}",
                quote(path),
                base64_encode(data)
            )
        }
        Request::Touch { path } => format!(
            "{{\"key\":{key},\"op\":\"touch\",\"path\":{}}}",
            quote(path)
        ),
        Request::Stat { path } => {
            format!("{{\"key\":{key},\"op\":\"stat\",\"path\":{}}}", quote(path))
        }
        Request::List { path, after } => format!(
            "{{\"key\":{key},\"op\":\"list\",\"path\":{},\"after\":{}}}",
            quote(path),
            after.as_deref().map_or_else(|| "null".to_owned(), quote)
        ),
        Request::Mkdir { path, parents } => {
            format!(
                "{{\"key\":{key},\"op\":\"mkdir\",\"path\":{},\"parents\":{parents}}}",
                quote(path)
            )
        }
        Request::Remove { path, recursive } => {
            format!(
                "{{\"key\":{key},\"op\":\"remove\",\"path\":{},\"recursive\":{recursive}}}",
                quote(path)
            )
        }
        Request::Copy {
            from,
            to,
            recursive,
            replace,
        } => format!(
            "{{\"key\":{key},\"op\":\"copy\",\"from\":{},\"to\":{},\"recursive\":{recursive},\"replace\":{replace}}}",
            quote(from),
            quote(to)
        ),
        Request::Move { from, to, replace } => {
            format!(
                "{{\"key\":{key},\"op\":\"move\",\"from\":{},\"to\":{},\"replace\":{replace}}}",
                quote(from),
                quote(to)
            )
        }
        Request::Chmod { path, executable } => format!(
            "{{\"key\":{key},\"op\":\"chmod\",\"path\":{},\"executable\":{executable}}}",
            quote(path)
        ),
        Request::Value { kind } => format!(
            "{{\"key\":{key},\"op\":\"value\",\"name\":{}}}",
            quote(kind.as_wire())
        ),
        Request::Wait { millis } => {
            format!("{{\"key\":{key},\"op\":\"wait\",\"millis\":{millis}}}")
        }
        Request::Start {
            name,
            args,
            cwd,
            piped,
        } => {
            let args: Vec<String> = args.iter().map(|a| quote(a)).collect();
            format!(
                "{{\"key\":{key},\"op\":\"start\",\"name\":{},\"args\":[{}],\"cwd\":{},\"piped\":{piped}}}",
                quote(name),
                args.join(","),
                quote(cwd)
            )
        }
        Request::Feed { program, data, eof } => format!(
            "{{\"key\":{key},\"op\":\"feed\",\"program\":{},\"data\":\"{}\",\"eof\":{eof}}}",
            quote(&program.to_string()),
            base64_encode(data)
        ),
        Request::Drop { program } => format!(
            "{{\"key\":{key},\"op\":\"drop\",\"program\":{}}}",
            quote(&program.to_string())
        ),
        Request::Lookup {
            candidates,
            command,
        } => {
            let candidates: Vec<String> = candidates.iter().map(|c| quote(c)).collect();
            format!(
                "{{\"key\":{key},\"op\":\"lookup\",\"candidates\":[{}],\"command\":{}}}",
                candidates.join(","),
                command.as_deref().map_or_else(|| "null".to_owned(), quote)
            )
        }
        Request::Execute {
            path,
            args,
            cwd,
            piped,
            env,
            interpreter,
            arg0,
            timeout_ms,
        } => {
            let args: Vec<String> = args.iter().map(|a| quote(a)).collect();
            let env: Vec<String> = env
                .iter()
                .map(|(k, v)| format!("[{},{}]", quote(k), quote(v)))
                .collect();
            format!(
                "{{\"key\":{key},\"op\":\"execute\",\"path\":{},\"args\":[{}],\"cwd\":{},\"piped\":{piped},\"env\":[{}],\"interpreter\":{interpreter},\"arg0\":{},\"timeout_ms\":{}}}",
                quote(path),
                args.join(","),
                quote(cwd),
                env.join(","),
                arg0.as_deref().map_or_else(|| "null".to_owned(), quote),
                timeout_ms.map_or_else(|| "null".to_owned(), |ms| ms.to_string()),
            )
        }
    }
}

/// Why a line could not start, as the module answers `start`.
pub fn encode_start_error(error: &StartError) -> String {
    let (kind, message, fields) = start_fields(error);
    let mut pairs = vec![
        format!("\"kind\":\"{kind}\""),
        format!("\"message\":{}", quote(&message)),
    ];
    for (name, field) in &fields {
        let value = match field {
            StartField::Count(count) => count.to_string(),
            StartField::Flag(flag) => flag.to_string(),
            StartField::Text(text) => quote(text),
            StartField::Texts(texts) => {
                let quoted: Vec<String> = texts.iter().map(|t| quote(t)).collect();
                format!("[{}]", quoted.join(","))
            }
        };
        pairs.push(format!("{}:{value}", quote(name)));
    }
    format!("{{\"error\":{{{}}}}}", pairs.join(","))
}

/// One field of a start error beside its kind and message.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum StartField {
    Count(u64),
    Flag(bool),
    Text(String),
    Texts(Vec<String>),
}

/// A start error's kind, message and the fields it carries: a place for a syntax error or a
/// refusal, what was expected and whether the text ended too soon for a syntax error, the
/// construct and reason for a refusal, and the budget key and limit for a budget.
fn start_fields(error: &StartError) -> (&'static str, String, Vec<(String, StartField)>) {
    let place = |at: &Position| {
        vec![
            ("line".to_owned(), StartField::Count(u64::from(at.line))),
            ("column".to_owned(), StartField::Count(u64::from(at.column))),
            ("offset".to_owned(), StartField::Count(u64::from(at.offset))),
        ]
    };
    match error {
        StartError::Parse(ParseError::Syntax(syntax)) => {
            let mut fields = place(&syntax.at);
            let expected = syntax.expected.iter().map(|e| (*e).to_owned()).collect();
            fields.push(("expected".to_owned(), StartField::Texts(expected)));
            fields.push(("incomplete".to_owned(), StartField::Flag(syntax.incomplete)));
            ("syntax", syntax.message.clone(), fields)
        }
        StartError::Parse(ParseError::Refused(at, construct, reason)) => {
            let mut fields = place(at);
            fields.push((
                "construct".to_owned(),
                StartField::Text((*construct).to_owned()),
            ));
            fields.push(("reason".to_owned(), StartField::Text((*reason).to_owned())));
            ("refused", format!("{construct}: {reason}"), fields)
        }
        StartError::Parse(ParseError::Budget(which, limit)) | StartError::Budget(which, limit) => (
            "budget",
            format!("{which} budget of {limit} exceeded"),
            vec![
                (
                    "budget".to_owned(),
                    StartField::Text(which.as_str().to_owned()),
                ),
                ("limit".to_owned(), StartField::Count(*limit)),
            ],
        ),
    }
}

// ---------------------------------------------------------------------------
// The host's half: what it sends, and how it reads what comes back
// ---------------------------------------------------------------------------

/// The `start` document for a line and its configuration.
pub fn encode_start(source: &str, config: &Config) -> String {
    let pairs: Vec<String> = config
        .env
        .iter()
        .map(|(k, v)| format!("[{},{}]", quote(k), quote(v)))
        .collect();
    let args: Vec<String> = config.args.iter().map(|a| quote(a)).collect();
    let named = |wanted: ProgramKind| -> Vec<String> {
        config
            .programs
            .iter()
            .filter(|(_, kind)| *kind == wanted)
            .map(|(name, _)| quote(name))
            .collect()
    };
    let programs = named(ProgramKind::Library);
    let host_programs = named(ProgramKind::Host);
    let host_manuals: Vec<String> = config
        .host_manuals
        .iter()
        .map(|(k, v)| format!("[{},{}]", quote(k), quote(v)))
        .collect();
    let host_spellings: Vec<String> = config
        .host_spellings
        .iter()
        .map(|(k, v)| format!("[{},{}]", quote(k), quote(v)))
        .collect();
    let refused_programs: Vec<String> = config.refused_programs.iter().map(|p| quote(p)).collect();
    let refused_builtins: Vec<String> = config.refused_builtins.iter().map(|p| quote(p)).collect();
    let l = &config.limits;
    format!(
        "{{\"source\":{},\"env\":[{}],\"cwd\":{},\"name\":{},\"args\":[{}],\"stdin\":\"{}\",\"programs\":[{}],\"host_programs\":[{}],\"pid\":{},\"brand\":{},\"host_manuals\":[{}],\"host_spellings\":[{}],\"default_path\":{},\"refused_programs\":[{}],\"refused_builtins\":[{}],\"limits\":{{\"memory_bytes\":{},\"loop_iterations\":{},\"function_depth\":{},\"nesting\":{},\"slice\":{},\"output_bytes\":{},\"verb_calls\":{},\"source_bytes\":{},\"tokens\":{},\"depth\":{},\"pipeline_stages\":{}}}}}",
        quote(source),
        pairs.join(","),
        quote(&config.cwd),
        quote(&config.name),
        args.join(","),
        base64_encode(&config.stdin),
        programs.join(","),
        host_programs.join(","),
        config.pid,
        quote(&config.brand),
        host_manuals.join(","),
        host_spellings.join(","),
        quote(&config.default_path),
        refused_programs.join(","),
        refused_builtins.join(","),
        l.memory_bytes,
        l.loop_iterations,
        l.function_depth,
        l.nesting,
        l.slice,
        l.output_bytes,
        l.verb_calls,
        l.parse.source_bytes,
        l.parse.tokens,
        l.parse.depth,
        l.parse.pipeline_stages,
    )
}

/// The `step` document for the replies to what the machine asked.
pub fn encode_replies(replies: &[(RequestKey, Reply)]) -> String {
    let items: Vec<String> = replies
        .iter()
        .map(|(key, reply)| {
            let key = quote(&key.to_string());
            match reply {
                Reply::Data { bytes, eof } => format!(
                    "{{\"key\":{key},\"reply\":\"data\",\"bytes\":\"{}\",\"eof\":{eof}}}",
                    base64_encode(bytes)
                ),
                Reply::Done => format!("{{\"key\":{key},\"reply\":\"done\"}}"),
                Reply::Stat {
                    kind,
                    size,
                    executable,
                    readable,
                    writable,
                    modified,
                } => format!(
                    "{{\"key\":{key},\"reply\":\"stat\",\"kind\":\"{}\",\"size\":{size},\"executable\":{executable},\"readable\":{readable},\"writable\":{writable},\"modified\":{}}}",
                    kind.as_wire(),
                    modified.map_or_else(|| "null".to_owned(), |m| m.to_string())
                ),
                Reply::Entries { entries, next } => {
                    let listed: Vec<String> = entries
                        .iter()
                        .map(|e| {
                            format!(
                                "{{\"name\":{},\"kind\":\"{}\",\"executable\":{},\"readable\":{},\"writable\":{}}}",
                                quote(&e.name),
                                e.kind.as_wire(),
                                e.executable,
                                e.readable,
                                e.writable
                            )
                        })
                        .collect();
                    format!(
                        "{{\"key\":{key},\"reply\":\"entries\",\"entries\":[{}],\"next\":{}}}",
                        listed.join(","),
                        next.as_deref().map_or_else(|| "null".to_owned(), quote)
                    )
                }
                Reply::Found { entries } => {
                    let found: Vec<String> = entries
                        .iter()
                        .map(|e| {
                            format!(
                                "{{\"index\":{},\"kind\":\"{}\",\"executable\":{},\"readable\":{}}}",
                                e.index,
                                e.kind.as_wire(),
                                e.executable,
                                e.readable
                            )
                        })
                        .collect();
                    format!(
                        "{{\"key\":{key},\"reply\":\"found\",\"entries\":[{}]}}",
                        found.join(",")
                    )
                }
                Reply::Text(text) => format!(
                    "{{\"key\":{key},\"reply\":\"text\",\"text\":{}}}",
                    quote(text)
                ),
                Reply::Error(error) => format!(
                    "{{\"key\":{key},\"reply\":\"error\",\"error\":\"{}\"}}",
                    error.as_wire()
                ),
                Reply::Library => format!("{{\"key\":{key},\"reply\":\"library\"}}"),
                Reply::Started { input } => {
                    format!("{{\"key\":{key},\"reply\":\"started\",\"input\":{input}}}")
                }
                Reply::Output {
                    stdout,
                    stderr,
                    status,
                } => format!(
                    "{{\"key\":{key},\"reply\":\"output\",\"stdout\":\"{}\",\"stderr\":\"{}\",\"status\":{}}}",
                    base64_encode(stdout),
                    base64_encode(stderr),
                    status.map_or_else(|| "null".to_owned(), |s| s.to_string())
                ),
                Reply::Refused { status, message } => format!(
                    "{{\"key\":{key},\"reply\":\"refused\",\"status\":{status},\"message\":{}}}",
                    quote(message)
                ),
                Reply::TimedOut => format!("{{\"key\":{key},\"reply\":\"timed_out\"}}"),
            }
        })
        .collect();
    format!("[{}]", items.join(","))
}

/// How a step ended, as a host reads it back.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum WireStatus {
    Running,
    Done(i32),
    /// Why the line ended outside its own control, and its status.
    Ended(Fatal, i32),
}

/// One step's answer, as a host reads it back.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct WireStep {
    pub output: Vec<(Stream, Vec<u8>)>,
    pub requests: Vec<(RequestKey, Request)>,
    pub status: WireStatus,
    /// The `PIPESTATUS` of each pipeline of the top level that ended in this step.
    pub statuses: Vec<Vec<i32>>,
    /// Bytes the machine holds, as it counts them.
    pub memory: u64,
    /// The completed terminal plain `cat` stdout byte range, present only on `WireStatus::Done`.
    pub terminal: Option<TerminalSpan>,
    /// Where the line ended, present only on `WireStatus::Done`.
    pub end: Option<EndState>,
}

/// Read what `step` left in the buffer; an `error` document is returned as `Err`.
pub fn decode_step(text: &str) -> Result<WireStep, String> {
    let doc = parse(text)?;
    if let Some(error) = doc.get("error").and_then(Json::text) {
        return Err(error.to_owned());
    }
    let mut output = Vec::new();
    for chunk in doc.get("output").map(Json::list).unwrap_or_default() {
        if let [fd, Json::Text(bytes)] = chunk.list()
            && let Some(fd) = fd.as_u64()
        {
            let stream = if fd == 2 {
                Stream::Stderr
            } else {
                Stream::Stdout
            };
            output.push((stream, base64_decode(bytes)));
        }
    }
    let mut requests = Vec::new();
    for item in doc.get("requests").map(Json::list).unwrap_or_default() {
        requests.push(decode_request(item).ok_or("a request the host cannot read")?);
    }
    let status = doc.get("status").ok_or("a step without a status")?;
    let code = |key: &str| status.i32_or(key, 1);
    let status = if let Some(kind) = status.get("ended").and_then(Json::text) {
        let fatal = match kind {
            "budget" => {
                let budget = status
                    .get("budget")
                    .and_then(Json::text)
                    .and_then(BudgetKey::from_wire)
                    .ok_or("a budget end without a known budget key")?;
                let limit = status.u64_or("limit", 0);
                Fatal::Budget(budget, limit)
            }
            "cancelled" => Fatal::Cancelled,
            "internal" => Fatal::Internal(
                status
                    .get("message")
                    .and_then(Json::text)
                    .unwrap_or_default()
                    .to_owned(),
            ),
            other => return Err(format!("an unknown end kind: {other}")),
        };
        WireStatus::Ended(fatal, code("status"))
    } else if status.get("done").is_some() {
        WireStatus::Done(code("done"))
    } else {
        WireStatus::Running
    };
    let mut statuses = Vec::new();
    for entry in doc.get("statuses").map(Json::list).unwrap_or_default() {
        let stages: Option<Vec<i32>> = entry
            .list()
            .iter()
            .map(|stage| stage.as_i64().and_then(|n| i32::try_from(n).ok()))
            .collect();
        statuses.push(stages.ok_or("a status the host cannot read")?);
    }
    let terminal = if matches!(status, WireStatus::Done(_))
        && let Some(obj @ Json::Object(_)) = doc.get("terminal")
    {
        let open = obj
            .get("open")
            .and_then(Json::text)
            .and_then(parse_key)
            .ok_or("a terminal span without an open key")?;
        let start = obj
            .get("start")
            .and_then(Json::as_u64)
            .ok_or("a terminal span without a start offset")?;
        let end = obj
            .get("end")
            .and_then(Json::as_u64)
            .ok_or("a terminal span without an end offset")?;
        Some(TerminalSpan { open, start, end })
    } else {
        None
    };
    let end = if matches!(status, WireStatus::Done(_))
        && let Some(obj @ Json::Object(_)) = doc.get("end")
    {
        let cwd = obj
            .get("cwd")
            .and_then(Json::text)
            .ok_or("an end state without a directory")?;
        let bytes = obj
            .get("bytes")
            .and_then(Json::as_u64)
            .ok_or("an end state without a byte count")?;
        let exported = match obj.get("env") {
            None => None,
            Some(env) => {
                let pairs: Option<Vec<(String, String)>> = env
                    .list()
                    .iter()
                    .map(|pair| match pair.list() {
                        [Json::Text(name), Json::Text(value)] => {
                            Some((name.clone(), value.clone()))
                        }
                        _ => None,
                    })
                    .collect();
                Some(pairs.ok_or("an exported variable the host cannot read")?)
            }
        };
        Some(EndState {
            cwd: cwd.to_owned(),
            bytes,
            exported,
        })
    } else {
        None
    };
    Ok(WireStep {
        output,
        requests,
        status,
        statuses,
        memory: doc.u64_or("memory", 0),
        terminal,
        end,
    })
}

/// One request as `encode_request` wrote it.
pub fn decode_request(item: &Json) -> Option<(RequestKey, Request)> {
    let key = parse_key(item.get("key")?.text()?)?;
    let text = |name: &str| item.get(name).and_then(Json::text).map(str::to_owned);
    let flag = |name: &str| matches!(item.get(name), Some(Json::Bool(true)));
    let request = match item.get("op")?.text()? {
        "read" => Request::Read {
            path: text("path")?,
            open: parse_key(item.get("open")?.text()?)?,
            offset: item.u64_or("offset", 0),
            length: item.u64_or("length", 0),
            terminal: flag("terminal"),
        },
        "write" => Request::Write {
            path: text("path")?,
            data: item.get("data").map(Json::bytes).unwrap_or_default(),
            mode: match item.get("mode")?.text()? {
                "append" => WriteMode::Append,
                "create_new" => WriteMode::CreateNew,
                _ => WriteMode::Truncate,
            },
        },
        "touch" => Request::Touch {
            path: text("path")?,
        },
        "stat" => Request::Stat {
            path: text("path")?,
        },
        "list" => Request::List {
            path: text("path")?,
            after: item.get("after").and_then(Json::text).map(str::to_owned),
        },
        "mkdir" => Request::Mkdir {
            path: text("path")?,
            parents: flag("parents"),
        },
        "remove" => Request::Remove {
            path: text("path")?,
            recursive: flag("recursive"),
        },
        "copy" => Request::Copy {
            from: text("from")?,
            to: text("to")?,
            recursive: flag("recursive"),
            replace: flag("replace"),
        },
        "move" => Request::Move {
            from: text("from")?,
            to: text("to")?,
            replace: flag("replace"),
        },
        "chmod" => Request::Chmod {
            path: text("path")?,
            executable: flag("executable"),
        },
        "value" => Request::Value {
            kind: ValueKind::from_wire(&text("name")?)?,
        },
        "wait" => Request::Wait {
            millis: item.u64_or("millis", 0),
        },
        "start" => Request::Start {
            name: text("name")?,
            args: item
                .get("args")
                .map(Json::list)
                .unwrap_or_default()
                .iter()
                .filter_map(|a| a.text().map(str::to_owned))
                .collect(),
            cwd: text("cwd")?,
            piped: flag("piped"),
        },
        "feed" => Request::Feed {
            program: parse_key(&text("program")?)?,
            data: item.get("data").map(Json::bytes).unwrap_or_default(),
            eof: flag("eof"),
        },
        "drop" => Request::Drop {
            program: parse_key(&text("program")?)?,
        },
        "lookup" => Request::Lookup {
            candidates: item
                .get("candidates")
                .map(Json::list)
                .unwrap_or_default()
                .iter()
                .filter_map(|c| c.text().map(str::to_owned))
                .collect(),
            command: item.get("command").and_then(Json::text).map(str::to_owned),
        },
        "execute" => Request::Execute {
            path: text("path")?,
            args: item
                .get("args")
                .map(Json::list)
                .unwrap_or_default()
                .iter()
                .filter_map(|a| a.text().map(str::to_owned))
                .collect(),
            cwd: text("cwd")?,
            piped: flag("piped"),
            env: item
                .get("env")
                .map(Json::list)
                .unwrap_or_default()
                .iter()
                .filter_map(|pair| match pair.list() {
                    [Json::Text(k), Json::Text(v)] => Some((k.clone(), v.clone())),
                    _ => None,
                })
                .collect(),
            interpreter: flag("interpreter"),
            arg0: item.get("arg0").and_then(Json::text).map(str::to_owned),
            timeout_ms: item.get("timeout_ms").and_then(Json::as_u64),
        },
        _ => return None,
    };
    Some((key, request))
}

/// Why `start` refused a line: its kind, its message and the fields its kind carries.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct StartRefusal {
    pub kind: String,
    pub message: String,
    pub fields: Vec<(String, StartField)>,
}

/// Read what `start` left in the buffer: started, or why not.
pub fn decode_started(text: &str) -> Result<(), StartRefusal> {
    let refusal = |kind: &str, message: String| StartRefusal {
        kind: kind.to_owned(),
        message,
        fields: Vec::new(),
    };
    let doc = parse(text).map_err(|message| refusal("internal", message))?;
    match doc.get("error") {
        None => Ok(()),
        Some(Json::Text(message)) => Err(refusal("internal", message.clone())),
        Some(error) => {
            let mut fields = Vec::new();
            if let Json::Object(pairs) = error {
                for (name, value) in pairs {
                    let field = match value {
                        Json::Uint(n) => StartField::Count(*n),
                        Json::Int(n) => StartField::Count(u64::try_from(*n).unwrap_or(0)),
                        Json::Bool(flag) => StartField::Flag(*flag),
                        Json::Text(text) if name != "kind" && name != "message" => {
                            StartField::Text(text.clone())
                        }
                        Json::List(items) => StartField::Texts(
                            items
                                .iter()
                                .filter_map(|item| item.text().map(str::to_owned))
                                .collect(),
                        ),
                        _ => continue,
                    };
                    fields.push((name.clone(), field));
                }
            }
            Err(StartRefusal {
                kind: error
                    .get("kind")
                    .and_then(Json::text)
                    .unwrap_or("internal")
                    .to_owned(),
                message: error
                    .get("message")
                    .and_then(Json::text)
                    .unwrap_or_default()
                    .to_owned(),
                fields,
            })
        }
    }
}

/// A JSON string literal.
pub fn quote(text: &str) -> String {
    let mut out = String::from("\"");
    for ch in text.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if u32::from(c) < 0x20 => out.push_str(&format!("\\u{:04x}", u32::from(c))),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

// ---------------------------------------------------------------------------
// A small JSON reader
// ---------------------------------------------------------------------------

pub fn parse(text: &str) -> Result<Json, String> {
    let mut reader = Reader {
        text,
        bytes: text.as_bytes(),
        pos: 0,
    };
    let value = reader.value(0)?;
    reader.blank();
    if reader.pos < reader.bytes.len() {
        return Err("trailing text after the document".to_owned());
    }
    Ok(value)
}

struct Reader<'a> {
    text: &'a str,
    bytes: &'a [u8],
    pos: usize,
}

impl Reader<'_> {
    fn peek(&self) -> Option<u8> {
        self.bytes.get(self.pos).copied()
    }

    fn bump(&mut self) {
        self.pos = self.pos.saturating_add(1);
    }

    fn blank(&mut self) {
        while self
            .peek()
            .is_some_and(|b| matches!(b, b' ' | b'\t' | b'\n' | b'\r'))
        {
            self.bump();
        }
    }

    fn eat(&mut self, ch: u8) -> Result<(), String> {
        self.blank();
        if self.peek() == Some(ch) {
            self.bump();
            Ok(())
        } else {
            Err(format!("expected `{}` at {}", char::from(ch), self.pos))
        }
    }

    fn value(&mut self, depth: u32) -> Result<Json, String> {
        if depth > DEPTH {
            return Err("document nested too deep".to_owned());
        }
        self.blank();
        match self.peek() {
            Some(b'{') => {
                self.bump();
                let mut fields = Vec::new();
                self.blank();
                if self.peek() == Some(b'}') {
                    self.bump();
                    return Ok(Json::Object(fields));
                }
                loop {
                    self.blank();
                    let key = self.string()?;
                    self.eat(b':')?;
                    let value = self.value(depth.saturating_add(1))?;
                    fields.push((key, value));
                    self.blank();
                    match self.peek() {
                        Some(b',') => self.bump(),
                        Some(b'}') => {
                            self.bump();
                            return Ok(Json::Object(fields));
                        }
                        _ => return Err(format!("expected `,` or `}}` at {}", self.pos)),
                    }
                }
            }
            Some(b'[') => {
                self.bump();
                let mut items = Vec::new();
                self.blank();
                if self.peek() == Some(b']') {
                    self.bump();
                    return Ok(Json::List(items));
                }
                loop {
                    items.push(self.value(depth.saturating_add(1))?);
                    self.blank();
                    match self.peek() {
                        Some(b',') => self.bump(),
                        Some(b']') => {
                            self.bump();
                            return Ok(Json::List(items));
                        }
                        _ => return Err(format!("expected `,` or `]` at {}", self.pos)),
                    }
                }
            }
            Some(b'"') => Ok(Json::Text(self.string()?)),
            Some(b't') => self.word(b"true", Json::Bool(true)),
            Some(b'f') => self.word(b"false", Json::Bool(false)),
            Some(b'n') => self.word(b"null", Json::Null),
            Some(_) => {
                let start = self.pos;
                while self
                    .peek()
                    .is_some_and(|b| b.is_ascii_digit() || matches!(b, b'-' | b'+'))
                {
                    self.bump();
                }
                let slice = self.text.get(start..self.pos).unwrap_or_default();
                if slice.starts_with('-') {
                    slice
                        .parse::<i64>()
                        .map(Json::Int)
                        .map_err(|_| format!("bad number at {start}"))
                } else {
                    slice
                        .parse::<u64>()
                        .map(Json::Uint)
                        .map_err(|_| format!("bad number at {start}"))
                }
            }
            None => Err("unexpected end of the document".to_owned()),
        }
    }

    fn word(&mut self, word: &[u8], value: Json) -> Result<Json, String> {
        for &expected in word {
            if self.peek() != Some(expected) {
                return Err(format!("bad literal at {}", self.pos));
            }
            self.bump();
        }
        Ok(value)
    }

    fn hex4(&mut self) -> Result<u16, String> {
        let end = self.pos.saturating_add(4);
        let hex = self
            .text
            .get(self.pos..end)
            .ok_or_else(|| "a bad \\u escape".to_owned())?;
        self.pos = end;
        u16::from_str_radix(hex, 16).map_err(|_| "a bad \\u escape".to_owned())
    }

    fn string(&mut self) -> Result<String, String> {
        if self.peek() != Some(b'"') {
            return Err(format!("expected a string at {}", self.pos));
        }
        self.bump();
        let mut out = String::new();
        let mut chunk_start = self.pos;
        loop {
            let Some(byte) = self.peek() else {
                return Err("an unterminated string".to_owned());
            };
            match byte {
                b'"' => {
                    out.push_str(self.text.get(chunk_start..self.pos).unwrap_or_default());
                    self.bump();
                    return Ok(out);
                }
                b'\\' => {
                    out.push_str(self.text.get(chunk_start..self.pos).unwrap_or_default());
                    self.bump();
                    let Some(escape) = self.peek() else {
                        return Err("an unterminated escape".to_owned());
                    };
                    self.bump();
                    match escape {
                        b'n' => out.push('\n'),
                        b't' => out.push('\t'),
                        b'r' => out.push('\r'),
                        b'b' => out.push('\u{8}'),
                        b'f' => out.push('\u{c}'),
                        b'u' => {
                            let code = self.hex4()?;
                            if (0xD800..=0xDBFF).contains(&code)
                                && self.bytes.get(self.pos..self.pos.saturating_add(2))
                                    == Some(b"\\u")
                            {
                                self.pos = self.pos.saturating_add(2);
                                let low = self.hex4()?;
                                if (0xDC00..=0xDFFF).contains(&low) {
                                    let combined = 0x10000u32
                                        .saturating_add(
                                            u32::from(code).saturating_sub(0xD800) << 10,
                                        )
                                        .saturating_add(u32::from(low).saturating_sub(0xDC00));
                                    out.push(char::from_u32(combined).unwrap_or('\u{fffd}'));
                                } else {
                                    out.push('\u{fffd}');
                                }
                            } else {
                                out.push(char::from_u32(u32::from(code)).unwrap_or('\u{fffd}'));
                            }
                        }
                        other if other.is_ascii() => out.push(char::from(other)),
                        _ => {
                            self.pos = self.pos.saturating_sub(1);
                            if let Some(ch) =
                                self.text.get(self.pos..).and_then(|s| s.chars().next())
                            {
                                out.push(ch);
                                self.pos = self.pos.saturating_add(ch.len_utf8());
                            }
                        }
                    }
                    chunk_start = self.pos;
                }
                _ => self.bump(),
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Base64
// ---------------------------------------------------------------------------

const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/// Each byte's sextet, or `INVALID` for a byte that is no base64 digit: one lookup per byte.
// Built at compile time, where an index out of range fails the build and never a call.
#[allow(clippy::indexing_slicing, clippy::arithmetic_side_effects)]
const DECODE: [u8; 256] = {
    let mut table = [INVALID; 256];
    let mut index = 0;
    while index < ALPHABET.len() {
        table[ALPHABET[index] as usize] = index as u8;
        index += 1;
    }
    table
};
const INVALID: u8 = 0xff;

pub fn base64_encode(bytes: &[u8]) -> String {
    let mut out = String::with_capacity(bytes.len().div_ceil(3).saturating_mul(4));
    for chunk in bytes.chunks(3) {
        let b0 = u32::from(chunk.first().copied().unwrap_or(0));
        let b1 = u32::from(chunk.get(1).copied().unwrap_or(0));
        let b2 = u32::from(chunk.get(2).copied().unwrap_or(0));
        let n = (b0 << 16) | (b1 << 8) | b2;
        for (index, shift) in [18u32, 12, 6, 0].iter().enumerate() {
            if index <= chunk.len() {
                let sextet = usize::try_from((n >> shift) & 63).unwrap_or(0);
                out.push(char::from(ALPHABET.get(sextet).copied().unwrap_or(b'A')));
            } else {
                out.push('=');
            }
        }
    }
    out
}

pub fn base64_decode(text: &str) -> Vec<u8> {
    let mut out = Vec::with_capacity((text.len() / 4).saturating_mul(3));
    let mut buffer = 0u32;
    let mut bits = 0u32;
    for byte in text.bytes() {
        let value = DECODE.get(usize::from(byte)).copied().unwrap_or(INVALID);
        if value == INVALID {
            continue;
        }
        buffer = (buffer << 6) | u32::from(value);
        bits = bits.saturating_add(6);
        if bits >= 8 {
            bits = bits.saturating_sub(8);
            out.push(u8::try_from((buffer >> bits) & 0xff).unwrap_or(0));
        }
    }
    out
}
