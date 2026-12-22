//! The machine: it runs a parsed line and does no IO. Its one entry is
//! [`Machine::step`]: given the replies to what it asked, it runs until it
//! needs something, is done, or has spent its slice, and returns. What it
//! needs is a [`Request`], keyed by its place in the walk of the line, so
//! two runs of one line over one world ask the same keys in the same order.

mod arith;
pub(crate) mod bounds;
pub(crate) mod builtins;
pub use builtins::builtin_names;
pub(crate) use builtins::read_answer;
pub(crate) mod children;
mod deparse;
pub(crate) mod exec;
mod expand;
pub(crate) mod files;
pub(crate) mod io;
pub mod pattern;
mod policy;
mod printf;
mod quote;
pub mod regex;
pub(crate) mod shell;
mod test;
mod vars;

use policy::check_refused;

use std::cell::RefCell;
use std::fmt;
use std::future::Future;
use std::pin::Pin;
use std::rc::Rc;
use std::task::{Context, Poll, Waker};

use crate::syntax::ast::Script;
use crate::syntax::{ParseError, ParseLimits, parse};

pub use crate::syntax::BudgetKey;
pub use exec::{Ctx, Flow};
pub use io::Stream;
pub use shell::Shell;

// ---------------------------------------------------------------------------
// What a host sets
// ---------------------------------------------------------------------------

/// The budgets a line runs under. A host may set any of them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Limits {
    pub parse: ParseLimits,
    /// Bytes the machine may hold at once: variables, buffers, output and the tree.
    pub memory_bytes: usize,
    /// Loop iterations across the whole line.
    pub loop_iterations: u64,
    /// Nested function calls.
    pub function_depth: u32,
    /// Compound commands, substitutions and function bodies open at once, inside one another.
    pub nesting: u32,
    /// Machine operations between two returns from `step`, when nothing is asked.
    pub slice: u64,
    /// Bytes the line may write to its standard output and error, together.
    pub output_bytes: u64,
    /// Requests the line may send that its host may answer with a call of a verb: every request
    /// but a `Value`, a `Wait`, a `Feed` and a `Drop`, which the host answers without one.
    pub verb_calls: u64,
}

/// 64 MiB: the tree of a full-size line, its variables and its buffers.
pub const MEMORY_BYTES: usize = 64 << 20;
pub const LOOP_ITERATIONS: u64 = 1_000_000;
pub const FUNCTION_DEPTH: u32 = 256;
/// A thousand levels: a function at its full depth of calls, each holding a few compound commands.
pub const NESTING: u32 = 1_000;
/// About a millisecond of work on a laptop between two returns.
pub const SLICE: u64 = 10_000;
/// 16 MiB: far past any listing or file a caller reads back, and a bound on a line that only prints.
pub const OUTPUT_BYTES: u64 = 16 << 20;
/// Ten thousand: a loop over every file of a large directory, a hundredth of what a line
/// sends at memory speed before its deadline.
pub const VERB_CALLS: u64 = 10_000;

impl Default for Limits {
    fn default() -> Self {
        Limits {
            parse: ParseLimits::default(),
            memory_bytes: MEMORY_BYTES,
            loop_iterations: LOOP_ITERATIONS,
            function_depth: FUNCTION_DEPTH,
            nesting: NESTING,
            slice: SLICE,
            output_bytes: OUTPUT_BYTES,
            verb_calls: VERB_CALLS,
        }
    }
}

/// How a host lets a program name run.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ProgramKind {
    /// The crate's own implementation, run inside the machine over requests.
    Library,
    /// A program the host resolves at each start: it runs it, refuses it, or hands it back
    /// to the library's program of that name. `type` and `command -v` name it a builtin, at
    /// no path.
    Host,
}

/// Everything a line starts with.
#[derive(Clone, Debug)]
pub struct Config {
    /// The environment the line inherits.
    pub env: Vec<(String, String)>,
    /// The absolute working directory.
    pub cwd: String,
    /// `$0`.
    pub name: String,
    /// `$1` and on.
    pub args: Vec<String>,
    /// Bytes the line reads from its standard input.
    pub stdin: Vec<u8>,
    /// The programs the host mounts, by name.
    pub programs: Vec<(String, ProgramKind)>,
    /// The value of `$$`, which a host chooses.
    pub pid: u32,
    pub limits: Limits,
    /// Brand printed in `NAME --version`, e.g. `sort (shell) 0.1.0`.
    pub brand: String,
    /// Host-provided manuals (both host-only programs and overrides of library manuals).
    pub host_manuals: Vec<(String, String)>,
    /// Host-provided short names mapping an alias to the canonical manual name.
    pub host_spellings: Vec<(String, String)>,
    /// The default `PATH` searched by `command -p`, whatever the line changes `PATH` to.
    pub default_path: String,
    /// Bare command names refused outright before `PATH` lookup (never reported by `type`/`which`/`hash`).
    pub refused_programs: Vec<String>,
    /// Builtins of bash the caller may not run: each answers as a file on `PATH` the caller lacks.
    pub refused_builtins: Vec<String>,
}

impl Default for Config {
    fn default() -> Self {
        Config {
            env: Vec::new(),
            cwd: "/".to_owned(),
            name: "bash".to_owned(),
            args: Vec::new(),
            stdin: Vec::new(),
            programs: Vec::new(),
            pid: 1000,
            limits: Limits::default(),
            brand: crate::manuals::DEFAULT_BRAND.to_owned(),
            host_manuals: Vec::new(),
            host_spellings: Vec::new(),
            default_path: "/bin".to_owned(),
            refused_programs: Vec::new(),
            refused_builtins: Vec::new(),
        }
    }
}

// ---------------------------------------------------------------------------
// Requests and replies
// ---------------------------------------------------------------------------

/// A request's place in the walk: the path of the task that asked, then its ordinal there.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct RequestKey {
    pub task: Vec<u32>,
    pub ordinal: u32,
}

impl fmt::Display for RequestKey {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let path: Vec<String> = self.task.iter().map(u32::to_string).collect();
        write!(f, "{}#{}", path.join("."), self.ordinal)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum WriteMode {
    /// Replace the file, creating it.
    Truncate,
    /// Add to the end, creating it.
    Append,
    /// Create the file; refuse when it exists.
    CreateNew,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum EntryKind {
    File,
    Directory,
}

impl EntryKind {
    /// Wire name of this entry kind.
    pub const fn as_wire(self) -> &'static str {
        match self {
            EntryKind::File => "file",
            EntryKind::Directory => "directory",
        }
    }

    /// Decode a wire entry kind name.
    pub fn from_wire(name: &str) -> Option<EntryKind> {
        match name {
            "file" => Some(EntryKind::File),
            "directory" => Some(EntryKind::Directory),
            _ => None,
        }
    }
}

/// Every non-deterministic or host-provided value the machine may ask its host for.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ValueKind {
    /// Seconds since the Unix epoch.
    Time,
    /// A host-provided pseudo-random integer in `0..32768`.
    Random,
    /// The principal the line runs as.
    User,
    /// The host's own hostname.
    Hostname,
    /// The host's own system name.
    System,
    /// Milliseconds on the host's monotonic clock, from no fixed start: two readings measure what
    /// a call between them spent.
    Clock,
}

impl ValueKind {
    /// Every value kind the machine can ask for.
    pub const ALL: &[ValueKind] = &[
        ValueKind::Time,
        ValueKind::Random,
        ValueKind::User,
        ValueKind::Hostname,
        ValueKind::System,
        ValueKind::Clock,
    ];

    /// Canonical wire name of this value kind.
    pub const fn as_wire(self) -> &'static str {
        match self {
            ValueKind::Time => "time",
            ValueKind::Random => "random",
            ValueKind::User => "user",
            ValueKind::Hostname => "hostname",
            ValueKind::System => "system",
            ValueKind::Clock => "clock",
        }
    }

    /// Decode a canonical wire value name.
    pub fn from_wire(name: &str) -> Option<ValueKind> {
        match name {
            "time" => Some(ValueKind::Time),
            "random" => Some(ValueKind::Random),
            "user" => Some(ValueKind::User),
            "hostname" => Some(ValueKind::Hostname),
            "system" => Some(ValueKind::System),
            "clock" => Some(ValueKind::Clock),
            _ => None,
        }
    }
}

/// Every effect the machine can ask of its host. Paths are always absolute.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Request {
    /// Up to `length` bytes of a file from `offset`, for the open whose first read had the key
    /// `open`: each open is judged again, and every read of one open sees the version it saw.
    Read {
        path: String,
        open: RequestKey,
        offset: u64,
        length: u64,
        terminal: bool,
    },
    Write {
        path: String,
        data: Vec<u8>,
        mode: WriteMode,
    },
    /// Create an empty file if none is there.
    Touch {
        path: String,
    },
    Stat {
        path: String,
    },
    /// One page of a directory's children: those after the key `after`, the `next` of the page
    /// before, or the first page when it is `None`. The key is the host's, handed back as given.
    List {
        path: String,
        after: Option<String>,
    },
    Mkdir {
        path: String,
        parents: bool,
    },
    Remove {
        path: String,
        recursive: bool,
    },
    /// `replace` is set only where the program saw a file at `to` and its options accepted
    /// replacing it; an unmarked transfer onto a file is refused `Exists`.
    Copy {
        from: String,
        to: String,
        recursive: bool,
        replace: bool,
    },
    Move {
        from: String,
        to: String,
        replace: bool,
    },
    /// Set or clear a file's executable bit. A directory answers `Done` and changes nothing.
    Chmod {
        path: String,
        executable: bool,
    },
    /// A value that is not a function of the line.
    Value {
        kind: ValueKind,
    },
    /// Answer `Done` once `millis` have passed on the host's clock. The machine never waits
    /// itself: a host waits without holding the machine, and answers at the line's deadline
    /// when that comes first, which then ends the line.
    Wait {
        millis: u64,
    },
    /// Run the program `name`, which is no builtin, function or mounted library program. The host
    /// resolves it: its own program, the library's, a refusal, or not found. `piped` says the
    /// program's standard input is directly connected: the simple command that starts it is a
    /// pipeline's stage after the first, or redirects its own input from something to read.
    Start {
        name: String,
        args: Vec<String>,
        cwd: String,
        piped: bool,
    },
    /// Give a program the host runs the next bytes of its standard input, `eof` once they end,
    /// and take what it has written since. `program` is the key of its `Start` or `Execute`.
    Feed {
        program: RequestKey,
        data: Vec<u8>,
        eof: bool,
    },
    /// Leave a program before its status came: its reader has gone, or its input cannot be read.
    /// The host ends it, lets go of all it holds for it, and answers `Done`; no `Feed` of it follows.
    Drop {
        program: RequestKey,
    },
    /// Look up command candidates on `PATH` (or a single slash path) in one batch.
    /// `command` is the bare command name when resolving a command to execute, so a miss
    /// may answer with a host hint; `None` for slash paths and query builtins. A single slash
    /// path that goes through a file answers `HostError::NotADirectory`.
    Lookup {
        candidates: Vec<String>,
        command: Option<String>,
    },
    /// Execute a resolved file or tool at `path` via `exec` (or directly as a script when
    /// `interpreter` is true for `bash FILE` / `sh FILE`).
    Execute {
        path: String,
        args: Vec<String>,
        cwd: String,
        piped: bool,
        env: Vec<(String, String)>,
        interpreter: bool,
        arg0: Option<String>,
        timeout_ms: Option<u64>,
    },
}

/// One visible candidate returned in [`Reply::Found`].
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LookupEntry {
    pub index: usize,
    pub kind: EntryKind,
    pub executable: bool,
    pub readable: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Entry {
    pub name: String,
    pub kind: EntryKind,
    /// Whether the file carries the executable bit; false for a directory and for a row shown bare.
    pub executable: bool,
    /// Whether a read of it by the caller would pass: for a directory, whether it may be listed.
    pub readable: bool,
    /// Whether an overwrite by the caller would pass: for a directory, whether a fresh name may
    /// be created directly beneath it.
    pub writable: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum HostError {
    NotFound,
    NotADirectory,
    IsADirectory,
    Exists,
    NotEmpty,
    PermissionDenied,
    Invalid,
    Unsupported,
    /// The store or its backend failed, or a body failed its check: `EIO`.
    Io,
    /// A live mount point the verb may not change: `EBUSY`.
    Busy,
    /// A move or link across mount boundaries: `EXDEV`.
    CrossDevice,
    /// The operation's deadline passed before it finished: `ETIMEDOUT`.
    TimedOut,
    /// A runtime budget was exhausted before the operation could run: `EAGAIN`.
    TemporarilyUnavailable,
}

impl Request {
    /// Whether this request counts against the line's `verb_calls` budget.
    pub const fn is_counted(&self) -> bool {
        !matches!(
            self,
            Request::Value { .. }
                | Request::Wait { .. }
                | Request::Feed { .. }
                | Request::Drop { .. }
        )
    }

    /// Whether the request names an empty path: a program's empty operand, which no host is
    /// asked about, since the kernel answers it `ENOENT` before any lookup.
    pub fn names_empty_path(&self) -> bool {
        match self {
            Request::Read { path, .. }
            | Request::Write { path, .. }
            | Request::Touch { path, .. }
            | Request::Stat { path }
            | Request::List { path, .. }
            | Request::Mkdir { path, .. }
            | Request::Remove { path, .. }
            | Request::Chmod { path, .. } => path.is_empty(),
            Request::Copy { from, to, .. } | Request::Move { from, to, .. } => {
                from.is_empty() || to.is_empty()
            }
            _ => false,
        }
    }
}

impl HostError {
    /// Every error a host may return on the wire.
    pub const ALL: &[HostError] = &[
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

    /// Canonical wire name of this error.
    pub const fn as_wire(self) -> &'static str {
        match self {
            HostError::NotFound => "not_found",
            HostError::NotADirectory => "not_a_directory",
            HostError::IsADirectory => "is_a_directory",
            HostError::Exists => "exists",
            HostError::NotEmpty => "not_empty",
            HostError::PermissionDenied => "permission_denied",
            HostError::Invalid => "invalid",
            HostError::Unsupported => "unsupported",
            HostError::Io => "io",
            HostError::Busy => "busy",
            HostError::CrossDevice => "cross_device",
            HostError::TimedOut => "timed_out",
            HostError::TemporarilyUnavailable => "temporarily_unavailable",
        }
    }

    /// Decode a canonical wire error name.
    pub fn from_wire(name: &str) -> Option<HostError> {
        Some(match name {
            "not_found" => HostError::NotFound,
            "not_a_directory" => HostError::NotADirectory,
            "is_a_directory" => HostError::IsADirectory,
            "exists" => HostError::Exists,
            "not_empty" => HostError::NotEmpty,
            "permission_denied" => HostError::PermissionDenied,
            "invalid" => HostError::Invalid,
            "unsupported" => HostError::Unsupported,
            "io" => HostError::Io,
            "busy" => HostError::Busy,
            "cross_device" => HostError::CrossDevice,
            "timed_out" => HostError::TimedOut,
            "temporarily_unavailable" => HostError::TemporarilyUnavailable,
            _ => return None,
        })
    }

    /// The text a Unix tool prints for it.
    pub fn message(self) -> &'static str {
        match self {
            HostError::NotFound => "No such file or directory",
            HostError::NotADirectory => "Not a directory",
            HostError::IsADirectory => "Is a directory",
            HostError::Exists => "File exists",
            HostError::NotEmpty => "Directory not empty",
            HostError::PermissionDenied => "Permission denied",
            HostError::Invalid => "Invalid argument",
            HostError::Unsupported => "Operation not supported",
            HostError::Io => "Input/output error",
            HostError::Busy => "Device or resource busy",
            HostError::CrossDevice => "Invalid cross-device link",
            HostError::TimedOut => "Connection timed out",
            HostError::TemporarilyUnavailable => "Resource temporarily unavailable",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Reply {
    Data {
        bytes: Vec<u8>,
        eof: bool,
    },
    Done,
    Stat {
        kind: EntryKind,
        size: u64,
        /// Whether the file carries the executable bit; false for a directory and for a bare row.
        executable: bool,
        /// Whether the caller may read it, and may write it, as an `Entry` says.
        readable: bool,
        writable: bool,
        /// When it last changed, in microseconds since the epoch, UTC; `None` where the host keeps
        /// no time, and `-nt` and `-ot` then compare existence alone.
        modified: Option<i64>,
    },
    /// To a `List`: one page of children in byte order of name, and the key of the next page
    /// while more may follow. Every key a host gives is greater, bytewise, than the one asked with.
    Entries {
        entries: Vec<Entry>,
        next: Option<String>,
    },
    /// To a `Lookup`: every candidate the caller can see, by candidate index.
    Found {
        entries: Vec<LookupEntry>,
    },
    Text(String),
    Error(HostError),
    /// To a `Start`: run the library's program of that name.
    Library,
    /// To a `Start` or `Execute`: the host runs the program; feed it. `input` says the program reads its
    /// standard input: without it the machine reads none, and each feed says the input ended.
    Started {
        input: bool,
    },
    /// To a `Feed`: what the program wrote since, and its status once it has exited.
    Output {
        stdout: Vec<u8>,
        stderr: Vec<u8>,
        status: Option<i32>,
    },
    /// To a `Start`, `Lookup`, `Execute`, or `Feed`: the host will not run the program. The line
    /// prints the message and the command exits with the status.
    Refused {
        status: i32,
        message: String,
    },
    /// To an `Execute` or `Feed`: the host ended the call at its `timeout_ms` bound.
    TimedOut,
}

// ---------------------------------------------------------------------------
// What a step returns
// ---------------------------------------------------------------------------

/// Why a line ended before its last command, outside its own control.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Fatal {
    /// A budget was spent: which one and its limit.
    Budget(BudgetKey, u64),
    Cancelled,
    /// A fault in the machine itself; the machine is poisoned.
    Internal(String),
}

/// Bytes one entry of a line's statuses is counted as while the machine holds it.
pub fn status_bytes(entry: &[i32]) -> usize {
    entry.len().saturating_add(1).saturating_mul(4)
}

/// 32 KiB of names and values: many times a working environment, and what a session reads
/// back at the start of every line.
pub const ENV_BYTES: usize = 32_768;
/// The variables a host sets for every line, which a line's end never counts or reports.
pub const HOST_SET: [&str; 2] = ["PWD", "TMPDIR"];
/// The exit status of a line a budget or a cancel ended.
pub const BUDGET_STATUS: i32 = 137;
pub const CANCELLED_STATUS: i32 = 130;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Status {
    /// Asked for something, or spent its slice: call `step` again.
    Running,
    /// The line ended with this exit status.
    Done(i32),
    /// The line ended outside its control, with this status.
    Ended(Fatal, i32),
}

/// The raw stdout byte range written by a completed terminal plain `cat` open.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TerminalSpan {
    pub open: RequestKey,
    pub start: u64,
    pub end: u64,
}

/// Where a line that ran to its end left its top-level shell.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct EndState {
    /// The working directory, as the last `cd` of the top-level shell set it.
    pub cwd: String,
    /// The bytes of the names and values of every exported scalar outside `HOST_SET`.
    pub bytes: u64,
    /// Those variables by name, or `None` when `bytes` is over `ENV_BYTES`.
    pub exported: Option<Vec<(String, String)>>,
}

#[derive(Debug)]
pub struct Step {
    /// What the line printed since the last step, in order.
    pub output: Vec<(Stream, Vec<u8>)>,
    /// What the line asks now. Each must be answered before the line can go on.
    pub requests: Vec<(RequestKey, Request)>,
    pub status: Status,
    /// The `PIPESTATUS` of each pipeline of the line's top level that ended since the last step.
    pub statuses: Vec<Vec<i32>>,
    /// The completed terminal plain `cat` stdout byte range, present only on `Status::Done`.
    pub terminal: Option<TerminalSpan>,
    /// Where the line ended, present only on `Status::Done`.
    pub end: Option<EndState>,
}

/// Why a line could not start.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum StartError {
    Parse(ParseError),
    Budget(BudgetKey, u64),
}

// ---------------------------------------------------------------------------
// The machine
// ---------------------------------------------------------------------------

type Root = Pin<Box<dyn Future<Output = Result<i32, Fatal>>>>;

pub struct Machine {
    hub: io::HubRef,
    root: Option<Root>,
    finished: Option<Status>,
}

impl Machine {
    /// Parse `source` and make a machine ready to run it with an optional library program runner.
    pub fn with_library(
        source: &str,
        config: Config,
        library: Option<exec::LibraryRunner>,
    ) -> Result<Machine, StartError> {
        let script = parse(source, &config.limits.parse).map_err(StartError::Parse)?;
        Machine::from_script_with_library(Rc::new(script), source, config, library)
    }

    /// A machine over a line already parsed, with an optional library program runner.
    pub fn from_script_with_library(
        script: Rc<Script>,
        source: &str,
        config: Config,
        library: Option<exec::LibraryRunner>,
    ) -> Result<Machine, StartError> {
        check_refused(&script).map_err(StartError::Parse)?;
        let limits = config.limits;
        let hub = Rc::new(RefCell::new(io::Hub::new(
            limits.memory_bytes,
            limits.slice,
            limits.loop_iterations,
        )));
        hub.borrow_mut().set_output_limit(limits.output_bytes);
        hub.borrow_mut().set_verb_limit(limits.verb_calls);
        let tree_bytes = script.footprint.saturating_add(source.len());
        hub.borrow_mut()
            .charge(tree_bytes)
            .map_err(|_| StartError::Budget(BudgetKey::MemoryBytes, limits.memory_bytes as u64))?;
        let root = exec::run_line(Rc::clone(&hub), script, Rc::from(source), config, library);
        Ok(Machine {
            hub,
            root: Some(root),
            finished: None,
        })
    }

    /// Give the machine the replies to what it asked, and run it on.
    pub fn step(&mut self, replies: Vec<(RequestKey, Reply)>) -> Step {
        if let Some(status) = &self.finished {
            return Step {
                output: Vec::new(),
                requests: Vec::new(),
                status: status.clone(),
                statuses: Vec::new(),
                terminal: None,
                end: None,
            };
        }
        self.hub.borrow_mut().begin_step(replies);
        let status = self.run();
        let (terminal, end) = if matches!(status, Status::Done(_)) {
            let mut hub = self.hub.borrow_mut();
            (hub.take_terminal(), hub.take_end())
        } else {
            (None, None)
        };
        let batch = self.hub.borrow_mut().finish_step();
        if !matches!(status, Status::Running) {
            self.finished = Some(status.clone());
            self.root = None;
        }
        Step {
            output: batch.output,
            requests: batch.requests,
            status,
            statuses: batch.statuses,
            terminal,
            end,
        }
    }

    /// Stop the line: its next step ends it, as an interrupt would.
    pub fn cancel(&mut self) {
        self.hub.borrow_mut().cancel();
    }

    /// Let the host judge when a step's slice is spent, in place of the machine's own count.
    pub fn set_slice_probe(&mut self, probe: Box<dyn FnMut() -> bool>) {
        self.hub.borrow_mut().set_probe(probe);
    }

    /// Bytes the machine holds now, as it counts them.
    pub fn memory_used(&self) -> usize {
        self.hub.borrow().memory_used()
    }

    fn run(&mut self) -> Status {
        let Some(root) = self.root.as_mut() else {
            return Status::Ended(Fatal::Internal("the machine has no line".to_owned()), 1);
        };
        let mut cx = Context::from_waker(Waker::noop());
        loop {
            self.hub.borrow_mut().clear_progress();
            if self.hub.borrow().is_cancelled() {
                return Status::Ended(Fatal::Cancelled, CANCELLED_STATUS);
            }
            let polled = root.as_mut().poll(&mut cx);
            // A stop a job latched ends the line whatever the foreground did since: the first stop wins.
            let latched = self.hub.borrow().fatal();
            match (latched, polled) {
                (Some(fatal), _) | (None, Poll::Ready(Err(fatal))) => {
                    let status = match fatal {
                        Fatal::Budget(..) => BUDGET_STATUS,
                        Fatal::Cancelled => CANCELLED_STATUS,
                        Fatal::Internal(_) => 1,
                    };
                    return Status::Ended(fatal, status);
                }
                (None, Poll::Ready(Ok(status))) => return Status::Done(status),
                (None, Poll::Pending) => {}
            }
            let hub = self.hub.borrow();
            if hub.is_yielded() || hub.has_pending_requests() {
                return Status::Running;
            }
            if !hub.has_progress() {
                if !hub.has_outstanding() {
                    return Status::Ended(
                        Fatal::Internal("the line waits on nothing".to_owned()),
                        1,
                    );
                }
                return Status::Running;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    #![allow(
        clippy::unwrap_used,
        clippy::expect_used,
        clippy::panic,
        clippy::indexing_slicing,
        clippy::arithmetic_side_effects
    )]

    use super::io::PIPE_CAPACITY;
    use super::{Machine, Reply, Request, RequestKey, Status, Stream};
    use crate::host::MemoryHost;

    /// Bytes of each record a name prints: a numeric prefix, a space, a backslash, and a newline.
    const RECORD: usize = 129;

    #[test]
    fn while_read_drains_a_full_pipe_across_listing_pages() {
        // A slice of 1 yields at every checkpoint, so no count holds for one order of tasks alone.
        for slice in [Some(1), Some(2), Some(5), None] {
            drain_a_full_pipe_across_listing_pages(slice);
        }
    }

    fn drain_a_full_pipe_across_listing_pages(slice: Option<u64>) {
        let page = PIPE_CAPACITY / RECORD + 1;
        let names: Vec<String> = (0..2 * page + 1)
            .map(|n| format!("{n:06} a\\{}", "x".repeat(RECORD - 10)))
            .collect();
        assert_eq!(names[0].len() + 1, RECORD);
        let mut host = MemoryHost::new();
        host.add_dir("/work/d");
        for name in &names {
            host.add_file(&format!("/work/d/{name}"), b"");
        }
        host.list_page = Some(page);
        let mut config = host.config();
        config.cwd = "/work".to_owned();
        if let Some(slice) = slice {
            config.limits.slice = slice;
        }
        let line = "ls d | { test -f /release; while IFS= read -r line; do printf '%s\\n' \"$line\"; done; }";
        let mut machine = Machine::new(line, config).unwrap();
        let mut held: Option<RequestKey> = None;
        let mut released = false;
        let mut replies = Vec::new();
        let mut pages = Vec::new();
        let (mut stdout, mut stderr, mut statuses) = (Vec::new(), Vec::new(), Vec::new());
        for _ in 0..100_000 {
            let step = machine.step(std::mem::take(&mut replies));
            for (stream, bytes) in step.output {
                match stream {
                    Stream::Stdout => stdout.extend_from_slice(&bytes),
                    Stream::Stderr => stderr.extend_from_slice(&bytes),
                }
            }
            statuses.extend(step.statuses);
            let asked = !step.requests.is_empty();
            for (key, request) in step.requests {
                if matches!(&request, Request::Stat { path } if path == "/release") {
                    held = Some(key);
                    continue;
                }
                let reply = host.answer_keyed(&key, &request);
                if let Reply::Entries { entries, .. } = &reply {
                    pages.push(entries.len());
                }
                replies.push((key, reply));
            }
            let status = step.status;
            if !released {
                assert!(
                    matches!(status, Status::Running),
                    "stopped before the pipe filled"
                );
                let hub = machine.hub.borrow();
                if hub.pipe_blocked {
                    assert_eq!(hub.pipe_peak, PIPE_CAPACITY);
                    assert_eq!(pages, vec![page], "a page asked before the reader read");
                    drop(hub);
                    let key = held.take().expect("the reader's stat is held");
                    let reply = host.answer_keyed(
                        &key,
                        &Request::Stat {
                            path: "/release".to_owned(),
                        },
                    );
                    replies.push((key, reply));
                    released = true;
                } else {
                    let yielded = machine.hub.borrow().is_yielded();
                    assert!(
                        asked || !replies.is_empty() || yielded,
                        "the line waits on the held reply alone"
                    );
                }
                continue;
            }
            match status {
                Status::Running => {}
                Status::Done(code) => {
                    assert_eq!(code, 0);
                    assert_eq!(pages, vec![page, page, 1]);
                    assert!(stderr.is_empty(), "{}", String::from_utf8_lossy(&stderr));
                    let want: Vec<u8> = names
                        .iter()
                        .flat_map(|n| format!("{n}\n").into_bytes())
                        .collect();
                    assert_eq!(stdout, want);
                    assert_eq!(statuses, vec![vec![0, 0]]);
                    assert_eq!(machine.hub.borrow().pipe_peak, PIPE_CAPACITY);
                    return;
                }
                Status::Ended(fatal, code) => panic!("ended with {code}: {fatal:?}"),
            }
        }
        panic!("the line did not end");
    }
}
