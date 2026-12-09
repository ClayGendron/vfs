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

/// Every program name the library implements.
pub const NAMES: &[&str] = &[
    "basename", "cat", "chmod", "cp", "cut", "date", "dirname", "env", "file", "find", "grep",
    "head", "hostname", "ls", "man", "mkdir", "mv", "nl", "printenv", "rm", "rmdir", "sed", "seq",
    "sleep", "sort", "stat", "tail", "tee", "timeout", "touch", "tr", "tree", "uname", "uniq",
    "wc", "which", "whoami", "xargs",
];

/// Run a library program, or `None` when the library has no such name.
pub async fn run(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    words: Vec<String>,
) -> Result<Option<i32>, Flow> {
    let args: Vec<String> = words.into_iter().skip(1).collect();
    let mut prog = Prog {
        sh,
        name: name.to_owned(),
    };
    if let Some(status) = answered(&mut prog, &args).await? {
        return Ok(Some(status));
    }
    let status = match name {
        "cat" => text::cat(&mut prog, &args).await?,
        "head" => text::head(&mut prog, &args).await?,
        "tail" => text::tail(&mut prog, &args).await?,
        "wc" => text::wc(&mut prog, &args).await?,
        "cut" => text::cut(&mut prog, &args).await?,
        "sort" => text::sort(&mut prog, &args).await?,
        "uniq" => text::uniq(&mut prog, &args).await?,
        "tr" => text::tr(&mut prog, &args).await?,
        "tee" => text::tee(&mut prog, &args).await?,
        "sed" => run_sed(&mut prog, &args).await?,
        "grep" => grep::grep(&mut prog, &args).await?,
        "ls" => files::ls(&mut prog, &args).await?,
        "find" => files::find(&mut prog, &args).await?,
        "cp" => files::cp(&mut prog, &args).await?,
        "mv" => files::mv(&mut prog, &args).await?,
        "rm" => files::rm(&mut prog, &args).await?,
        "mkdir" => files::mkdir(&mut prog, &args).await?,
        "rmdir" => files::rmdir(&mut prog, &args).await?,
        "touch" => files::touch(&mut prog, &args).await?,
        "chmod" => modes::chmod(&mut prog, &args).await?,
        "basename" => pure::basename(&mut prog, &args).await?,
        "dirname" => pure::dirname(&mut prog, &args).await?,
        "seq" => pure::seq(&mut prog, &args).await?,
        "nl" => pure::nl(&mut prog, &args).await?,
        "printenv" => pure::printenv(&mut prog, &args).await?,
        "env" => run::env(ctx, &mut prog, &args).await?,
        "which" => pure::which(&mut prog, &args).await?,
        "man" => man::man(&mut prog, &args).await?,
        "date" => clock::date(&mut prog, &args).await?,
        "sleep" => clock::sleep(&mut prog, &args).await?,
        "whoami" => identity::whoami(&mut prog, &args).await?,
        "hostname" => identity::hostname(&mut prog, &args).await?,
        "uname" => identity::uname(&mut prog, &args).await?,
        "xargs" => run::xargs(ctx, &mut prog, &args).await?,
        "timeout" => run::timeout(ctx, &mut prog, &args).await?,
        "stat" => inspect::stat(&mut prog, &args).await?,
        "file" => inspect::file(&mut prog, &args).await?,
        "tree" => inspect::tree(&mut prog, &args).await?,
        _ => return Ok(None),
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

/// What a program sees of the shell: its streams and its host.
pub struct Prog<'s> {
    pub sh: &'s mut Shell,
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
        sync_path(self.sh, &absolute).await?;
        Ok(
            match self.request(Request::Stat { path: absolute }).await? {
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
            },
        )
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
// Options
// ---------------------------------------------------------------------------

/// A long option: its name, the short letter it stands for (none when this library does not
/// serve it), whether it takes a value, and whether that value may only follow an `=`.
/// A served long option with no short form stands for a letter below a space, which no
/// caller types and which `flags` and `valued` never hold.
/// Listed in GNU's order, which its messages follow.
pub struct Long {
    pub name: &'static str,
    pub letter: Option<char>,
    pub takes: bool,
    pub optional: bool,
}

pub const fn long(name: &'static str, letter: char, takes: bool) -> Long {
    Long {
        name,
        letter: Some(letter),
        takes,
        optional: false,
    }
}

/// A long option whose value is optional and given only as `--name=VALUE`.
pub const fn optional(name: &'static str, letter: char) -> Long {
    Long {
        name,
        letter: Some(letter),
        takes: true,
        optional: true,
    }
}

pub const fn unserved(name: &'static str) -> Long {
    Long {
        name,
        letter: None,
        takes: false,
        optional: false,
    }
}

/// What a program takes: short flags, short options with a value, long names, the short forms
/// GNU's program knows that this one does not serve, and the status of a misuse.
pub struct Forms {
    pub flags: &'static str,
    pub valued: &'static str,
    pub long: &'static [Long],
    pub unserved: &'static str,
    /// `seq` reads `-1` as a number, not an option.
    pub numbers: bool,
    /// Options end at the first operand, as GNU's `+` optstring ends them.
    pub stops: bool,
    /// Short options whose value is optional and only ever attached, as `sed -i[SUFFIX]`.
    pub attached: &'static str,
    pub status: i32,
}

pub enum Misuse {
    /// `--help` read as an option: the program prints its manual.
    Help,
    /// `--version` read as an option: the program prints the shell's version.
    Version,
    Invalid(char),
    /// A message GNU follows with its `Try` line.
    Usage(String),
    Unserved(String),
}

impl Misuse {
    /// The line GNU's program prints for this misuse, less its name.
    pub fn text(&self) -> String {
        match self {
            Misuse::Help => "--help".to_owned(),
            Misuse::Version => "--version".to_owned(),
            Misuse::Invalid(letter) => format!("invalid option -- '{letter}'"),
            Misuse::Usage(message) => message.clone(),
            Misuse::Unserved(form) => format!("option '{form}' is not supported"),
        }
    }
}

pub type Parsed = (Vec<(char, String)>, Vec<String>);

/// Read `args` as GNU's getopt_long reads them: clustered flags, a value attached or in the
/// next word, `--` ending options, and a long option by any unique prefix.
pub fn getopt(args: &[String], forms: &Forms) -> Result<Parsed, Misuse> {
    let mut options = Vec::new();
    let mut operands = Vec::new();
    let mut rest = args.iter();
    while let Some(arg) = rest.next() {
        if arg == "--" {
            operands.extend(rest.by_ref().cloned());
            break;
        }
        if let Some(text) = arg.strip_prefix("--") {
            let (name, inline) = match text.split_once('=') {
                Some((name, value)) => (name, Some(value.to_owned())),
                None => (text, None),
            };
            let option = resolve(arg, name, forms.long)?;
            if inline.is_none() && std::ptr::eq(option, &ANSWERED[0]) {
                return Err(Misuse::Help);
            }
            if inline.is_none() && std::ptr::eq(option, &ANSWERED[1]) {
                return Err(Misuse::Version);
            }
            let Some(letter) = option.letter else {
                let given = inline.map(|value| format!("={value}")).unwrap_or_default();
                return Err(Misuse::Unserved(format!("--{}{given}", option.name)));
            };
            let value = match (option.takes, inline) {
                (false, None) => String::new(),
                (false, Some(_)) => {
                    return Err(Misuse::Usage(format!(
                        "option '--{}' doesn't allow an argument",
                        option.name
                    )));
                }
                (true, Some(value)) => value,
                (true, None) if option.optional => String::new(),
                (true, None) => rest.next().cloned().ok_or_else(|| {
                    Misuse::Usage(format!("option '--{}' requires an argument", option.name))
                })?,
            };
            options.push((letter, value));
            continue;
        }
        let numeric = forms.numbers
            && arg
                .chars()
                .nth(1)
                .is_some_and(|c| c.is_ascii_digit() || c == '.');
        let Some(cluster) = arg.strip_prefix('-').filter(|c| !c.is_empty() && !numeric) else {
            operands.push(arg.clone());
            if forms.stops {
                operands.extend(rest.by_ref().cloned());
                break;
            }
            continue;
        };
        for (at, letter) in cluster.char_indices() {
            if forms.unserved.contains(letter) {
                return Err(Misuse::Unserved(format!("-{letter}")));
            }
            let attached = cluster.get(at.saturating_add(letter.len_utf8())..);
            if forms.attached.contains(letter) {
                options.push((letter, attached.unwrap_or_default().to_owned()));
                break;
            }
            if forms.valued.contains(letter) {
                let value = match attached.filter(|text| !text.is_empty()) {
                    Some(text) => text.to_owned(),
                    None => rest.next().cloned().ok_or_else(|| {
                        Misuse::Usage(format!("option requires an argument -- '{letter}'"))
                    })?,
                };
                options.push((letter, value));
                break;
            }
            if !forms.flags.contains(letter) {
                return Err(Misuse::Invalid(letter));
            }
            options.push((letter, String::new()));
        }
    }
    Ok((options, operands))
}

/// The long option `name` names exactly or by a unique prefix, as getopt_long resolves it: a
/// prefix of names that stand for one served option is no ambiguity, and GNU's list of
/// possibilities leaves out a name that stands for the same option as the first.
pub fn resolve<'f>(arg: &str, name: &str, table: &'f [Long]) -> Result<&'f Long, Misuse> {
    let every = || table.iter().chain(ANSWERED.iter());
    if let Some(exact) = every().find(|option| option.name == name) {
        return Ok(exact);
    }
    let candidates: Vec<&Long> = every()
        .filter(|option| option.name.starts_with(name))
        .collect();
    let Some((first, others)) = candidates.split_first() else {
        return Err(Misuse::Usage(format!("unrecognized option '{arg}'")));
    };
    let differing: Vec<&&Long> = others.iter().filter(|o| !same(first, o)).collect();
    if differing.is_empty() {
        return Ok(first);
    }
    let names: Vec<String> = std::iter::once(first)
        .chain(differing)
        .map(|o| format!("'--{}'", o.name))
        .collect();
    Err(Misuse::Usage(format!(
        "option '{arg}' is ambiguous; possibilities: {}",
        names.join(" ")
    )))
}

/// The two long forms every program reads: `--help` and `--version`, each taking no value.
/// A `--help=x` is refused as an option that takes no argument.
pub static ANSWERED: [Long; 2] = [
    Long {
        name: "help",
        letter: Some('\u{f8fe}'),
        takes: false,
        optional: false,
    },
    Long {
        name: "version",
        letter: Some('\u{f8ff}'),
        takes: false,
        optional: false,
    },
];

/// The option table the one reader reads `name`'s words by, or `None` for a name it does not
/// read: `find` and `man` parse their own words.
pub fn declared(name: &str) -> Option<&'static Forms> {
    Some(match name {
        "basename" => &pure::BASENAME,
        "cat" => &text::CAT,
        "chmod" => &modes::CHMOD,
        "cp" => &files::CP,
        "cut" => &text::CUT,
        "date" => &clock::DATE,
        "dirname" => &pure::DIRNAME,
        "env" => &pure::ENV,
        "file" => &inspect::FILE,
        "grep" => &grep::GREP,
        "head" => &text::HEAD,
        "hostname" => &identity::HOSTNAME,
        "ls" => &files::LS,
        "mkdir" => &files::MKDIR,
        "mv" => &files::MV,
        "nl" => &pure::NL,
        "printenv" => &pure::PRINTENV,
        "rm" => &files::RM,
        "rmdir" => &files::RMDIR,
        "sed" => &sed::SED,
        "seq" => &pure::SEQ,
        "sort" => &text::SORT,
        "sleep" => &clock::SLEEP,
        "stat" => &inspect::STAT,
        "tail" => &text::TAIL,
        "tee" => &text::TEE,
        "touch" => &files::TOUCH,
        "tr" => &text::TR,
        "tree" => &inspect::TREE,
        "uname" => &identity::UNAME,
        "uniq" => &text::UNIQ,
        "wc" => &text::WC,
        "which" => &pure::WHICH,
        "whoami" => &identity::WHOAMI,
        _ => return None,
    })
}

/// The programs that read their own words, not through a table: each answers `--help` and
/// `--version` given whole as its first word, as GNU's do.
const READS_OWN: &[&str] = &["timeout", "xargs"];

/// Answer `--help` or `--version` where the program's reader meets it, before the program
/// reads an operand: its manual or the shell's version on standard output, and status 0.
async fn answered(prog: &mut Prog<'_>, args: &[String]) -> Result<Option<i32>, Flow> {
    let Some(forms) = declared(&prog.name) else {
        let asked = match args.first().map(String::as_str) {
            Some("--help") if READS_OWN.contains(&prog.name.as_str()) => Misuse::Help,
            Some("--version") if READS_OWN.contains(&prog.name.as_str()) => Misuse::Version,
            _ => return Ok(None),
        };
        return Ok(Some(answer(prog, &asked).await?));
    };
    match getopt(args, forms) {
        Err(asked @ (Misuse::Help | Misuse::Version)) => Ok(Some(answer(prog, &asked).await?)),
        _ => Ok(None),
    }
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

/// The word `value` names among `groups`, as GNU's argmatch reads an option's argument:
/// exactly, or by a prefix whose words all stand in one group, named by its first word.
pub fn argument(
    option: &str,
    value: &str,
    groups: &[&[&'static str]],
) -> Result<&'static str, Misuse> {
    let named = |test: &dyn Fn(&str) -> bool| -> Vec<&'static str> {
        groups
            .iter()
            .filter(|words| words.iter().any(|word| test(word)))
            .filter_map(|words| words.first().copied())
            .collect()
    };
    let exact = named(&|word| word == value);
    let found = if exact.is_empty() {
        named(&|word| !value.is_empty() && word.starts_with(value))
    } else {
        exact
    };
    let problem = match found.as_slice() {
        [one] => return Ok(one),
        [] => "invalid",
        _ => "ambiguous",
    };
    let mut text = format!(
        "{problem} argument \u{2018}{value}\u{2019} for \u{2018}--{option}\u{2019}\nValid arguments are:"
    );
    for words in groups {
        let quoted: Vec<String> = words
            .iter()
            .map(|w| format!("\u{2018}{w}\u{2019}"))
            .collect();
        text.push_str(&format!("\n  - {}", quoted.join(", ")));
    }
    Err(Misuse::Usage(text))
}

/// Print a misuse as GNU's program prints it, and its status.
pub async fn misuse(prog: &mut Prog<'_>, forms: &Forms, misuse: Misuse) -> Result<i32, Flow> {
    match misuse {
        Misuse::Help | Misuse::Version => answer(prog, &misuse).await,
        Misuse::Unserved(_) => {
            prog.err(&misuse.text()).await?;
            Ok(forms.status)
        }
        _ => usage(prog, &misuse.text(), forms.status).await,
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

async fn run_sed(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    // The script is read and compiled first, so a script that is refused reads no operand.
    let scripts = match sed::scripts(args) {
        Ok(scripts) => scripts,
        Err(output) => return sed_failed(prog, &output).await,
    };
    let mut stdin = Vec::new();
    let mut files = BTreeMap::new();
    for name in scripts {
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
    let needed = match sed::inputs(args, &files, &stdin) {
        Ok(needed) => needed,
        Err(output) => return sed_failed(prog, &output).await,
    };
    for name in needed {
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
    let output = sed::run(args, &stdin, &files);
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

/// Two long options getopt_long takes for one: the same served letter and the same value rule.
fn same(one: &Long, other: &Long) -> bool {
    one.letter.is_some()
        && one.letter == other.letter
        && one.takes == other.takes
        && one.optional == other.optional
}

/// Result of parsing a caller-declared GNU `getopt_long` table for a host program.
#[derive(Debug, PartialEq, Eq)]
pub enum ParsedOptions {
    /// Options in order typed as `(key, value)` pairs, plus permuted positional operands.
    Ok {
        options: Vec<(String, String)>,
        operands: Vec<String>,
    },
    /// `--help` (or a unique prefix of it).
    Help,
    /// `--version` (or a unique prefix of it).
    Version,
    /// A GNU getopt error message (without the program prefix or usage line).
    Misuse(String),
}

enum ResolvedDyn<'a> {
    Help,
    Version,
    Option {
        name: &'a str,
        key: &'a str,
        takes: bool,
    },
}

fn resolve_dyn<'a>(
    arg: &str,
    name: &str,
    longs: &'a [(&'a str, &'a str, bool)],
) -> Result<ResolvedDyn<'a>, String> {
    let entry_of = |idx: usize| -> Option<(&'a str, &'a str, bool, bool)> {
        if let Some((n, k, t)) = longs.get(idx) {
            Some((n, k, *t, false))
        } else if idx == longs.len() {
            Some(("help", "help", false, true))
        } else if idx == longs.len().saturating_add(1) {
            Some(("version", "version", false, true))
        } else {
            None
        }
    };
    let total = longs.len().saturating_add(2);
    let to_resolved = |(n, k, t, builtin): (&'a str, &'a str, bool, bool)| -> ResolvedDyn<'a> {
        if builtin {
            if n == "help" {
                ResolvedDyn::Help
            } else {
                ResolvedDyn::Version
            }
        } else {
            ResolvedDyn::Option {
                name: n,
                key: k,
                takes: t,
            }
        }
    };
    for idx in 0..total {
        if let Some(entry) = entry_of(idx)
            && entry.0 == name
        {
            return Ok(to_resolved(entry));
        }
    }
    let mut candidates = Vec::new();
    for idx in 0..total {
        if let Some(entry) = entry_of(idx)
            && entry.0.starts_with(name)
        {
            candidates.push(entry);
        }
    }
    let Some((first, others)) = candidates.split_first() else {
        return Err(format!("unrecognized option '{arg}'"));
    };
    let same_entry = |a: &(&str, &str, bool, bool), b: &(&str, &str, bool, bool)| -> bool {
        !a.3 && !b.3 && a.1 == b.1 && a.2 == b.2
    };
    let differing: Vec<_> = others.iter().filter(|o| !same_entry(first, o)).collect();
    if differing.is_empty() {
        return Ok(to_resolved(*first));
    }
    let names: Vec<String> = std::iter::once(first)
        .chain(differing)
        .map(|o| format!("'--{}'", o.0))
        .collect();
    Err(format!(
        "option '{arg}' is ambiguous; possibilities: {}",
        names.join(" ")
    ))
}

/// Parse `args` using GNU `getopt_long` rules against a dynamically supplied option table.
/// Each entry in `longs` is `(long_name, key, takes_value)`. Short options map to their
/// single-character string key; `--help` and `--version` are recognized automatically.
pub fn parse_options(
    args: &[String],
    flags: &str,
    valued: &str,
    longs: &[(&str, &str, bool)],
) -> ParsedOptions {
    let mut options: Vec<(String, String)> = Vec::new();
    let mut operands: Vec<String> = Vec::new();
    let mut rest = args.iter();
    while let Some(arg) = rest.next() {
        if arg == "--" {
            operands.extend(rest.by_ref().cloned());
            break;
        }
        if let Some(text) = arg.strip_prefix("--") {
            let (name, inline) = match text.split_once('=') {
                Some((name, value)) => (name, Some(value.to_owned())),
                None => (text, None),
            };
            let resolved = match resolve_dyn(arg, name, longs) {
                Ok(entry) => entry,
                Err(message) => return ParsedOptions::Misuse(message),
            };
            match resolved {
                ResolvedDyn::Help => {
                    if inline.is_some() {
                        return ParsedOptions::Misuse(
                            "option '--help' doesn't allow an argument".to_owned(),
                        );
                    }
                    return ParsedOptions::Help;
                }
                ResolvedDyn::Version => {
                    if inline.is_some() {
                        return ParsedOptions::Misuse(
                            "option '--version' doesn't allow an argument".to_owned(),
                        );
                    }
                    return ParsedOptions::Version;
                }
                ResolvedDyn::Option { name, key, takes } => {
                    let value = match (takes, inline) {
                        (false, None) => String::new(),
                        (false, Some(_)) => {
                            return ParsedOptions::Misuse(format!(
                                "option '--{name}' doesn't allow an argument"
                            ));
                        }
                        (true, Some(value)) => value,
                        (true, None) => match rest.next() {
                            Some(value) => value.clone(),
                            None => {
                                return ParsedOptions::Misuse(format!(
                                    "option '--{name}' requires an argument"
                                ));
                            }
                        },
                    };
                    options.push((key.to_owned(), value));
                }
            }
            continue;
        }
        let Some(cluster) = arg.strip_prefix('-').filter(|c| !c.is_empty()) else {
            operands.push(arg.clone());
            continue;
        };
        for (at, letter) in cluster.char_indices() {
            let attached = cluster.get(at.saturating_add(letter.len_utf8())..);
            if valued.contains(letter) {
                let value = match attached.filter(|text| !text.is_empty()) {
                    Some(text) => text.to_owned(),
                    None => match rest.next() {
                        Some(text) => text.clone(),
                        None => {
                            return ParsedOptions::Misuse(format!(
                                "option requires an argument -- '{letter}'"
                            ));
                        }
                    },
                };
                options.push((letter.to_string(), value));
                break;
            }
            if !flags.contains(letter) {
                return ParsedOptions::Misuse(format!("invalid option -- '{letter}'"));
            }
            options.push((letter.to_string(), String::new()));
        }
    }
    ParsedOptions::Ok { options, operands }
}
