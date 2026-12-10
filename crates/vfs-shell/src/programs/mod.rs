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

use crate::machine::exec::Status;
use crate::machine::exec::{BROKEN_PIPE, absolute, read_whole, sync_path, write_or_die};
use crate::machine::files::FileReader;
use crate::machine::shell::Fd;
use crate::machine::{Ctx, Flow, HostError, Reply, Request, RequestKey, Shell, io};
use crate::manuals;

pub use self::files::{FindHostParse, FindHostTest, parse_find_host};
pub use self::grep::{GrepHostParse, grep_long_names, parse_grep_host};
pub use crate::specs::{
    self, ArgKind, CommandSpec, LongAction, LongSpec, Misuse, OptDoc, OptForm, OptKey, Parsed,
    ParsedOptions, ResolvedLong, argument, getopt, parse_options, resolve,
};

/// One library program's descriptor: its name and its `CommandSpec` (`None` only for `find`,
/// which parses its own expression grammar).
pub struct ProgramDef {
    pub name: &'static str,
    pub spec: Option<&'static CommandSpec>,
}

/// Every library program in byte order: single source of truth for names, specs, and dispatch.
pub const PROGRAMS: &[ProgramDef] = &[
    ProgramDef {
        name: "basename",
        spec: Some(&specs::BASENAME),
    },
    ProgramDef {
        name: "cat",
        spec: Some(&specs::CAT),
    },
    ProgramDef {
        name: "chmod",
        spec: Some(&specs::CHMOD),
    },
    ProgramDef {
        name: "cp",
        spec: Some(&specs::CP),
    },
    ProgramDef {
        name: "cut",
        spec: Some(&specs::CUT),
    },
    ProgramDef {
        name: "date",
        spec: Some(&specs::DATE),
    },
    ProgramDef {
        name: "dirname",
        spec: Some(&specs::DIRNAME),
    },
    ProgramDef {
        name: "env",
        spec: Some(&specs::ENV),
    },
    ProgramDef {
        name: "file",
        spec: Some(&specs::FILE),
    },
    ProgramDef {
        name: "find",
        spec: None,
    },
    ProgramDef {
        name: "grep",
        spec: Some(&specs::GREP),
    },
    ProgramDef {
        name: "head",
        spec: Some(&specs::HEAD),
    },
    ProgramDef {
        name: "hostname",
        spec: Some(&specs::HOSTNAME),
    },
    ProgramDef {
        name: "ls",
        spec: Some(&specs::LS),
    },
    ProgramDef {
        name: "man",
        spec: Some(&specs::MAN),
    },
    ProgramDef {
        name: "mkdir",
        spec: Some(&specs::MKDIR),
    },
    ProgramDef {
        name: "mv",
        spec: Some(&specs::MV),
    },
    ProgramDef {
        name: "nl",
        spec: Some(&specs::NL),
    },
    ProgramDef {
        name: "printenv",
        spec: Some(&specs::PRINTENV),
    },
    ProgramDef {
        name: "rm",
        spec: Some(&specs::RM),
    },
    ProgramDef {
        name: "rmdir",
        spec: Some(&specs::RMDIR),
    },
    ProgramDef {
        name: "sed",
        spec: Some(&specs::SED),
    },
    ProgramDef {
        name: "seq",
        spec: Some(&specs::SEQ),
    },
    ProgramDef {
        name: "sleep",
        spec: Some(&specs::SLEEP),
    },
    ProgramDef {
        name: "sort",
        spec: Some(&specs::SORT),
    },
    ProgramDef {
        name: "stat",
        spec: Some(&specs::STAT),
    },
    ProgramDef {
        name: "tail",
        spec: Some(&specs::TAIL),
    },
    ProgramDef {
        name: "tee",
        spec: Some(&specs::TEE),
    },
    ProgramDef {
        name: "timeout",
        spec: Some(&specs::TIMEOUT),
    },
    ProgramDef {
        name: "touch",
        spec: Some(&specs::TOUCH),
    },
    ProgramDef {
        name: "tr",
        spec: Some(&specs::TR),
    },
    ProgramDef {
        name: "tree",
        spec: Some(&specs::TREE),
    },
    ProgramDef {
        name: "uname",
        spec: Some(&specs::UNAME),
    },
    ProgramDef {
        name: "uniq",
        spec: Some(&specs::UNIQ),
    },
    ProgramDef {
        name: "wc",
        spec: Some(&specs::WC),
    },
    ProgramDef {
        name: "which",
        spec: Some(&specs::WHICH),
    },
    ProgramDef {
        name: "whoami",
        spec: Some(&specs::WHOAMI),
    },
    ProgramDef {
        name: "xargs",
        spec: Some(&specs::XARGS),
    },
];

/// Every program name the library implements.
pub const NAMES: &[&str] = &[
    "basename", "cat", "chmod", "cp", "cut", "date", "dirname", "env", "file", "find", "grep",
    "head", "hostname", "ls", "man", "mkdir", "mv", "nl", "printenv", "rm", "rmdir", "sed", "seq",
    "sleep", "sort", "stat", "tail", "tee", "timeout", "touch", "tr", "tree", "uname", "uniq",
    "wc", "which", "whoami", "xargs",
];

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
    let mut prog = Prog {
        sh,
        name: name.to_owned(),
    };
    // Programs with pre-getopt word normalization (`chmod`, `head`, `tail`) or their own
    // expression grammar (`find`) handle their own single parse.
    let status = match name {
        "find" => files::find(&mut prog, &args).await?,
        "chmod" => modes::chmod(&mut prog, &args).await?,
        "head" => text::head(&mut prog, &args).await?,
        "tail" => text::tail(&mut prog, &args).await?,
        "grep" => {
            let parsed = getopt(&args, &specs::GREP);
            if let Err(asked @ (Misuse::Help | Misuse::Version)) = &parsed {
                return Ok(Some(answer(&mut prog, asked).await?));
            }
            grep::grep(&mut prog, parsed).await?
        }
        "sed" => {
            let parsed = getopt(&args, &specs::SED);
            if let Err(asked @ (Misuse::Help | Misuse::Version)) = &parsed {
                return Ok(Some(answer(&mut prog, asked).await?));
            }
            run_sed(&mut prog, parsed).await?
        }
        _ => {
            let Some(spec) = def.spec else {
                return Ok(None);
            };
            let parsed = match parse_standard(&mut prog, &args, spec).await? {
                Ok(parsed) => parsed,
                Err(status) => return Ok(Some(status)),
            };
            match name {
                "cat" => text::cat(&mut prog, parsed).await?,
                "wc" => text::wc(&mut prog, parsed).await?,
                "cut" => text::cut(&mut prog, parsed).await?,
                "sort" => text::sort(&mut prog, parsed).await?,
                "uniq" => text::uniq(&mut prog, parsed).await?,
                "tr" => text::tr(&mut prog, parsed).await?,
                "tee" => text::tee(&mut prog, parsed).await?,
                "ls" => files::ls(&mut prog, parsed).await?,
                "cp" => files::cp(&mut prog, parsed).await?,
                "mv" => files::mv(&mut prog, parsed).await?,
                "rm" => files::rm(&mut prog, parsed).await?,
                "mkdir" => files::mkdir(&mut prog, parsed).await?,
                "rmdir" => files::rmdir(&mut prog, parsed).await?,
                "touch" => files::touch(&mut prog, parsed).await?,
                "basename" => pure::basename(&mut prog, parsed).await?,
                "dirname" => pure::dirname(&mut prog, parsed).await?,
                "seq" => pure::seq(&mut prog, parsed).await?,
                "nl" => pure::nl(&mut prog, parsed).await?,
                "printenv" => pure::printenv(&mut prog, parsed).await?,
                "env" => run::env(ctx, &mut prog, parsed).await?,
                "which" => pure::which(&mut prog, parsed).await?,
                "man" => man::man(&mut prog, parsed).await?,
                "date" => clock::date(&mut prog, parsed).await?,
                "sleep" => clock::sleep(&mut prog, parsed).await?,
                "whoami" => identity::whoami(&mut prog, parsed).await?,
                "hostname" => identity::hostname(&mut prog, parsed).await?,
                "uname" => identity::uname(&mut prog, parsed).await?,
                "xargs" => run::xargs(ctx, &mut prog, parsed).await?,
                "timeout" => run::timeout(ctx, &mut prog, parsed).await?,
                "stat" => inspect::stat(&mut prog, parsed).await?,
                "file" => inspect::file(&mut prog, parsed).await?,
                "tree" => inspect::tree(&mut prog, parsed).await?,
                _ => return Ok(None),
            }
        }
    };
    Ok(Some(status))
}

/// Run a program the host runs: feed it standard input a chunk at a time, and write what it
/// writes, until it exits. A host that answers a feed with anything else ends the program.
/// A program whose host says it reads no `input` is fed none: its input stays for the next reader.
pub async fn run_host(sh: &mut Shell, name: &str, program: RequestKey, input: bool) -> Status {
    let mut prog = Prog {
        sh,
        name: name.to_owned(),
    };
    let mut eof = !input;
    loop {
        let data = if eof {
            Vec::new()
        } else {
            match prog.stdin_chunk().await? {
                Ok(Some(chunk)) => chunk,
                Ok(None) => {
                    eof = true;
                    Vec::new()
                }
                Err(error) => {
                    prog.err(&format!("-: {}", describe(error))).await?;
                    return Ok(1);
                }
            }
        };
        let feed = Request::Feed {
            program: program.clone(),
            data,
            eof,
        };
        match prog.request(feed).await? {
            Reply::Output {
                stdout,
                stderr,
                status,
            } => {
                prog.out(&stdout).await?;
                if !stderr.is_empty() {
                    write_or_die(prog.sh, 2, &stderr).await?;
                }
                if let Some(status) = status {
                    return Ok(status);
                }
            }
            _ => {
                prog.err("the host ended the program").await?;
                return Ok(1);
            }
        }
    }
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
}

impl Prog<'_> {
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
        manuals::manual_of(self.sh, name)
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
    /// pending writes to it land; `None` where nothing stands.
    pub async fn stat(
        &mut self,
        path: &str,
    ) -> Result<Option<(crate::machine::EntryKind, u64, bool)>, Flow> {
        Ok(self
            .stat_mode(path)
            .await?
            .map(|(mode, size)| (mode.kind, size, mode.executable)))
    }

    /// The mode and the size of what stands at `path`, as [`Prog::stat`] reads it.
    pub async fn stat_mode(&mut self, path: &str) -> Result<Option<(modes::Mode, u64)>, Flow> {
        Ok(self
            .stat_entry(path)
            .await?
            .map(|entry| (entry.mode, entry.size)))
    }

    /// Everything the host's stat says of `path`, its modified time included.
    pub async fn stat_entry(&mut self, path: &str) -> Result<Option<Stat>, Flow> {
        let absolute = self.abs(path);
        Ok(match self.sh.stat_path(&absolute).await? {
            Reply::Stat {
                kind,
                size,
                executable,
                readable,
                writable,
                modified,
            } => Some(Stat {
                mode: modes::Mode {
                    kind,
                    executable,
                    readable,
                    writable,
                },
                size,
                modified,
            }),
            _ => None,
        })
    }

    /// The next chunk of standard input, or `None` at its end; each chunk ticks the slice.
    pub async fn stdin_chunk(&mut self) -> Result<Result<Option<Vec<u8>>, HostError>, Flow> {
        let chunk = self.next_stdin_chunk().await?;
        if matches!(chunk, Ok(Some(_))) {
            io::checkpoint(&self.sh.hub).await?;
        }
        Ok(chunk)
    }

    async fn next_stdin_chunk(&mut self) -> Result<Result<Option<Vec<u8>>, HostError>, Flow> {
        let Some(source) = self.sh.fds.get(&0).cloned() else {
            return Ok(Ok(None));
        };
        match source {
            Fd::Buffer(buffer) => {
                // Handed out a pipe's worth at a time, so a long here-string ticks per chunk.
                let mut buffer = buffer.borrow_mut();
                let rest = buffer.rest();
                if rest.is_empty() {
                    return Ok(Ok(None));
                }
                let chunk = rest
                    .get(..rest.len().min(io::PIPE_CAPACITY))
                    .unwrap_or(rest)
                    .to_vec();
                buffer.advance(chunk.len());
                Ok(Ok(Some(chunk)))
            }
            Fd::FileIn(reader) => {
                let rest = reader.borrow().rest().to_vec();
                if !rest.is_empty() {
                    let count = rest.len();
                    reader.borrow_mut().advance(count);
                    return Ok(Ok(Some(rest)));
                }
                let key = self.sh.key();
                match FileReader::refill(&reader, &self.sh.hub, key).await? {
                    Ok(true) => {}
                    Ok(false) => return Ok(Ok(None)),
                    Err(error) => return Ok(Err(error)),
                }
                let rest = reader.borrow().rest().to_vec();
                let count = rest.len();
                reader.borrow_mut().advance(count);
                Ok(Ok(Some(rest)))
            }
            Fd::PipeIn(end) => {
                let chunk = end.read(crate::machine::io::PIPE_CAPACITY).await;
                if chunk.is_empty() {
                    Ok(Ok(None))
                } else {
                    Ok(Ok(Some(chunk)))
                }
            }
            _ => Ok(Ok(None)),
        }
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
        Misuse::Help => manuals::manual_of(prog.sh, &prog.name).unwrap_or_default(),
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
        Some((crate::machine::EntryKind::Directory, _, _)) => Err("Is a directory".to_owned()),
        _ => prog.file(name).await?.map_err(|e| describe(e).to_owned()),
    })
}
