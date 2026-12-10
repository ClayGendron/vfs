//! GNU `sed`, as a pure staged pipeline: [`ParsedSed`] parses options once and names `-f`
//! script files, [`CompiledSed`] compiles the script once and names every input file it will
//! read, and [`CompiledSed::execute`] runs it over already-read bytes.
//!
//! ```text
//! sed -n '/TODO/{s/TODO: //;p}' notes.txt
//! ```

use std::collections::{BTreeMap, BTreeSet};

use crate::machine::regex::{Captures, Regex, bre_to_ere};

use super::{Misuse, OptKey, Parsed, getopt};
use crate::manuals;
use crate::specs::SED;

/// The files a run was given: each name maps to its bytes or the error text a read gave.
type Files = BTreeMap<String, Result<Vec<u8>, String>>;

/// Columns the `l` command wraps at when neither it nor `-l` names a width.
const LIST_WIDTH: usize = 70;
/// Commands a run may execute without reading a line: a script that loops forever stops here.
const STEP_BUDGET: u64 = 50_000_000;
/// Bytes the pattern and hold spaces may hold between them beyond a multiple of the input,
/// so a script that doubles them without end stops while any script bounded by its input runs.
const SPACE_FLOOR: usize = 64 << 20;
/// How many times its input a script's spaces may hold, over the floor.
const SPACE_PER_INPUT: usize = 8;
/// GNU's complaint about text after a command that takes none.
const EXTRA_CHARACTERS: &str = "extra characters after command";
/// The status of a read error, which ends the run as GNU's does.
const READ_ERROR: i32 = 4;
/// What a `sed` run produced.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct SedOutput {
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
    pub status: i32,
    /// Files to write whole, in order: each `-i` result after its backup, then the `w` targets,
    /// by the path as given.
    pub writes: Vec<SedWrite>,
}

/// One file `sed` writes whole.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SedWrite {
    pub path: String,
    pub data: Vec<u8>,
    pub kind: WriteKind,
}

/// What a write is for, so a refused backup can stop the edit it guards.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum WriteKind {
    /// The backup `-i` makes of `source` before it replaces it.
    Backup { source: String },
    /// The edited body `-i` writes over its source.
    InPlace,
    /// A `w` or `W` target.
    Script,
}

// ---------------------------------------------------------------------------
// The staged entry points: parse once -> compile once -> execute once
// ---------------------------------------------------------------------------

/// `sed` options parsed once from command arguments, ready to list `-f` script files and compile.
pub struct ParsedSed {
    options: Options,
}

impl ParsedSed {
    /// Parse raw `sed` arguments once.
    pub fn parse(args: &[String]) -> Result<Self, SedOutput> {
        Self::from_parsed(getopt(args, &SED))
    }

    /// Build from an already-executed [`getopt`] result so the dispatcher never parses twice.
    pub(super) fn from_parsed(parsed: Result<Parsed, Misuse>) -> Result<Self, SedOutput> {
        Ok(Self {
            options: Options::from_parsed(parsed)?,
        })
    }

    /// The `-f` script files `sed` must read before compiling, in order (`-` is standard input).
    pub fn script_files(&self) -> Vec<String> {
        self.options
            .sources
            .iter()
            .filter_map(|source| match source {
                Source::File(name) => Some(name.clone()),
                Source::Expr(_) => None,
            })
            .collect()
    }

    /// Compile the script pieces once using the already-read `-f` script files.
    pub fn compile(self, scripts: &Files, stdin: &[u8]) -> Result<CompiledSed, SedOutput> {
        let program = compile(&self.options, scripts, stdin)?;
        Ok(CompiledSed {
            options: self.options,
            program,
        })
    }
}

/// A compiled `sed` invocation, ready to report every input file it will read and run once.
pub struct CompiledSed {
    options: Options,
    program: Program,
}

impl CompiledSed {
    /// The files `sed` will read (operands, `-` for standard input, and `r`/`R` targets), deduped.
    pub fn input_files(&self) -> Vec<String> {
        let mut names = self.options.operand_names();
        names.extend(self.program.reads.iter().cloned());
        let mut seen = BTreeSet::new();
        names.retain(|name| seen.insert(name.clone()));
        names
    }

    /// Execute the already-compiled program over already-read files.
    pub fn execute(&self, stdin: &[u8], files: &Files) -> SedOutput {
        Machine::new(&self.options, &self.program, files).process(stdin)
    }
}

/// Run `sed` over files already read: parses once, compiles once, and executes once.
pub fn run(
    args: &[String],
    stdin: &[u8],
    files: &BTreeMap<String, Result<Vec<u8>, String>>,
) -> SedOutput {
    let parsed = match ParsedSed::parse(args) {
        Ok(parsed) => parsed,
        Err(output) => return output,
    };
    let compiled = match parsed.compile(files, stdin) {
        Ok(compiled) => compiled,
        Err(output) => return output,
    };
    compiled.execute(stdin, files)
}

// ---------------------------------------------------------------------------
// Options
// ---------------------------------------------------------------------------

/// One piece of the script, in the order the options gave it.
#[derive(Clone, Debug)]
enum Source {
    Expr(String),
    File(String),
}

#[derive(Clone, Debug, Default)]
struct Options {
    quiet: bool,
    extended: bool,
    separate: bool,
    null_data: bool,
    /// The backup suffix of `-i`, empty for none.
    in_place: Option<String>,
    line_width: usize,
    sources: Vec<Source>,
    operands: Vec<String>,
    /// `--sandbox`: the script may not name a file or a command.
    sandbox: bool,
}

impl Options {
    fn from_parsed(parsed: Result<Parsed, Misuse>) -> Result<Options, SedOutput> {
        let mut options = Options {
            line_width: LIST_WIDTH,
            ..Options::default()
        };
        let parsed = parsed.map_err(|error| match error {
            Misuse::Help | Misuse::Version => answered(&error),
            _ => usage_error(&error.text()),
        })?;
        options.operands = parsed.operands;
        for (key, value) in parsed.options {
            let value = value.unwrap_or_default();
            match key {
                OptKey::Short('n') => options.quiet = true,
                OptKey::Short('E' | 'r') => options.extended = true,
                OptKey::Short('s') => options.separate = true,
                OptKey::Short('z') => options.null_data = true,
                OptKey::Long("sandbox") => options.sandbox = true,
                OptKey::Short('i') => options.in_place = Some(value),
                OptKey::Short(flag @ ('e' | 'f' | 'l')) => options.take(flag, value)?,
                _ => {}
            }
        }
        if options.sources.is_empty() {
            if options.operands.is_empty() {
                return Err(SedOutput {
                    stderr: usage().into_bytes(),
                    status: 1,
                    ..SedOutput::default()
                });
            }
            let script = options.operands.remove(0);
            options.sources.push(Source::Expr(script));
        }
        if options.in_place.is_some() {
            options.separate = true;
            if options.operands.is_empty() {
                return Err(failure("no input files", 4));
            }
        }
        Ok(options)
    }

    /// Take the argument of `-e`, `-f` or `-l`.
    fn take(&mut self, flag: char, value: String) -> Result<(), SedOutput> {
        match flag {
            'e' => self.sources.push(Source::Expr(value)),
            'f' => self.sources.push(Source::File(value)),
            _ => {
                self.line_width = value
                    .parse()
                    .map_err(|_| failure(&format!("invalid line length: {value}"), 1))?;
            }
        }
        Ok(())
    }

    /// The input files, `-` for standard input when there are none.
    fn operand_names(&self) -> Vec<String> {
        if self.operands.is_empty() {
            vec!["-".to_owned()]
        } else {
            self.operands.clone()
        }
    }

    fn delimiter(&self) -> char {
        if self.null_data { '\0' } else { '\n' }
    }
}

mod compile;
mod exec;
#[cfg(test)]
mod tests;

use compile::{Program, compile};
use exec::Machine;

pub(super) fn failure(message: &str, status: i32) -> SedOutput {
    SedOutput {
        stderr: format!("sed: {message}\n").into_bytes(),
        status,
        ..SedOutput::default()
    }
}

pub(super) fn usage_error(message: &str) -> SedOutput {
    SedOutput {
        stderr: format!("sed: {message}\n{}", usage()).into_bytes(),
        status: 1,
        ..SedOutput::default()
    }
}

/// The synopsis of `sed`, the first line of its manual.
pub const USAGE: &str = "Usage: sed [OPTION]... {script-only-if-no-other-script} [input-file]...\n";

/// The synopsis of `sed` and the pointer to its manual.
pub(super) fn usage() -> String {
    format!("{USAGE}Try 'sed --help' for more information.\n")
}

/// What `--help` and `--version` print: the manual, or the shell's version.
pub(super) fn answered(asked: &Misuse) -> SedOutput {
    let text = match (asked, manuals::entry("sed")) {
        (Misuse::Help, Some(manual)) => manuals::printed(manual),
        _ => manuals::version("sed", manuals::DEFAULT_BRAND),
    };
    SedOutput {
        stdout: text.into_bytes(),
        ..SedOutput::default()
    }
}
