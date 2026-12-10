//! Text to a tree. Nothing here knows how a tree runs.

pub mod arith;
pub mod ast;
mod parser;

use std::fmt;

pub use parser::{EXPECTED, REFUSED, is_name, line_starts, parse};

/// Bash reserved words recognized by the shell grammar.
pub const KEYWORDS: &[&str] = &[
    "if", "then", "else", "elif", "fi", "case", "esac", "for", "select", "while", "until", "do",
    "done", "in", "function", "time", "{", "}", "!", "[[", "]]", "coproc",
];

/// Every budget enforced by the parser or the machine, spelled as its `limits` key.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BudgetKey {
    MemoryBytes,
    LoopIterations,
    FunctionDepth,
    Nesting,
    Slice,
    OutputBytes,
    VerbCalls,
    SourceBytes,
    Tokens,
    Depth,
    PipelineStages,
    BraceWords,
    GlobVisits,
}

impl BudgetKey {
    /// Every budget key enforced by the parser or the machine.
    pub const ALL: &[BudgetKey] = &[
        BudgetKey::MemoryBytes,
        BudgetKey::LoopIterations,
        BudgetKey::FunctionDepth,
        BudgetKey::Nesting,
        BudgetKey::Slice,
        BudgetKey::OutputBytes,
        BudgetKey::VerbCalls,
        BudgetKey::SourceBytes,
        BudgetKey::Tokens,
        BudgetKey::Depth,
        BudgetKey::PipelineStages,
        BudgetKey::BraceWords,
        BudgetKey::GlobVisits,
    ];

    /// The canonical `limits` key name.
    pub const fn as_str(self) -> &'static str {
        match self {
            BudgetKey::MemoryBytes => "memory_bytes",
            BudgetKey::LoopIterations => "loop_iterations",
            BudgetKey::FunctionDepth => "function_depth",
            BudgetKey::Nesting => "nesting",
            BudgetKey::Slice => "slice",
            BudgetKey::OutputBytes => "output_bytes",
            BudgetKey::VerbCalls => "verb_calls",
            BudgetKey::SourceBytes => "source_bytes",
            BudgetKey::Tokens => "tokens",
            BudgetKey::Depth => "depth",
            BudgetKey::PipelineStages => "pipeline_stages",
            BudgetKey::BraceWords => "brace_words",
            BudgetKey::GlobVisits => "glob_visits",
        }
    }

    /// Decode a canonical `limits` key name from the wire.
    pub fn from_wire(name: &str) -> Option<BudgetKey> {
        Some(match name {
            "memory_bytes" => BudgetKey::MemoryBytes,
            "loop_iterations" => BudgetKey::LoopIterations,
            "function_depth" => BudgetKey::FunctionDepth,
            "nesting" => BudgetKey::Nesting,
            "slice" => BudgetKey::Slice,
            "output_bytes" => BudgetKey::OutputBytes,
            "verb_calls" => BudgetKey::VerbCalls,
            "source_bytes" => BudgetKey::SourceBytes,
            "tokens" => BudgetKey::Tokens,
            "depth" => BudgetKey::Depth,
            "pipeline_stages" => BudgetKey::PipelineStages,
            "brace_words" => BudgetKey::BraceWords,
            "glob_visits" => BudgetKey::GlobVisits,
            _ => return None,
        })
    }
}

impl fmt::Display for BudgetKey {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// The budgets a parse runs under. A host may set any of them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ParseLimits {
    pub source_bytes: usize,
    pub tokens: u32,
    pub depth: u32,
    pub pipeline_stages: u32,
}

/// One mebibyte of source.
pub const SOURCE_BYTES: usize = 1 << 20;
pub const TOKENS: u32 = 100_000;
pub const DEPTH: u32 = 200;
pub const PIPELINE_STAGES: u32 = 64;

impl Default for ParseLimits {
    fn default() -> Self {
        ParseLimits {
            source_bytes: SOURCE_BYTES,
            tokens: TOKENS,
            depth: DEPTH,
            pipeline_stages: PIPELINE_STAGES,
        }
    }
}

/// Why a line did not parse.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ParseError {
    /// Malformed text: where it went wrong and what was expected there.
    Syntax(SyntaxError),
    /// A construct this shell does not run, named with its reason.
    Refused(Position, &'static str, &'static str),
    /// A parse budget was spent: which one, and its limit.
    Budget(BudgetKey, u64),
}

/// Malformed text, as the parser that stopped on it saw it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SyntaxError {
    /// Where the text went wrong.
    pub at: Position,
    /// What bash prints for it, without the `bash: line N: ` prefix.
    pub message: String,
    /// What the failing rule wanted there, each spelled as one of [`EXPECTED`]; never empty.
    pub expected: &'static [&'static str],
    /// Whether the whole line ran out with a construct still open, where bash would read on.
    pub incomplete: bool,
}

/// A point in the source.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub struct Position {
    pub line: u32,
    pub column: u32,
    pub offset: u32,
}

impl ParseError {
    /// The message bash would print for it, without the `bash: ` prefix.
    pub fn message(&self) -> String {
        match self {
            ParseError::Syntax(error) => format!("line {}: {}", error.at.line, error.message),
            ParseError::Refused(at, construct, reason) => {
                format!("line {}: {}: refused: {}", at.line, construct, reason)
            }
            ParseError::Budget(which, limit) => format!("{which} budget of {limit} exceeded"),
        }
    }
}
