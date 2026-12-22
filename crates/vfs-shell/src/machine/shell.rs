//! The state of one shell: its variables, functions, options, descriptors
//! and its place in the walk. A subshell is a fork of it: a copy that
//! shares nothing it can change, with a new place in the walk.

use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};
use std::rc::Rc;

use super::bounds::Bounds;
use super::files::{FileReader, FileWriter, ReadBuffer};
use super::io::{HubRef, ReadEnd, Stream, WriteEnd, Written};
use super::vars::{Value, Var, Vars};
use super::{Fatal, ProgramKind, RequestKey};
use crate::syntax::ast::FunctionDef;

/// A descriptor of the shell: where reads come from or writes go.
#[derive(Clone)]
pub enum Fd {
    /// The line's own output streams.
    Terminal(Stream),
    Null,
    PipeIn(ReadEnd),
    PipeOut(WriteEnd),
    /// Bytes held whole: a here-document, a here-string, the line's input.
    Buffer(Rc<RefCell<ReadBuffer>>),
    FileIn(Rc<RefCell<FileReader>>),
    FileOut(Rc<RefCell<FileWriter>>),
}

#[derive(Clone, Debug, Default)]
pub struct Options {
    pub errexit: bool,
    pub nounset: bool,
    pub xtrace: bool,
    pub noglob: bool,
    pub noclobber: bool,
    pub pipefail: bool,
    pub allexport: bool,
    pub verbose: bool,
    pub posix: bool,
    pub noexec: bool,
    pub braceexpand: bool,
    pub hashall: bool,
    pub errtrace: bool,
    pub functrace: bool,
    pub physical: bool,
    pub keyword: bool,
    pub monitor: bool,
    pub notify: bool,
    pub onecmd: bool,
    pub privileged: bool,
    pub ignoreeof: bool,
    pub interactive_comments: bool,
    pub history: bool,
    pub emacs: bool,
    pub vi: bool,
    /// `shopt` options by name, holding those that are on.
    pub shopt: BTreeMap<&'static str, bool>,
}

/// Every `shopt` name bash knows, with whether it is on in a `bash -c` line.
pub const SHOPT_DEFAULTS: &[(&str, bool)] = &[
    ("array_expand_once", false),
    ("assoc_expand_once", false),
    ("autocd", false),
    ("bash_source_fullpath", false),
    ("cdable_vars", false),
    ("cdspell", false),
    ("checkhash", false),
    ("checkjobs", false),
    ("checkwinsize", false),
    ("cmdhist", true),
    ("compat31", false),
    ("compat32", false),
    ("compat40", false),
    ("compat41", false),
    ("compat42", false),
    ("compat43", false),
    ("compat44", false),
    ("complete_fullquote", true),
    ("direxpand", false),
    ("dirspell", false),
    ("dotglob", false),
    ("execfail", false),
    ("expand_aliases", false),
    ("extdebug", false),
    ("extglob", false),
    ("extquote", true),
    ("failglob", false),
    ("force_fignore", true),
    ("globasciiranges", true),
    ("globskipdots", true),
    ("globstar", false),
    ("gnu_errfmt", false),
    ("histappend", false),
    ("histreedit", false),
    ("histverify", false),
    ("hostcomplete", true),
    ("huponexit", false),
    ("inherit_errexit", false),
    ("interactive_comments", true),
    ("lastpipe", false),
    ("lithist", false),
    ("localvar_inherit", false),
    ("localvar_unset", false),
    ("login_shell", false),
    ("mailwarn", false),
    ("no_empty_cmd_completion", false),
    ("nocaseglob", false),
    ("nocasematch", false),
    ("noexpand_translation", false),
    ("nullglob", false),
    ("patsub_replacement", true),
    ("progcomp", true),
    ("progcomp_alias", false),
    ("promptvars", true),
    ("restricted_shell", false),
    ("shift_verbose", false),
    ("sourcepath", true),
    ("varredir_close", false),
    ("xpg_echo", false),
];

impl Options {
    pub fn new() -> Options {
        let mut options = Options {
            braceexpand: true,
            hashall: true,
            interactive_comments: true,
            ..Options::default()
        };
        for (name, on) in SHOPT_DEFAULTS {
            options.shopt.insert(name, *on);
        }
        options
    }

    pub fn shopt(&self, name: &str) -> bool {
        self.shopt.get(name).copied().unwrap_or(false)
    }

    /// The `set -o` names, in bash's order, with a handle on each.
    pub fn set_names() -> &'static [&'static str] {
        &[
            "allexport",
            "braceexpand",
            "emacs",
            "errexit",
            "errtrace",
            "functrace",
            "hashall",
            "histexpand",
            "history",
            "ignoreeof",
            "interactive-comments",
            "keyword",
            "monitor",
            "noclobber",
            "noexec",
            "noglob",
            "nolog",
            "notify",
            "nounset",
            "onecmd",
            "physical",
            "pipefail",
            "posix",
            "privileged",
            "verbose",
            "vi",
            "xtrace",
        ]
    }

    pub fn set_option(&mut self, name: &str) -> Option<&mut bool> {
        Some(match name {
            "allexport" => &mut self.allexport,
            "braceexpand" => &mut self.braceexpand,
            "emacs" => &mut self.emacs,
            "errexit" => &mut self.errexit,
            "errtrace" => &mut self.errtrace,
            "functrace" => &mut self.functrace,
            "hashall" => &mut self.hashall,
            "history" => &mut self.history,
            "ignoreeof" => &mut self.ignoreeof,
            "interactive-comments" => &mut self.interactive_comments,
            "keyword" => &mut self.keyword,
            "monitor" => &mut self.monitor,
            "noclobber" => &mut self.noclobber,
            "noexec" => &mut self.noexec,
            "noglob" => &mut self.noglob,
            "notify" => &mut self.notify,
            "nounset" => &mut self.nounset,
            "onecmd" => &mut self.onecmd,
            "physical" => &mut self.physical,
            "pipefail" => &mut self.pipefail,
            "posix" => &mut self.posix,
            "privileged" => &mut self.privileged,
            "verbose" => &mut self.verbose,
            "vi" => &mut self.vi,
            "xtrace" => &mut self.xtrace,
            _ => return None,
        })
    }

    pub fn get_set_option(&self, name: &str) -> Option<bool> {
        Some(match name {
            "allexport" => self.allexport,
            "braceexpand" => self.braceexpand,
            "emacs" => self.emacs,
            "errexit" => self.errexit,
            "errtrace" => self.errtrace,
            "functrace" => self.functrace,
            "hashall" => self.hashall,
            "history" => self.history,
            "ignoreeof" => self.ignoreeof,
            "interactive-comments" => self.interactive_comments,
            "keyword" => self.keyword,
            "monitor" => self.monitor,
            "noclobber" => self.noclobber,
            "noexec" => self.noexec,
            "noglob" => self.noglob,
            "notify" => self.notify,
            "nounset" => self.nounset,
            "onecmd" => self.onecmd,
            "physical" => self.physical,
            "pipefail" => self.pipefail,
            "posix" => self.posix,
            "privileged" => self.privileged,
            "verbose" => self.verbose,
            "vi" => self.vi,
            "xtrace" => self.xtrace,
            _ => return None,
        })
    }

    /// The short flag letter of a `set -o` name.
    pub fn letter_name(letter: char) -> Option<&'static str> {
        Some(match letter {
            'a' => "allexport",
            'B' => "braceexpand",
            'e' => "errexit",
            'E' => "errtrace",
            'T' => "functrace",
            'h' => "hashall",
            'k' => "keyword",
            'm' => "monitor",
            'C' => "noclobber",
            'n' => "noexec",
            'f' => "noglob",
            'b' => "notify",
            'u' => "nounset",
            't' => "onecmd",
            'P' => "physical",
            'p' => "privileged",
            'v' => "verbose",
            'x' => "xtrace",
            'H' => "histexpand",
            _ => return None,
        })
    }

    /// `$-`: the letters of the flags that are on, in bash's order.
    pub fn flags(&self) -> String {
        let mut out = String::new();
        for (letter, on) in [
            ('a', self.allexport),
            ('e', self.errexit),
            ('f', self.noglob),
            ('h', self.hashall),
            ('k', self.keyword),
            ('m', self.monitor),
            ('n', self.noexec),
            ('p', self.privileged),
            ('t', self.onecmd),
            ('u', self.nounset),
            ('v', self.verbose),
            ('x', self.xtrace),
            ('B', self.braceexpand),
            ('C', self.noclobber),
            ('E', self.errtrace),
            ('P', self.physical),
            ('T', self.functrace),
        ] {
            if on {
                out.push(letter);
            }
        }
        out.push('c');
        out
    }
}

/// A job run with `&`: its number in the line's job table.
#[derive(Clone, Debug)]
pub struct JobRef {
    pub id: usize,
    pub pid: u32,
}

/// Persistent shell state inherited by a subshell on [`Shell::fork`].
#[derive(Clone)]
pub struct ShellState {
    pub vars: Vars,
    pub functions: BTreeMap<String, Rc<FunctionDef>>,
    /// The functions `readonly -f` froze: never redefined or unset.
    pub readonly_functions: BTreeSet<String>,
    /// The here-documents whose missing delimiter has been warned of, by index.
    pub warned_heredocs: BTreeSet<usize>,
    /// `local -`: the set options a function call saved, by its depth, restored when it returns.
    pub local_options: Vec<(u32, Vec<(&'static str, bool)>)>,
    pub positional: Vec<String>,
    pub arg0: String,
    pub options: Options,
    pub fds: BTreeMap<u32, Fd>,
    pub cwd: String,
    pub last_status: i32,
    pub pipestatus: Vec<i32>,
    /// The `PIPESTATUS` the walk last set, and a count of how often it has set one.
    pub published: (u64, Vec<i32>),
    pub lineno: u32,
    pub function_depth: u32,
    /// Compound commands and substitutions open inside one another, counted against `nesting`.
    pub nesting: u32,
    /// A job run with `&`, whose status bash reports without its pipeline's `!`.
    pub in_background: bool,
    pub loop_depth: u32,
    /// Inside an `if` or `while` condition, a `!`, or the left of `&&` and `||`.
    pub in_condition: bool,
    pub subshell: u32,
    /// The function call stack: name, and the line it was called from.
    pub frames: Vec<(String, u32)>,
    pub last_job_pid: Option<u32>,
    pub pid: u32,
    /// The shell's own pid as `$BASHPID`, which a subshell changes.
    pub bash_pid: u32,
    pub getopts_char: usize,
    /// The `OPTIND` that `getopts_char` belongs to.
    pub getopts_optind: usize,
    pub programs: Rc<BTreeMap<String, ProgramKind>>,
    pub brand: Rc<str>,
    pub host_manuals: Rc<BTreeMap<String, String>>,
    pub host_spellings: Rc<BTreeMap<String, String>>,
    /// The host's default `PATH`, read by `command -p`.
    pub default_path: Rc<str>,
    /// Bare command names refused outright before `PATH` lookup.
    pub refused_programs: Rc<BTreeSet<String>>,
    /// Builtins of bash the caller may not run.
    pub refused_builtins: Rc<BTreeSet<String>>,
    pub hub: HubRef,
    pub dir_stack: Vec<String>,
    /// The mask `umask` sets and prints; the file system, not the shell, gives files their modes.
    pub umask: u32,
    /// Descriptors a redirection saved, to restore when its command ends.
    pub next_fd: u32,
    pub source: Rc<str>,
    /// The `timeout`s this shell runs under, which its forks copy and its siblings never see.
    pub bounds: Bounds,
    /// How deep in command substitutions this shell is, for `set -x`.
    pub sub_depth: u32,
}

/// Ephemeral per-execution-frame state that resets on [`Shell::fork`] rather than leaking
/// into subshells or command substitutions.
#[derive(Clone, Default)]
pub struct ExecFrame {
    /// This shell's place in the walk, and its counters there.
    pub task: Vec<u32>,
    pub next_child: u32,
    pub next_request: u32,
    /// Whether the next pipeline is one of the main shell's top level, whose statuses the line reports.
    pub top_level: bool,
    /// While a simple command's redirections open: whether its files may wait for one write each.
    pub defer_writes: bool,
    /// The status a loop takes from the `break` that left it, when it is not 0: `break 0` is 1.
    pub break_status: Option<i32>,
    /// A pipeline gave this shell's next command its input: set for a stage after the first,
    /// and taken by that command as it starts, so nothing the command runs inherits it.
    pub stage_input: bool,
    /// The simple command now dispatching has a directly connected input, for a start to say.
    /// A caller that starts a program for another command, as xargs will, sets this false around the start.
    pub piped: bool,
    pub jobs: Vec<JobRef>,
    /// Expanding the word of an unquoted `${x:-word}`: its literal text splits too.
    pub literal_splits: bool,
    /// Expanding a word that will be one string: unquoted `$*` joins on `IFS` there.
    pub single_word: bool,
    /// Each `>(list)` of the current command: its descriptor, what was written, and the list.
    pub pending_outputs: Vec<(u32, ReadEnd, crate::syntax::ast::List)>,
    /// Whether this command is the last stage of an executed top-level foreground pipeline.
    pub terminal_stage: bool,
    /// Whether the currently dispatched program is eligible to capture its terminal stdout read.
    pub terminal_capture: bool,
    /// The status of the last command substitution, for a command of assignments alone.
    pub last_sub_status: Option<i32>,
}

/// One shell instance: persistent [`ShellState`] paired with its ephemeral [`ExecFrame`].
#[derive(Clone)]
pub struct Shell {
    pub state: ShellState,
    pub exec: ExecFrame,
}

impl std::ops::Deref for Shell {
    type Target = ShellState;

    fn deref(&self) -> &Self::Target {
        &self.state
    }
}

impl std::ops::DerefMut for Shell {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.state
    }
}

impl Shell {
    pub fn key(&mut self) -> RequestKey {
        let key = RequestKey {
            task: self.exec.task.clone(),
            ordinal: self.exec.next_request,
        };
        self.exec.next_request = self.exec.next_request.saturating_add(1);
        key
    }

    /// A copy of this shell for a subshell, at a new place in the walk with a fresh [`ExecFrame`].
    pub fn fork(&mut self) -> Shell {
        let mut state = self.state.clone();
        let mut task = self.exec.task.clone();
        task.push(self.exec.next_child);
        self.exec.next_child = self.exec.next_child.saturating_add(1);
        state.subshell = state.subshell.saturating_add(1);
        state.bash_pid = self
            .state
            .bash_pid
            .wrapping_add(self.exec.next_child)
            .wrapping_add(100);
        let exec = ExecFrame {
            task,
            break_status: self.exec.break_status,
            stage_input: self.exec.stage_input,
            piped: self.exec.piped,
            ..ExecFrame::default()
        };
        Shell { state, exec }
    }

    // -- variables -----------------------------------------------------------

    /// The scalar value of a variable, or element 0 of an array.
    pub fn get_var(&self, name: &str) -> Option<String> {
        let var = self.vars.get(name)?;
        match var.value.as_ref()? {
            Value::Scalar(text) => Some(text.clone()),
            Value::Indexed(map) => map.get(&0).cloned(),
            Value::Assoc(map) => map.get("0").cloned(),
        }
    }

    pub fn ifs(&self) -> Option<String> {
        self.get_var("IFS").or_else(|| {
            if self.vars.get("IFS").is_some() {
                None
            } else {
                Some(" \t\n".to_owned())
            }
        })
    }

    /// Set a plain variable, ignoring its attributes. For the shell's own variables.
    pub fn set_plain(&mut self, name: &str, value: &str) {
        let var = self.vars.entry(name);
        var.value = Some(Value::Scalar(value.to_owned()));
    }

    pub fn has_var(&self, name: &str) -> bool {
        self.vars.get(name).is_some_and(|var| var.value.is_some())
    }

    pub fn new_var(text: String) -> Var {
        Var::scalar(text)
    }

    /// Every exported variable that holds a scalar, as `printenv` prints them: by name.
    pub fn exported(&self) -> Vec<(String, String)> {
        self.vars
            .names()
            .into_iter()
            .filter_map(|name| {
                let var = self.vars.get(&name)?;
                match var.value.as_ref()? {
                    Value::Scalar(text) if var.has(super::vars::EXPORT) => {
                        Some((name, text.clone()))
                    }
                    _ => None,
                }
            })
            .collect()
    }

    /// Where this shell stands and what it has exported, for a line that ran to its end.
    ///
    /// The bytes are counted before any value is copied, so variables over `limit` cost a
    /// count and are not reported. The names of `HOST_SET` are neither counted nor reported.
    pub fn end_state(&self, limit: usize) -> super::EndState {
        let kept: Vec<(String, &str)> = self
            .vars
            .names()
            .into_iter()
            .filter(|name| !super::HOST_SET.contains(&name.as_str()))
            .filter_map(|name| {
                let var = self.vars.get(&name)?;
                match var.value.as_ref()? {
                    Value::Scalar(text) if var.has(super::vars::EXPORT) => {
                        Some((name, text.as_str()))
                    }
                    _ => None,
                }
            })
            .collect();
        let bytes = kept.iter().fold(0usize, |sum, (name, text)| {
            sum.saturating_add(name.len()).saturating_add(text.len())
        });
        let exported = (bytes <= limit).then(|| {
            kept.into_iter()
                .map(|(name, text)| (name, text.to_owned()))
                .collect()
        });
        super::EndState {
            cwd: self.cwd.clone(),
            bytes: bytes as u64,
            exported,
        }
    }

    // -- output --------------------------------------------------------------

    /// Write to a descriptor of this shell. A closed or broken one reports why.
    pub async fn write_fd(&mut self, fd: u32, bytes: &[u8]) -> Result<WriteOutcome, Fatal> {
        let Some(target) = self.fds.get(&fd).cloned() else {
            return Ok(WriteOutcome::BadFd);
        };
        match target {
            Fd::Terminal(stream) => {
                self.hub.borrow_mut().emit(stream, bytes)?;
                Ok(WriteOutcome::Done)
            }
            Fd::Null => Ok(WriteOutcome::Done),
            Fd::PipeOut(end) => match end.write(bytes).await? {
                Written::All => Ok(WriteOutcome::Done),
                Written::Broken => Ok(WriteOutcome::Broken),
            },
            Fd::FileOut(writer) => {
                let flush = {
                    let mut writer = writer.borrow_mut();
                    writer.push(&self.hub, bytes)?
                };
                if flush {
                    let key = self.key();
                    FileWriter::flush(&writer, &self.hub, key).await?;
                }
                Ok(WriteOutcome::Done)
            }
            Fd::PipeIn(_) | Fd::Buffer(_) | Fd::FileIn(_) => Ok(WriteOutcome::BadFd),
        }
    }

    /// Write to standard error, which never stops the shell.
    pub async fn error_text(&mut self, text: &str) -> Result<(), Fatal> {
        self.write_fd(2, text.as_bytes()).await.map(|_| ())
    }

    /// Write one diagnostic line under this shell's name and current line number.
    pub async fn error_line(&mut self, message: &str) -> Result<(), Fatal> {
        let text = format!("{}: line {}: {message}\n", self.arg0, self.lineno);
        self.error_text(&text).await
    }

    // -- synced host queries -------------------------------------------------

    /// Flush every open dirty file writer at or beneath `path` before reading or stating it.
    pub async fn sync_path(&mut self, path: &str) -> Result<(), Fatal> {
        for writer in super::files::dirty_writers(&self.hub, path) {
            let key = self.key();
            FileWriter::flush(&writer, &self.hub, key).await?;
        }
        Ok(())
    }

    /// Stat `path` after flushing any dirty open writer at or beneath it.
    pub async fn stat_path(&mut self, path: &str) -> Result<super::Reply, Fatal> {
        self.sync_path(path).await?;
        let key = self.key();
        super::io::host_call(
            &self.hub,
            key,
            super::Request::Stat {
                path: path.to_owned(),
            },
        )
        .await
    }

    /// List one page of `path` after flushing any dirty open writer at or beneath it.
    pub async fn list_path(
        &mut self,
        path: &str,
        after: Option<String>,
    ) -> Result<super::Reply, Fatal> {
        self.sync_path(path).await?;
        let key = self.key();
        super::io::host_call(
            &self.hub,
            key,
            super::Request::List {
                path: path.to_owned(),
                after,
            },
        )
        .await
    }

    /// Read one chunk of `path` after flushing any dirty open writer at or beneath it.
    /// When `open` is `None`, the request's own key becomes the open handle and is returned.
    pub async fn read_path(
        &mut self,
        path: &str,
        open: Option<&RequestKey>,
        offset: u64,
        length: u64,
    ) -> Result<(RequestKey, super::Reply), Fatal> {
        self.read_path_marked(path, open, offset, length, false)
            .await
    }

    /// Read one chunk of `path`, setting `Request::Read.terminal` for a terminal plain `cat` open.
    pub async fn read_path_marked(
        &mut self,
        path: &str,
        open: Option<&RequestKey>,
        offset: u64,
        length: u64,
        terminal: bool,
    ) -> Result<(RequestKey, super::Reply), Fatal> {
        if offset == 0 {
            self.sync_path(path).await?;
        }
        let key = self.key();
        let handle = open.cloned().unwrap_or_else(|| key.clone());
        let reply = super::io::host_call(
            &self.hub,
            key,
            super::Request::Read {
                path: path.to_owned(),
                open: handle.clone(),
                offset,
                length,
                terminal,
            },
        )
        .await?;
        Ok((handle, reply))
    }

    /// Read-only view of this shell's command/builtin/manual configuration for `manuals`.
    pub fn manual_env(&self) -> crate::manuals::ManualEnv<'_> {
        crate::manuals::ManualEnv {
            commands: self.programs.keys().map(String::as_str).collect(),
            builtins: super::builtin_names(),
            not_held: &self.refused_builtins,
            host_manuals: &self.host_manuals,
            host_spellings: &self.host_spellings,
        }
    }

    /// Read the next chunk from descriptor `fd`, ticking the execution slice on non-empty reads.
    pub async fn read_fd_chunk(
        &mut self,
        fd: u32,
    ) -> Result<Result<Option<Vec<u8>>, super::HostError>, Fatal> {
        let Some(source) = self.fds.get(&fd).cloned() else {
            return Ok(Ok(None));
        };
        let chunk = match source {
            Fd::Buffer(buffer) => {
                let mut buffer = buffer.borrow_mut();
                let rest = buffer.rest();
                if rest.is_empty() {
                    Ok(None)
                } else {
                    let data = rest
                        .get(..rest.len().min(super::io::PIPE_CAPACITY))
                        .unwrap_or(rest)
                        .to_vec();
                    buffer.advance(data.len());
                    Ok(Some(data))
                }
            }
            Fd::FileIn(reader) => {
                let rest = reader.borrow().rest().to_vec();
                if !rest.is_empty() {
                    let count = rest.len();
                    reader.borrow_mut().advance(count);
                    Ok(Some(rest))
                } else {
                    let key = self.key();
                    match FileReader::refill(&reader, &self.hub, key).await? {
                        Ok(true) => {
                            let rest = reader.borrow().rest().to_vec();
                            let count = rest.len();
                            reader.borrow_mut().advance(count);
                            Ok(Some(rest))
                        }
                        Ok(false) => Ok(None),
                        Err(error) => Err(error),
                    }
                }
            }
            Fd::PipeIn(end) => {
                let data = end.read(super::io::PIPE_CAPACITY).await;
                if data.is_empty() {
                    Ok(None)
                } else {
                    Ok(Some(data))
                }
            }
            _ => Ok(None),
        };
        if matches!(chunk, Ok(Some(_))) {
            super::io::checkpoint(&self.hub).await?;
        }
        Ok(chunk)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum WriteOutcome {
    Done,
    /// The reading end is gone: the writer dies as if by SIGPIPE.
    Broken,
    BadFd,
}
