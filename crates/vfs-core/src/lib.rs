//! The vfs engine: byte-trigram extraction, posting-list building, grep
//! match verification and the gram plan read off its parse, glob matching, structure-aware chunk spans, markdown reference
//! extraction, Python import statements, the lexical (BM25) tokenizer, block-posting builder and
//! scorer, the cosine top-k kernel, and the centrality prior over a
//! reference graph.
//!
//! No grammar runs in the host's process. The files that name one are
//! reached from the worker's loop ([`serve`]) alone, and what the host holds
//! of a parse is the check of its answer ([`cut_spans`], [`cut_references`],
//! [`cut_imports`]).
//!
//! This crate is the throughput core behind the vfs gram index and the
//! semantic chunker. It holds no policy: inputs are UTF-8 bytes prepared by
//! the host language (pre-folded and newline-normalized on the gram paths),
//! outputs are exact wire shapes the host defines — posting blobs (a varint
//! count header followed by LEB128 varints of strictly positive doc-id
//! deltas) and chunk byte-spans with line ranges. Every host binding —
//! Python today, JavaScript and native Rust surfaces later — talks to these
//! types; the `python` cargo feature adds the pyo3 module and nothing else.

mod chunk;
mod cuts;
mod deadline;
mod diff;
mod glob;
mod gram_fold;
mod gram_fold_table;
mod gram_plan;
mod grams;
mod hashing;
mod imports;
mod lexical;
mod lexical_tables;
mod links;
mod postings;
mod signals;
mod signature;
mod vectors;
mod verify;
mod words;
mod worker;

#[cfg(feature = "python")]
mod python;
#[cfg(feature = "python")]
mod shell_binding;

pub use chunk::GRAMMAR_NAMES;
pub use cuts::{
    HEAP_EXIT, MAX_CONTEXT_CHARS, PythonImport, References, SpanRow, fold_line, imports as cut_imports,
    references as cut_references, spans as cut_spans,
};
pub use deadline::{BatchOutcome, CHECK_EVERY, Deadline, par_batch};
pub use diff::{
    DEFAULT_MAX_CHANGED_BYTES, DEFAULT_MAX_EDIT_DISTANCE, count_lines, line_diff_stats, line_diff_stats_batch,
};
pub use glob::{Atom, GlobProgram, GlobSet, MAX_GROUPS, ProgramError, judge_batch};
pub use gram_fold::{GRAM_FOLD_LARGEST_ORBIT, gram_fold, gram_fold_digest, gram_fold_entries, gram_fold_into, normalize_and_fold};
pub use gram_plan::{MAX_CLASS_MEMBERS, MAX_VARIANT_WIDTH, gram_plan};
pub use grams::{GRAM_SIZE, GramExtractor};
pub use hashing::{hash_embedding, hash_embedding_batch};
pub use lexical::{
    BLOCK_SIZE, BM25_B, BM25_K1, BlockRow, DrainedLexical, LexicalAccumulator, LexicalError, OverlayOutcome,
    PYTHON_VERSION, ScoreBlock, SummaryRow, UNICODE_VERSION, casefolds, char_classes, competing_blocks, decode_summary,
    overlay_postings, score, select_blocks, tokenize,
};
pub use postings::{AddDocError, DrainedPostings, PostingError, PostingRow, PostingsAccumulator, candidate_ids, decode_postings};
pub use signals::{Measure, NO_PARENT, SignalError, centrality_prior};
pub use signature::{
    SIGNATURE_CAP_BITS, SIGNATURE_FLOOR_BITS, SIGNATURE_GRAM_BITS, SIGNATURE_GROUP_GRAMS, SIGNATURE_HASHES,
    SIGNATURE_STEP_BITS, signature_admits, signature_of, signature_tests, signatures,
};
pub use vectors::{VectorError, cosine_topk};
pub use verify::{Hit, Matcher, PatternError, count_batch, hits_batch};
pub use words::{FileWords, WordsError, WordsRow, chunk_words, overlay_words};
pub use worker::serve;
