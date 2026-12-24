//! The programs the crate ships: text transforms over their input, and file
//! programs written against the machine's own requests, so one
//! implementation serves every host that mounts them. Each prints what its
//! GNU counterpart prints for the same input.
//!
//! Each is a builtin of the shell: a command word the shell runs itself, at no
//! path. `type NAME` prints `NAME is a shell builtin`, `command -v NAME` prints
//! `NAME`, and `which NAME` prints nothing and exits 1. The names keep the word
//! "program" in the code; a program, in the documentation, is what `exec` runs.

mod clock;
mod files;
mod grep;
mod identity;
mod inspect;
mod man;
mod modes;
mod pure;
mod run;
pub mod sed;
mod text;

use std::collections::BTreeMap;
use std::future::Future;
use std::pin::Pin;

use crate::machine::exec::{
    BROKEN_PIPE, Runnable, absolute, read_whole, read_whole_terminal, sync_path, write_or_die,
};
use crate::machine::shell::Fd;
use crate::machine::{Ctx, Flow, HostError, Reply, Request, Shell, io};
use crate::manuals;

pub use self::files::{FindHostParse, FindHostTest, parse_find_host};
pub use self::grep::{GrepHostParse, grep_long_names, parse_grep_host};
pub use crate::specs::{
    self, ArgKind, CommandSpec, LongAction, LongSpec, Misuse, OptDoc, OptForm, OptKey, Parsed,
    ParsedOptions, ResolvedLong, argument, getopt, parse_options, resolve,
};

type ProgramFuture<'a> = Pin<Box<dyn Future<Output = Result<i32, Flow>> + 'a>>;
type StdFn = for<'a, 's> fn(&'a mut Prog<'s>, Parsed) -> ProgramFuture<'a>;
type CtxFn = for<'a, 's> fn(&'a Ctx<'a>, &'a mut Prog<'s>, Parsed) -> ProgramFuture<'a>;
type RawFn = for<'a, 's> fn(&'a mut Prog<'s>, &'a [String]) -> ProgramFuture<'a>;
type PreParsedFn = for<'a, 's> fn(&'a mut Prog<'s>, Result<Parsed, Misuse>) -> ProgramFuture<'a>;

/// How a library program receives its arguments and runs.
#[derive(Clone, Copy)]
enum ProgramEntry {
    /// Parsed once by `getopt` before entering the runner; `--help`/`--version`/misuse exit early.
    Standard(StdFn),
    /// Standard `getopt` parse, plus execution context for launching child commands.
    WithCtx(CtxFn),
    /// Programs with pre-getopt word normalization (`chmod`, `head`, `tail`) or their own grammar (`find`).
    Raw(RawFn),
    /// Parsed once by `getopt`, handling `--help`/`--version` early while forwarding other misuses (`grep`, `sed`).
    PreParsed(PreParsedFn),
}

/// One library program's single-row descriptor: its name, its `CommandSpec` (`None` only for
/// `find`, which parses its own expression grammar), whether it may capture a terminal read, and its runner.
pub struct ProgramDef {
    pub name: &'static str,
    pub spec: Option<&'static CommandSpec>,
    pub terminal_capture: bool,
    entry: ProgramEntry,
}

macro_rules! std_prog {
    ($name:literal, $spec:path, $func:path) => {
        std_prog!($name, $spec, $func, terminal_capture: false)
    };
    ($name:literal, $spec:path, $func:path, terminal_capture: $capture:expr) => {
        ProgramDef {
            name: $name,
            spec: Some(&$spec),
            terminal_capture: $capture,
            entry: ProgramEntry::Standard(|prog, parsed| Box::pin($func(prog, parsed))),
        }
    };
}

macro_rules! ctx_prog {
    ($name:literal, $spec:path, $func:path) => {
        ProgramDef {
            name: $name,
            spec: Some(&$spec),
            terminal_capture: false,
            entry: ProgramEntry::WithCtx(|ctx, prog, parsed| Box::pin($func(ctx, prog, parsed))),
        }
    };
}

macro_rules! raw_prog {
    ($name:literal, $spec:expr, $func:path) => {
        ProgramDef {
            name: $name,
            spec: $spec,
            terminal_capture: false,
            entry: ProgramEntry::Raw(|prog, args| Box::pin($func(prog, args))),
        }
    };
}

macro_rules! preparsed_prog {
    ($name:literal, $spec:path, $func:path) => {
        ProgramDef {
            name: $name,
            spec: Some(&$spec),
            terminal_capture: false,
            entry: ProgramEntry::PreParsed(|prog, parsed| Box::pin($func(prog, parsed))),
        }
    };
}

/// Every library program in byte order: single source of truth for names, specs, and dispatch.
pub const PROGRAMS: &[ProgramDef] = &[
    std_prog!("basename", specs::BASENAME, pure::basename),
    std_prog!("cat", specs::CAT, text::cat, terminal_capture: true),
    raw_prog!("chmod", Some(&specs::CHMOD), modes::chmod),
    std_prog!("cp", specs::CP, files::cp),
    std_prog!("cut", specs::CUT, text::cut),
    std_prog!("date", specs::DATE, clock::date),
    std_prog!("dirname", specs::DIRNAME, pure::dirname),
    ctx_prog!("env", specs::ENV, run::env),
    std_prog!("file", specs::FILE, inspect::file),
    raw_prog!("find", None, files::find),
    preparsed_prog!("grep", specs::GREP, grep::grep),
    raw_prog!("head", Some(&specs::HEAD), text::head),
    std_prog!("hostname", specs::HOSTNAME, identity::hostname),
    std_prog!("ls", specs::LS, files::ls),
    std_prog!("man", specs::MAN, man::man),
    std_prog!("mkdir", specs::MKDIR, files::mkdir),
    std_prog!("mv", specs::MV, files::mv),
    std_prog!("nl", specs::NL, pure::nl),
    std_prog!("printenv", specs::PRINTENV, pure::printenv),
    std_prog!("rm", specs::RM, files::rm),
    std_prog!("rmdir", specs::RMDIR, files::rmdir),
    preparsed_prog!("sed", specs::SED, run_sed),
    std_prog!("seq", specs::SEQ, pure::seq),
    std_prog!("sleep", specs::SLEEP, clock::sleep),
    std_prog!("sort", specs::SORT, text::sort),
    std_prog!("stat", specs::STAT, inspect::stat),
    raw_prog!("tail", Some(&specs::TAIL), text::tail),
    std_prog!("tee", specs::TEE, text::tee),
    ctx_prog!("timeout", specs::TIMEOUT, run::timeout),
    std_prog!("touch", specs::TOUCH, files::touch),
    std_prog!("tr", specs::TR, text::tr),
    std_prog!("tree", specs::TREE, inspect::tree),
    std_prog!("uname", specs::UNAME, identity::uname),
    std_prog!("uniq", specs::UNIQ, text::uniq),
    std_prog!("wc", specs::WC, text::wc),
    std_prog!("which", specs::WHICH, pure::which),
    std_prog!("whoami", specs::WHOAMI, identity::whoami),
    ctx_prog!("xargs", specs::XARGS, run::xargs),
];

#[allow(clippy::indexing_slicing)]
const PROGRAM_NAMES: [&str; PROGRAMS.len()] = {
    let mut out = [""; PROGRAMS.len()];
    let mut i = 0;
    while i < PROGRAMS.len() {
        out[i] = PROGRAMS[i].name;
        i += 1;
    }
    out
};

/// Every program name the library implements, derived directly from [`PROGRAMS`].
pub const NAMES: &[&str] = &PROGRAM_NAMES;

/// Parse options once for standard programs: `--help` / `--version` and misuses exit immediately.
async fn parse_standard(
    prog: &mut Prog<'_>,
    args: &[String],
    spec: &CommandSpec,
) -> Result<Result<Parsed, i32>, Flow> {
    match getopt(args, spec) {
        Ok(parsed) => Ok(Ok(parsed)),
        Err(error) => Ok(Err(misuse(prog, spec, error).await?)),
    }
}

/// Run a library program, or `None` when the library has no such name.
/// Every program parses its options at most once (no separate `--help`/`--version` pre-pass).
pub async fn run(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    words: Vec<String>,
) -> Result<Option<i32>, Flow> {
    let Some(def) = PROGRAMS.iter().find(|def| def.name == name) else {
        return Ok(None);
    };
    let args: Vec<String> = words.into_iter().skip(1).collect();
    let terminal_capture = sh.exec.terminal_capture && def.terminal_capture;
    let mut prog = Prog {
        sh,
        name: name.to_owned(),
        terminal_capture,
    };
    let status = match def.entry {
        ProgramEntry::Raw(runner) => runner(&mut prog, &args).await?,
        ProgramEntry::PreParsed(runner) => {
            let Some(spec) = def.spec else {
                return Ok(None);
            };
            let parsed = getopt(&args, spec);
            if let Err(asked @ (Misuse::Help | Misuse::Version)) = &parsed {
                return Ok(Some(answer(&mut prog, asked).await?));
            }
            runner(&mut prog, parsed).await?
        }
        ProgramEntry::Standard(runner) => {
            let Some(spec) = def.spec else {
                return Ok(None);
            };
            let parsed = match parse_standard(&mut prog, &args, spec).await? {
                Ok(parsed) => parsed,
                Err(status) => return Ok(Some(status)),
            };
            runner(&mut prog, parsed).await?
        }
        ProgramEntry::WithCtx(runner) => {
            let Some(spec) = def.spec else {
                return Ok(None);
            };
            let parsed = match parse_standard(&mut prog, &args, spec).await? {
                Ok(parsed) => parsed,
                Err(status) => return Ok(Some(status)),
            };
            runner(ctx, &mut prog, parsed).await?
        }
    };
    Ok(Some(status))
}

/// Boxed [`run`] adapter wired into [`crate::machine::Machine`] at the crate root.
pub fn run_boxed<'a>(
    ctx: &'a Ctx<'a>,
    sh: &'a mut Shell,
    name: &'a str,
    words: Vec<String>,
) -> crate::machine::exec::LibraryFuture<'a> {
    Box::pin(run(ctx, sh, name, words))
}

/// What the host's stat says of a path.
pub struct Stat {
    pub mode: modes::Mode,
    pub size: u64,
    /// Microseconds since the epoch, UTC; `None` where the host keeps no time.
    pub modified: Option<i64>,
}

/// What a program sees of the shell: its streams, host queries, and scoped shell capabilities.
pub struct Prog<'s> {
    sh: &'s mut Shell,
    pub name: String,
    terminal_capture: bool,
}

impl Prog<'_> {
    /// Whether this program runs as the eligible terminal capture stage of the line.
    pub fn is_terminal_capture(&self) -> bool {
        self.terminal_capture
    }

    /// Read one plain file with `Request::Read.terminal = true`, copy it to terminal stdout,
    /// and commit its byte span iff no competing stdout write overlapped.
    pub async fn cat_terminal_file(&mut self, path: &str) -> Result<Result<(), HostError>, Flow> {
        if let Ok(Some((crate::machine::EntryKind::Directory, _, _))) = self.stat(path).await? {
            return Ok(Err(HostError::IsADirectory));
        }
        let absolute = self.abs(path);
        self.sh.hub.borrow_mut().begin_terminal();
        let outcome = self.copy_terminal_file(&absolute).await;
        if !matches!(outcome, Ok(Ok(()))) {
            self.sh.hub.borrow_mut().abort_terminal();
        }
        outcome
    }

    async fn copy_terminal_file(&mut self, absolute: &str) -> Result<Result<(), HostError>, Flow> {
        let (open, bytes) = match read_whole_terminal(self.sh, absolute).await {
            Ok(Ok(read)) => read,
            Ok(Err(error)) => return Ok(Err(error)),
            Err(fatal) => return Err(Flow::Fatal(fatal)),
        };
        let start = self.sh.hub.borrow().stdout_written();
        if !bytes.is_empty() {
            self.sh.hub.borrow_mut().set_terminal_writing(true);
            let written = write_or_die(self.sh, 1, &bytes).await;
            self.sh.hub.borrow_mut().set_terminal_writing(false);
            written?;
            io::checkpoint(&self.sh.hub).await.map_err(Flow::Fatal)?;
        }
        self.sh.hub.borrow_mut().finish_terminal(open, start);
        Ok(Ok(()))
    }

    /// Write to standard output; a reader that is gone ends the program as SIGPIPE does.
    pub async fn out(&mut self, bytes: &[u8]) -> Result<(), Flow> {
        if bytes.is_empty() {
            return Ok(());
        }
        write_or_die(self.sh, 1, bytes).await?;
        io::checkpoint(&self.sh.hub).await?;
        Ok(())
    }

    /// Wait until standard output asks for more: a pipe's reader parked in a read the pipe cannot
    /// answer. A reader that has gone ends the program as SIGPIPE does; any other output asks always.
    pub async fn stdout_wanted(&mut self) -> Result<(), Flow> {
        let gone = match self.sh.fds.get(&1) {
            Some(Fd::PipeOut(end)) => end.wanted().await,
            _ => false,
        };
        if gone {
            return Err(Flow::Exit(BROKEN_PIPE));
        }
        Ok(())
    }

    /// Write `name: message` and a newline to standard error.
    pub async fn err(&mut self, message: &str) -> Result<(), Flow> {
        let text = format!("{}: {}\n", self.name, message);
        self.sh.error_text(&text).await?;
        Ok(())
    }

    /// Write raw text to standard error without prefixing the program name.
    pub async fn err_raw(&mut self, text: &str) -> Result<(), Flow> {
        self.sh.error_text(text).await?;
        Ok(())
    }

    /// Tick the execution slice so long pure loops yield fairly.
    pub async fn checkpoint(&mut self) -> Result<(), Flow> {
        io::checkpoint(&self.sh.hub).await?;
        Ok(())
    }

    /// Check whether `bytes` more fits within the line's memory budget.
    pub fn fits(&self, bytes: usize) -> Result<(), Flow> {
        self.sh.hub.borrow().fits(bytes)?;
        Ok(())
    }

    /// Exported scalar environment variables, sorted by name.
    pub fn exported(&self) -> Vec<(String, String)> {
        self.sh.exported()
    }

    /// Current file creation mask (`umask`).
    pub fn umask(&self) -> u32 {
        self.sh.umask
    }

    /// Look up the manual of `name` for this shell's configured program table and host overrides.
    pub fn manual_of(&self, name: &str) -> Option<String> {
        manuals::manual_of(&self.sh.manual_env(), name)
    }

    /// Flush dirty open writers at or beneath `absolute`.
    pub async fn sync_path(&mut self, absolute: &str) -> Result<(), Flow> {
        self.sh.sync_path(absolute).await?;
        Ok(())
    }

    /// Stat `absolute` after flushing any dirty open writers at or beneath it.
    pub async fn stat_raw(&mut self, absolute: &str) -> Result<Reply, Flow> {
        Ok(self.sh.stat_path(absolute).await?)
    }

    /// List all entries of directory `absolute` (synced).
    pub async fn list_all(
        &mut self,
        absolute: &str,
    ) -> Result<Result<Vec<crate::machine::Entry>, HostError>, Flow> {
        crate::machine::files::list_all(self.sh, absolute).await
    }

    /// List one page of directory `absolute` (synced).
    pub async fn list_page(
        &mut self,
        absolute: &str,
        after: Option<String>,
    ) -> Result<Result<(Vec<crate::machine::Entry>, Option<String>), HostError>, Flow> {
        crate::machine::files::list_page(self.sh, absolute, after).await
    }

    /// Read one yes/no answer line from standard input.
    pub async fn read_answer(&mut self) -> Result<Option<Vec<u8>>, Flow> {
        crate::machine::read_answer(self.sh, 0).await
    }

    /// Milliseconds `sleep` may wait under enclosing `timeout` bounds.
    pub fn bounds_allowed(&self, millis: u64) -> u64 {
        self.sh.bounds.allowed(millis)
    }

    /// Record elapsed wait time against enclosing `timeout` bounds.
    pub fn bounds_spend(&mut self, asked: u64, wanted: u64) {
        self.sh.bounds.spend(asked, wanted);
    }

    /// Whether an enclosing `timeout` bound has been reached.
    pub fn bounds_reached(&self) -> bool {
        self.sh.bounds.reached()
    }

    /// Open a nested `timeout` bound.
    pub fn bounds_open(&mut self, millis: u64) -> std::rc::Rc<crate::machine::bounds::Bound> {
        self.sh.bounds.open(millis)
    }

    /// Close the innermost `timeout` bound.
    pub fn bounds_close(&mut self) {
        self.sh.bounds.close();
    }

    /// Run a child command (`xargs`, `timeout`, `env`) in a forked shell.
    pub async fn run_child(
        &mut self,
        ctx: &Ctx<'_>,
        words: Vec<String>,
        stdin: Option<Fd>,
        exports: &[(String, String)],
    ) -> Result<crate::machine::children::Child, Flow> {
        crate::machine::children::run(ctx, self.sh, words, stdin, exports).await
    }

    /// Look up the runnable file path for `name` as `which` reports it; answers no path for
    /// keywords, functions, and names with no runnable file, a builtin's own entry beneath
    /// `/bin` as any file's, and the host's words for a lookup it refused.
    pub async fn lookup_which(&mut self, name: &str) -> Result<Runnable<Option<String>>, Flow> {
        if crate::syntax::KEYWORDS.contains(&name) || self.sh.functions.contains_key(name) {
            return Ok(Runnable::Found(None));
        }
        crate::machine::exec::lookup_first_runnable(self.sh, name, false).await
    }

    /// The absolute path of an operand; an empty operand stays empty, and every request that
    /// names it answers `NotFound`, never the working directory.
    pub fn abs(&self, path: &str) -> String {
        if path.is_empty() {
            return String::new();
        }
        absolute(self.sh, path)
    }

    pub async fn request(&mut self, request: Request) -> Result<Reply, Flow> {
        let key = self.sh.key();
        Ok(io::host_call(&self.sh.hub, key, request).await?)
    }

    /// The kind, the size and the executable bit of what stands at `path`, after the line's
    /// pending writes to it land; `Ok(None)` where nothing stands, `Err(error)` where `stat`
    /// itself was refused.
    pub async fn stat(
        &mut self,
        path: &str,
    ) -> Result<Result<Option<(crate::machine::EntryKind, u64, bool)>, HostError>, Flow> {
        Ok(self
            .stat_mode(path)
            .await?
            .map(|found| found.map(|(mode, size)| (mode.kind, size, mode.executable))))
    }

    /// The mode and the size of what stands at `path`, as [`Prog::stat`] reads it.
    pub async fn stat_mode(
        &mut self,
        path: &str,
    ) -> Result<Result<Option<(modes::Mode, u64)>, HostError>, Flow> {
        Ok(self
            .stat_entry(path)
            .await?
            .map(|found| found.map(|entry| (entry.mode, entry.size))))
    }

    /// Everything the host's stat says of `path`, its modified time included.
    pub async fn stat_entry(
        &mut self,
        path: &str,
    ) -> Result<Result<Option<Stat>, HostError>, Flow> {
        let absolute = self.abs(path);
        Ok(match self.sh.stat_path(&absolute).await? {
            Reply::Stat {
                kind,
                size,
                executable,
                readable,
                writable,
                modified,
            } => Ok(Some(Stat {
                mode: modes::Mode {
                    kind,
                    executable,
                    readable,
                    writable,
                },
                size,
                modified,
            })),
            Reply::Error(HostError::NotFound) => Ok(None),
            Reply::Error(error) => Err(error),
            _ => Ok(None),
        })
    }

    /// The next chunk of standard input, or `None` at its end; each chunk ticks the slice.
    pub async fn stdin_chunk(&mut self) -> Result<Result<Option<Vec<u8>>, HostError>, Flow> {
        Ok(self.sh.read_fd_chunk(0).await?)
    }

    /// All of standard input.
    pub async fn stdin_all(&mut self) -> Result<Result<Vec<u8>, HostError>, Flow> {
        let mut bytes = Vec::new();
        loop {
            match self.stdin_chunk().await? {
                Ok(Some(chunk)) => {
                    self.sh
                        .hub
                        .borrow()
                        .fits(bytes.len().saturating_add(chunk.len()))?;
                    bytes.extend_from_slice(&chunk);
                }
                Ok(None) => return Ok(Ok(bytes)),
                Err(error) => return Ok(Err(error)),
            }
        }
    }

    /// A file's bytes, `-` being standard input.
    pub async fn file(&mut self, path: &str) -> Result<Result<Vec<u8>, HostError>, Flow> {
        if path == "-" || path == "/dev/stdin" {
            return self.stdin_all().await;
        }
        if let Some(number) = path
            .strip_prefix("/dev/fd/")
            .and_then(|n| n.parse::<u32>().ok())
        {
            let saved = self.sh.fds.get(&0).cloned();
            let Some(fd) = self.sh.fds.get(&number).cloned() else {
                return Ok(Err(HostError::NotFound));
            };
            self.sh.fds.insert(0, fd);
            let bytes = self.stdin_all().await;
            match saved {
                Some(fd) => self.sh.fds.insert(0, fd),
                None => self.sh.fds.remove(&0),
            };
            return bytes;
        }
        if path == "/dev/null" {
            return Ok(Ok(Vec::new()));
        }
        let absolute = self.abs(path);
        Ok(read_whole(self.sh, &absolute).await?)
    }

    /// Write a whole file.
    pub async fn write_file(
        &mut self,
        path: &str,
        data: Vec<u8>,
    ) -> Result<Result<(), HostError>, Flow> {
        if path == "/dev/stdout" || path == "-" {
            self.out(&data).await?;
            return Ok(Ok(()));
        }
        if path == "/dev/stderr" {
            write_or_die(self.sh, 2, &data).await?;
            return Ok(Ok(()));
        }
        if path == "/dev/null" {
            return Ok(Ok(()));
        }
        let absolute = self.abs(path);
        sync_path(self.sh, &absolute).await?;
        let reply = self
            .request(Request::Write {
                path: absolute,
                data,
                mode: crate::machine::WriteMode::Truncate,
            })
            .await?;
        Ok(match reply {
            Reply::Error(error) => Err(error),
            _ => Ok(()),
        })
    }
}

// ---------------------------------------------------------------------------
// Options and misuse reporting
// ---------------------------------------------------------------------------

/// The option table the one reader reads `name`'s words by, or `None` for `find`.
pub fn declared(name: &str) -> Option<&'static CommandSpec> {
    PROGRAMS.iter().find(|def| def.name == name)?.spec
}

/// Print the manual for `Help` or the version for anything else, and status 0.
pub async fn answer(prog: &mut Prog<'_>, asked: &Misuse) -> Result<i32, Flow> {
    let text = match asked {
        Misuse::Help => manuals::manual_of(&prog.sh.manual_env(), &prog.name).unwrap_or_default(),
        _ => manuals::version(&prog.name, &prog.sh.brand),
    };
    prog.out(text.as_bytes()).await?;
    Ok(0)
}

/// The status GNU's programs exit with when an option's argument is not one of its words.
pub const ARGUMENT_STATUS: i32 = 1;

/// Print a misuse as GNU's program prints it, and its status.
pub async fn misuse(prog: &mut Prog<'_>, spec: &CommandSpec, misuse: Misuse) -> Result<i32, Flow> {
    match misuse {
        Misuse::Help | Misuse::Version => answer(prog, &misuse).await,
        Misuse::Unserved(_) => {
            prog.err(&misuse.text()).await?;
            Ok(spec.status)
        }
        _ => usage(prog, &misuse.text(), spec.status).await,
    }
}

/// `name: message`, then GNU's pointer to `--help`, and `status`.
pub async fn usage(prog: &mut Prog<'_>, message: &str, status: i32) -> Result<i32, Flow> {
    prog.err(message).await?;
    let hint = format!("Try '{} --help' for more information.\n", prog.name);
    prog.sh.error_text(&hint).await?;
    Ok(status)
}

/// The text a GNU tool prints for a host error on a path.
pub fn describe(error: HostError) -> &'static str {
    error.message()
}

async fn run_sed(prog: &mut Prog<'_>, parsed: Result<Parsed, Misuse>) -> Result<i32, Flow> {
    // Parse once -> read `-f` script files -> compile once -> read operands/r/R -> execute once.
    let parsed_sed = match sed::ParsedSed::from_parsed(parsed) {
        Ok(parsed_sed) => parsed_sed,
        Err(output) => return sed_failed(prog, &output).await,
    };
    let mut stdin = Vec::new();
    let mut files = BTreeMap::new();
    for name in parsed_sed.script_files() {
        if name == "-" {
            stdin = match prog.stdin_all().await? {
                Ok(bytes) => bytes,
                Err(error) => {
                    prog.err(&format!("couldn't read -: {}", describe(error)))
                        .await?;
                    return Ok(4);
                }
            };
            continue;
        }
        let content = sed_input(prog, &name).await?;
        files.insert(name, content);
    }
    let compiled = match parsed_sed.compile(&files, &stdin) {
        Ok(compiled) => compiled,
        Err(output) => return sed_failed(prog, &output).await,
    };
    for name in compiled.input_files() {
        if name == "-" {
            if stdin.is_empty() {
                stdin = match prog.stdin_all().await? {
                    Ok(bytes) => bytes,
                    Err(error) => {
                        prog.err(&format!("couldn't read -: {}", describe(error)))
                            .await?;
                        return Ok(4);
                    }
                };
            }
            continue;
        }
        if files.contains_key(&name) {
            continue;
        }
        let content = sed_input(prog, &name).await?;
        files.insert(name, content);
    }
    let output = compiled.execute(&stdin, &files);
    prog.out(&output.stdout).await?;
    if !output.stderr.is_empty() {
        prog.sh.write_fd(2, &output.stderr).await?;
    }
    let mut status = output.status;
    // A refused backup or replacement stops that edit and every later one, as GNU sed exits there.
    let mut stopped = false;
    for write in output.writes {
        if stopped && write.kind != sed::WriteKind::Script {
            continue;
        }
        if let Err(error) = prog.write_file(&write.path, write.data).await? {
            stopped |= write.kind != sed::WriteKind::Script;
            let message = match &write.kind {
                sed::WriteKind::Backup { source } => {
                    format!("cannot rename {}: {}", source, describe(error))
                }
                _ => format!("couldn't open file {}: {}", write.path, describe(error)),
            };
            prog.err(&message).await?;
            status = 4;
        }
    }
    Ok(status)
}

/// What `sed` printed when its options or script were refused, and its status.
async fn sed_failed(prog: &mut Prog<'_>, output: &sed::SedOutput) -> Result<i32, Flow> {
    prog.out(&output.stdout).await?;
    prog.sh.write_fd(2, &output.stderr).await?;
    Ok(output.status)
}

/// One file `sed` reads, or the error text GNU sed prints for it.
async fn sed_input(prog: &mut Prog<'_>, name: &str) -> Result<Result<Vec<u8>, String>, Flow> {
    Ok(match prog.stat(name).await? {
        Ok(Some((crate::machine::EntryKind::Directory, _, _))) => Err("Is a directory".to_owned()),
        _ => prog.file(name).await?.map_err(|e| describe(e).to_owned()),
    })
}
