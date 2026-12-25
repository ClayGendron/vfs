//! The pyo3 binding maturin embeds into the vfs-py wheel as `vfs._native`.
//!
//! Thin by contract: bytes and ints in, bytes and ints out, no Python
//! objects inside the engine. The host seam (`vfs/native.py`) owns fold and
//! normalization policy and refuses to import on a `PROTOCOL_VERSION`
//! mismatch — the extension is required, there is no fallback.

use std::borrow::Cow;
use std::sync::{Mutex, OnceLock};

use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::pybacked::{PyBackedBytes, PyBackedStr};
use pyo3::types::{PyBytes, PyDict, PyString};

use crate::chunk::GRAMMAR_NAMES;
use crate::cuts;
use crate::deadline::Deadline;
use crate::diff::{
    DEFAULT_MAX_CHANGED_BYTES, DEFAULT_MAX_EDIT_DISTANCE, line_diff_stats as diff_stats,
    line_diff_stats_batch as diff_stats_batch,
};
use crate::glob::{Atom, GlobProgram as Program, GlobSet as Set, fold_atoms, judge_batch};
use crate::gram_fold::{
    GRAM_FOLD_LARGEST_ORBIT, gram_fold_digest as fold_digest, gram_fold_entries as fold_entries,
    gram_fold_into as fold_into,
};
use crate::gram_plan::{MAX_CLASS_MEMBERS, MAX_VARIANT_WIDTH};
use crate::grams::GramExtractor;
use crate::hashing::{hash_embedding as hash_embed, hash_embedding_batch as hash_embed_batch};
use crate::lexical::{self, DrainedLexical, LexicalAccumulator, ScoreBlock};
use crate::postings::{DrainedPostings, PostingsAccumulator, candidate_ids as candidates};
use crate::signals::{Measure, centrality_prior as prior};
use crate::signature::{
    SIGNATURE_CAP_BITS, SIGNATURE_FLOOR_BITS, SIGNATURE_GRAM_BITS, SIGNATURE_GROUP_GRAMS, SIGNATURE_HASHES,
    SIGNATURE_STEP_BITS, signature_admits, signature_tests, signatures,
};
use crate::vectors::cosine_topk;
use crate::verify::{Matcher, count_batch, hits_batch};
use crate::words::{self, WordsRow};
use crate::worker::serve;

/// Bumped on any change to the seam's shapes or semantics; the Python side
/// refuses to import on a mismatch rather than guessing.
const PROTOCOL_VERSION: u32 = 28;

static GATE: OnceLock<Mutex<GramExtractor>> = OnceLock::new();

/// Count distinct trigrams of pre-folded bytes, early-exiting past `cap`:
/// any return value greater than `cap` means "over cap".
#[pyfunction]
fn distinct_gram_count(data: &[u8], cap: usize) -> usize {
    let gate = GATE.get_or_init(|| Mutex::new(GramExtractor::new()));
    gate.lock().expect("gate poisoned").distinct_capped(data, cap)
}

/// Each raw body's gram signature, all zero for one whose folded bytes hold no trigram; off the GIL.
#[pyfunction]
fn gram_signatures<'py>(py: Python<'py>, bodies: Vec<PyBackedBytes>) -> Vec<Bound<'py, PyBytes>> {
    let views: Vec<&[u8]> = bodies.iter().map(|body| body.as_ref()).collect();
    let made = py.detach(|| signatures(&views));
    made.iter().map(|bits| PyBytes::new(py, bits)).collect()
}

/// The hashes a gram plan asks a signature for, a group a branch, in the order they are asked.
#[pyfunction(name = "signature_tests")]
fn signature_tests_of(plan: Vec<Vec<u32>>) -> Vec<Vec<u32>> {
    signature_tests(&plan)
}

/// One call's signature tests, as `signature_tests` made them, held ready for many signatures.
#[pyclass(frozen)]
struct SignatureFilter {
    groups: Vec<Vec<u32>>,
}

#[pymethods]
impl SignatureFilter {
    #[new]
    fn new(groups: Vec<Vec<u32>>) -> Self {
        Self { groups }
    }

    /// Whether a body with these bits may hold every gram of some group.
    fn admits(&self, bits: &[u8]) -> bool {
        signature_admits(bits, &self.groups)
    }
}

/// The gram index's case fold over newline-normalized UTF-8 bytes: every
/// code point to its case orbit's image, other bytes unchanged.
///
/// The fold is written straight into a bytes object the input's size. An
/// image shorter than its source leaves it short, and only then is the
/// folded prefix copied into a bytes object of its own length.
#[pyfunction]
fn gram_fold<'py>(py: Python<'py>, data: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    let mut written = 0;
    let folded = PyBytes::new_with(py, data.len(), |out| {
        written = py.detach(|| fold_into(data, out));
        Ok(())
    })?;
    if written == data.len() {
        return Ok(folded);
    }
    Ok(PyBytes::new(py, &folded.as_bytes()[..written]))
}

/// The fold table's digest, which changes exactly when the table does.
#[pyfunction]
fn gram_fold_digest() -> &'static str {
    fold_digest()
}

/// The fold table as `(source, image)` code point pairs, ascending by source.
#[pyfunction]
fn gram_fold_entries() -> Vec<(u32, u32)> {
    fold_entries().to_vec()
}

/// Signed BLAKE2b feature-hash unit vector over `text`'s lexical tokens and bigrams.
#[pyfunction]
fn hash_embedding(py: Python<'_>, text: PyBackedStr, dimension: usize) -> PyResult<Vec<f64>> {
    py.detach(|| hash_embed(&text, dimension)).map_err(PyValueError::new_err)
}

/// Batched `hash_embedding` over `texts`, parallelized across rayon workers off the GIL.
#[pyfunction]
fn hash_embedding_batch(py: Python<'_>, texts: Vec<PyBackedStr>, dimension: usize) -> PyResult<Vec<Vec<f64>>> {
    let views: Vec<&str> = texts.iter().map(|s| &**s).collect();
    py.detach(|| hash_embed_batch(&views, dimension)).map_err(PyValueError::new_err)
}

type PostingDbRow<'py> = (i64, u32, Bound<'py, PyBytes>, i64, u32, usize);

/// Streaming posting-set builder: feed (doc_id, folded bytes) in strictly
/// increasing doc-id order, then drain gram-ordered byte-capped batches of
/// (gram_key, blob, doc_count) rows.
#[pyclass]
struct PostingsBuilder {
    accumulator: Option<PostingsAccumulator>,
    drained: Option<DrainedPostings>,
}

impl PostingsBuilder {
    fn ensure_drained(&mut self, py: Python<'_>) -> PyResult<&mut DrainedPostings> {
        if self.drained.is_none() {
            let Some(accumulator) = self.accumulator.take() else {
                return Err(PyValueError::new_err("builder was never fed; create a fresh one"));
            };
            self.drained = Some(py.detach(|| accumulator.finish()));
        }
        Ok(self.drained.as_mut().expect("just installed"))
    }
}

#[pymethods]
impl PostingsBuilder {
    #[new]
    fn new() -> Self {
        Self { accumulator: Some(PostingsAccumulator::new()), drained: None }
    }

    fn add_docs(&mut self, py: Python<'_>, docs: Vec<(i64, PyBackedBytes)>) -> PyResult<()> {
        let Some(accumulator) = self.accumulator.as_mut() else {
            return Err(PyValueError::new_err("builder is already draining; create a fresh one"));
        };
        py.detach(|| {
            for (doc_id, data) in &docs {
                accumulator
                    .add_doc(*doc_id, data.as_ref())
                    .map_err(|err| PyValueError::new_err(err.to_string()))?;
            }
            Ok(())
        })
    }

    fn add_raw_docs(&mut self, py: Python<'_>, docs: Vec<(i64, PyBackedStr)>) -> PyResult<()> {
        let Some(accumulator) = self.accumulator.as_mut() else {
            return Err(PyValueError::new_err("builder is already draining; create a fresh one"));
        };
        let views: Vec<(i64, &str)> = docs.iter().map(|(id, text)| (*id, &**text)).collect();
        py.detach(|| accumulator.add_raw_docs(&views).map_err(|err| PyValueError::new_err(err.to_string())))
    }

    fn next_batch<'py>(
        &mut self,
        py: Python<'py>,
        byte_cap: usize,
    ) -> PyResult<Option<Vec<(u32, Bound<'py, PyBytes>, u32)>>> {
        let drained = self.ensure_drained(py)?;
        let mut out = Vec::new();
        let visited = drained.visit_next_batch(byte_cap, |gram, hdr, deltas, doc_count| {
            let blob = PyBytes::new_with(py, hdr.len() + deltas.len(), |buf| {
                buf[..hdr.len()].copy_from_slice(hdr);
                buf[hdr.len()..].copy_from_slice(deltas);
                Ok(())
            })
            .expect("bytes allocation");
            out.push((gram, blob, doc_count));
        });
        Ok(visited.then_some(out))
    }

    fn next_posting_rows<'py>(
        &mut self,
        py: Python<'py>,
        epoch: i64,
        encoding: i64,
        byte_cap: usize,
    ) -> PyResult<Option<Vec<PostingDbRow<'py>>>> {
        let drained = self.ensure_drained(py)?;
        let mut out = Vec::new();
        let visited = drained.visit_next_batch(byte_cap, |gram, hdr, deltas, doc_count| {
            let blob_len = hdr.len() + deltas.len();
            let blob = PyBytes::new_with(py, blob_len, |buf| {
                buf[..hdr.len()].copy_from_slice(hdr);
                buf[hdr.len()..].copy_from_slice(deltas);
                Ok(())
            })
            .expect("bytes allocation");
            out.push((epoch, gram, blob, encoding, doc_count, blob_len));
        });
        Ok(visited.then_some(out))
    }
}

/// The compiled match authority for one grep pattern: bodies of UTF-8
/// bytes in, per-line hit facts out. The pattern arrives fully assembled
/// (escaping, word-wrapping, and the language gate are host policy);
/// `budget` is wall seconds from call start — bodies started past it are
/// skipped and the outcome reports incomplete.
#[pyclass]
struct ContentMatcher {
    matcher: Matcher,
}

#[pymethods]
impl ContentMatcher {
    #[new]
    fn new(pattern: &str, case_insensitive: bool) -> PyResult<Self> {
        Matcher::new(pattern, case_insensitive)
            .map(|matcher| Self { matcher })
            .map_err(|err| PyValueError::new_err(err.to_string()))
    }

    /// The gram plan read off the parse this matcher compiles: `None` when a body need hold no
    /// gram, else branches of packed grams in ascending order, every gram of one branch required.
    fn gram_plan(&self) -> Option<Vec<Vec<u32>>> {
        self.matcher.gram_plan().map(<[Vec<u32>]>::to_vec)
    }

    /// Matched-line counts per body (non-matching lines when `invert`),
    /// each capped at `cap`; returns (counts, completed).
    #[pyo3(signature = (bodies, *, cap, invert, budget))]
    fn count_lines(
        &self,
        py: Python<'_>,
        bodies: Vec<PyBackedBytes>,
        cap: Option<u64>,
        invert: bool,
        budget: Option<f64>,
    ) -> (Vec<u64>, bool) {
        let deadline = Deadline::after(budget);
        let slices: Vec<&[u8]> = bodies.iter().map(|body| body.as_ref()).collect();
        let outcome = py.detach(|| count_batch(&self.matcher, &slices, cap, invert, deadline));
        (outcome.results, outcome.completed)
    }

    /// Per body, up-to-`cap` hits as (start_line, end_line, match_line,
    /// context bytes) with 1-based line numbers; returns (hits, completed).
    #[pyo3(signature = (bodies, *, before, after, cap, invert, budget))]
    #[allow(clippy::too_many_arguments)]
    fn hit_lines<'py>(
        &self,
        py: Python<'py>,
        bodies: Vec<PyBackedBytes>,
        before: u32,
        after: u32,
        cap: Option<u64>,
        invert: bool,
        budget: Option<f64>,
    ) -> (Vec<Vec<(u32, u32, u32, Bound<'py, PyBytes>)>>, bool) {
        let deadline = Deadline::after(budget);
        let slices: Vec<&[u8]> = bodies.iter().map(|body| body.as_ref()).collect();
        let outcome =
            py.detach(|| hits_batch(&self.matcher, &slices, before, after, cap, invert, deadline));
        let rows = outcome
            .results
            .iter()
            .zip(&slices)
            .map(|(hits, body)| {
                hits.iter()
                    .map(|hit| {
                        let content = PyBytes::new(py, &body[hit.span.0..hit.span.1]);
                        (hit.start_line, hit.end_line, hit.match_line, content)
                    })
                    .collect()
            })
            .collect();
        (rows, outcome.completed)
    }
}

/// One compiled glob pattern: the host's atoms in, whole-subject verdicts
/// out. Each atom is `(op, ranges)`: `lit` carries its one character as
/// the range `(c, c)`, `class` and `nclass` their sorted, disjoint ranges,
/// and `one`, `star`, `dot`, `never`, `sep`, `mid` and `tail` none.
/// With `fold`, the atoms are case-folded first (`fold_atoms`).
#[pyclass(frozen)]
struct GlobProgram {
    program: Program,
}

#[pymethods]
impl GlobProgram {
    #[new]
    #[pyo3(signature = (atoms, *, fold = false))]
    fn new(atoms: Vec<(String, Vec<(char, char)>)>, fold: bool) -> PyResult<Self> {
        let atoms = atoms
            .into_iter()
            .map(|(op, ranges)| glob_atom(&op, ranges))
            .collect::<Result<Vec<_>, String>>()
            .map_err(PyValueError::new_err)?;
        let atoms = if fold { fold_atoms(&atoms) } else { atoms };
        Program::new(&atoms).map(|program| Self { program }).map_err(|err| PyValueError::new_err(err.to_string()))
    }

    /// Whether *subject* matches, whole, from its first character.
    fn is_match(&self, subject: &str) -> bool {
        self.program.is_match(subject)
    }
}

/// One call's glob programs in groups: rows of `(path, name)` in, one
/// verdict word per row out, bit `g` set when a program of group `g`
/// matches. Built by `glob_set`; there is no Python constructor.
#[pyclass(frozen)]
struct GlobSet {
    set: Set,
}

#[pymethods]
impl GlobSet {
    /// Every row's verdict, judged in parallel off the GIL; `budget` is wall
    /// seconds from call start. A row past it is `None`; returns (verdicts, completed).
    #[pyo3(signature = (rows, *, budget))]
    fn judge(&self, py: Python<'_>, rows: Vec<(PyBackedStr, PyBackedStr)>, budget: Option<f64>) -> (Vec<Option<u64>>, bool) {
        let deadline = Deadline::after(budget);
        let outcome = py.detach(|| judge_batch(&self.set, &rows, deadline));
        (outcome.results, outcome.completed)
    }
}

/// One program of a set as the host sends it: its atoms and whether it reads the path.
type HostProgram = (Vec<(String, Vec<(char, char)>)>, bool);

/// Build one call's set: `programs` are `(atoms, by_path)` pairs in the
/// atom shape `GlobProgram` takes, `groups` lists of program indices.
/// Built off the GIL under `budget`; `None` when the build reached it.
/// With `fold`, every program's atoms are case-folded first (`fold_atoms`).
#[pyfunction]
#[pyo3(signature = (programs, groups, *, budget, fold = false))]
fn glob_set(
    py: Python<'_>,
    programs: Vec<HostProgram>,
    groups: Vec<Vec<usize>>,
    budget: Option<f64>,
    fold: bool,
) -> PyResult<Option<GlobSet>> {
    let deadline = Deadline::after(budget);
    let programs = programs
        .into_iter()
        .map(|(atoms, by_path)| {
            let atoms = atoms.into_iter().map(|(op, ranges)| glob_atom(&op, ranges)).collect::<Result<Vec<_>, String>>()?;
            Ok((if fold { fold_atoms(&atoms) } else { atoms }, by_path))
        })
        .collect::<Result<Vec<_>, String>>()
        .map_err(PyValueError::new_err)?;
    let built = py.detach(|| Set::build(programs, groups, deadline)).map_err(|err| PyValueError::new_err(err.to_string()))?;
    Ok(built.map(|set| GlobSet { set }))
}

/// One host atom, refused when its op is unknown or its ranges do not fit the op.
fn glob_atom(op: &str, ranges: Vec<(char, char)>) -> Result<Atom, String> {
    let fits = match op {
        "lit" => ranges.len() == 1 && ranges[0].0 == ranges[0].1,
        "class" | "nclass" => !ranges.is_empty(),
        _ => ranges.is_empty(),
    };
    if !fits {
        return Err(format!("glob atom {op:?} cannot carry {} ranges", ranges.len()));
    }
    match op {
        "lit" => Ok(Atom::Lit(ranges[0].0)),
        "one" => Ok(Atom::One),
        "star" => Ok(Atom::Star),
        "class" => Ok(Atom::Class(ranges)),
        "nclass" => Ok(Atom::NClass(ranges)),
        "dot" => Ok(Atom::Dot),
        "never" => Ok(Atom::Never),
        "sep" => Ok(Atom::Sep),
        "mid" => Ok(Atom::Mid),
        "tail" => Ok(Atom::Tail),
        _ => Err(format!("unknown glob atom {op:?}")),
    }
}

/// The manual of a name the shell runs, as `NAME --help` prints it, or `None`
/// for a name with no manual.
#[pyfunction]
fn shell_manual(name: &str) -> Option<String> {
    shell::manuals::entry(name).map(shell::manuals::printed)
}

/// What `NAME --version` prints: the shell's configured brand and version.
#[pyfunction]
#[pyo3(signature = (name, brand = None))]
fn shell_version(name: &str, brand: Option<&str>) -> String {
    shell::manuals::version(name, brand.unwrap_or(shell::manuals::DEFAULT_BRAND))
}

/// Parse GNU `getopt_long` options using the shell crate's own prefix resolver.
#[pyfunction]
fn shell_parse_options<'py>(
    py: Python<'py>,
    args: Vec<String>,
    flags: &str,
    valued: &str,
    longs: Vec<(String, String, bool)>,
) -> PyResult<(&'static str, Py<PyAny>)> {
    let borrowed: Vec<(&str, &str, bool)> = longs
        .iter()
        .map(|(n, k, t)| (n.as_str(), k.as_str(), *t))
        .collect();
    match shell::programs::parse_options(&args, flags, valued, &borrowed) {
        shell::programs::ParsedOptions::Ok { options, operands } => {
            Ok(("ok", (options, operands).into_pyobject(py)?.into_any().unbind()))
        }
        shell::programs::ParsedOptions::Help => Ok(("help", py.None())),
        shell::programs::ParsedOptions::Version => Ok(("version", py.None())),
        shell::programs::ParsedOptions::Misuse(msg) => {
            Ok(("misuse", msg.into_pyobject(py)?.into_any().unbind()))
        }
    }
}

/// Parse `grep` words using the shell crate's `GREP` table and resolver.
#[pyfunction]
fn shell_parse_grep<'py>(py: Python<'py>, args: Vec<String>) -> PyResult<(&'static str, Py<PyAny>)> {
    match shell::programs::parse_grep_host(&args) {
        shell::programs::GrepHostParse::HandBack => Ok(("hand_back", py.None())),
        shell::programs::GrepHostParse::FilesFromTwice => Ok(("files_from_twice", py.None())),
        shell::programs::GrepHostParse::Walk { what, operands } => {
            Ok(("walk", (what, operands).into_pyobject(py)?.into_any().unbind()))
        }
        shell::programs::GrepHostParse::Parsed {
            patterns,
            dialect,
            options,
            with_name,
            includes,
            excludes,
            operands,
            files_from,
            counts,
        } => {
            let dict = PyDict::new(py);
            dict.set_item("patterns", patterns)?;
            dict.set_item("dialect", dialect)?;
            dict.set_item("options", options)?;
            dict.set_item("with_name", with_name)?;
            dict.set_item("includes", includes)?;
            dict.set_item("excludes", excludes)?;
            dict.set_item("operands", operands)?;
            dict.set_item("files_from", files_from)?;
            let counts_str: Vec<(String, String)> =
                counts.into_iter().map(|(c, v)| (c.to_string(), v)).collect();
            dict.set_item("counts", counts_str)?;
            Ok(("parsed", dict.into_any().unbind()))
        }
    }
}

/// Parse `find` words using the shell crate's `FindParser`.
#[pyfunction]
fn shell_parse_find<'py>(py: Python<'py>, args: Vec<String>) -> PyResult<(&'static str, Py<PyAny>)> {
    match shell::programs::parse_find_host(&args) {
        shell::programs::FindHostParse::HandBack => Ok(("hand_back", py.None())),
        shell::programs::FindHostParse::Walk { starts, token } => {
            Ok(("walk", (starts, token).into_pyobject(py)?.into_any().unbind()))
        }
        shell::programs::FindHostParse::Parsed {
            starts,
            mindepth,
            maxdepth,
            tests,
        } => {
            let py_tests: Vec<(&'static str, &'static str, String, bool)> = tests
                .into_iter()
                .map(|t| (t.token, t.reads, t.value, t.nocase))
                .collect();
            Ok((
                "parsed",
                (starts, mindepth, maxdepth, py_tests)
                    .into_pyobject(py)?
                    .into_any()
                    .unbind(),
            ))
        }
    }
}

/// Grammar names the chunk registry serves; the host's extension map
/// filters against this instead of guessing.
#[pyfunction]
fn supported_grammars() -> Vec<&'static str> {
    GRAMMAR_NAMES.to_vec()
}

/// Serve parses over the process's standard streams until the host closes them; it never returns.
///
/// This is the whole life of a grammar worker: a Python that loaded this
/// extension's file and nothing else. A process that imported vfs is a host,
/// and a parse there could end every caller's work, so there it raises
/// `RuntimeError` before a stream is touched.
#[pyfunction]
fn grammar_worker(py: Python<'_>, stack: usize, heap: usize, reads: usize) -> PyResult<()> {
    if py.import("sys")?.getattr("modules")?.contains("vfs")? {
        return Err(PyRuntimeError::new_err("a grammar runs in a worker process, never in one that imported vfs"));
    }
    py.detach(|| serve(PROTOCOL_VERSION, stack, heap, reads))
}

/// `(start, end, line_start, line_end, oversized)`: byte offsets and 1-based lines.
type SpanTuple = (u32, u32, u32, u32, bool);

/// The host's half of a chunk answer, off the GIL: each body's spans, `None` for one whose grammar is not known.
///
/// The whole answer is `None` where its spans do not cut the bodies they are
/// said to cut, end to end. It runs no grammar.
#[pyfunction]
fn cut_spans(
    py: Python<'_>,
    bodies: Vec<PyBackedBytes>,
    answer: PyBackedBytes,
    chunk_size: usize,
) -> Option<Vec<Option<Vec<SpanTuple>>>> {
    let slices: Vec<&[u8]> = bodies.iter().map(|body| body.as_ref()).collect();
    let tuple = |row: cuts::SpanRow| (row.start, row.end, row.line_start, row.line_end, row.oversized);
    py.detach(|| {
        let parts = cuts::spans(&slices, &answer, chunk_size)?;
        Some(parts.into_iter().map(|rows| rows.map(|rows| rows.into_iter().map(tuple).collect())).collect())
    })
}

/// The host's half of a references answer: `(destination, folded line)` rows, or `None` where a place does not stand.
///
/// The references of one line share one string. It runs no grammar.
#[pyfunction]
fn cut_references<'py>(
    py: Python<'py>,
    body: PyBackedBytes,
    answer: PyBackedBytes,
) -> Option<Vec<(Bound<'py, PyString>, Bound<'py, PyString>)>> {
    let found = py.detach(|| cuts::references(&body, &answer))?;
    let lines: Vec<Bound<'py, PyString>> = found.lines.iter().map(|line| PyString::new(py, line)).collect();
    Some(found.rows.iter().map(|(dest, line)| (PyString::new(py, dest), lines[*line].clone())).collect())
}

/// The host's half of an imports answer: one row a statement, or `None` where a place does not stand.
#[pyfunction]
fn cut_imports(py: Python<'_>, body: PyBackedBytes, answer: PyBackedBytes) -> Option<Vec<ImportRow>> {
    let rows = py.detach(|| cuts::imports(&body, &answer))?;
    Some(rows.into_iter().map(|r| (r.modules, r.names, r.level, r.context)).collect())
}

/// One import-statement row: module paths, imported names, dot count, folded line.
type ImportRow = (Vec<String>, Vec<String>, usize, String);

/// The lexical tokenizer: folded terms in order, duplicates kept.
#[pyfunction]
fn tokenize(content: &str) -> Vec<String> {
    lexical::tokenize(content)
}

/// The overlay counts kernel over borrowed bodies, off the GIL: per query
/// term, the `(doc_id, tf, dl)` postings of the bodies holding it in the
/// order the bodies were given; then the bodies counted, their summed
/// token count, and whether every body was reached. `budget` is wall
/// seconds from call start, read between bodies.
#[pyfunction]
#[pyo3(signature = (docs, terms, *, budget))]
fn overlay_postings(
    py: Python<'_>,
    docs: Vec<(i64, PyBackedStr)>,
    terms: Vec<String>,
    budget: Option<f64>,
) -> (Vec<Vec<(i64, u32, u32)>>, u64, u64, bool) {
    let deadline = Deadline::after(budget);
    let bodies: Vec<(i64, &str)> = docs.iter().map(|(doc_id, text)| (*doc_id, &**text)).collect();
    let queries: Vec<&str> = terms.iter().map(String::as_str).collect();
    let outcome = py.detach(|| lexical::overlay_postings(&bodies, &queries, deadline));
    (outcome.postings, outcome.reached, outcome.total_dl, outcome.completed)
}

/// One file's words as they are stored: `(chunk_lengths, words)`.
type WordsPair<'py> = (Bound<'py, PyBytes>, Bound<'py, PyBytes>);

/// Each file's words from the texts of its chunks, in order; off the GIL, on the calling thread alone.
#[pyfunction]
fn chunk_words<'py>(py: Python<'py>, files: Vec<Vec<PyBackedStr>>) -> Vec<WordsPair<'py>> {
    let views: Vec<Vec<&str>> = files.iter().map(|chunks| chunks.iter().map(|chunk| &**chunk).collect()).collect();
    let made = py.detach(|| words::chunk_words(&views));
    made.iter().map(|file| (PyBytes::new(py, &file.chunk_lengths), PyBytes::new(py, &file.words))).collect()
}

/// The overlay's count over stored words, off the GIL: rows of `(first document, chunk_lengths, words)`,
/// a chunk a document, answered as `overlay_postings` answers. A damaged row raises `ValueError`.
#[pyfunction]
#[pyo3(signature = (rows, terms, *, budget))]
fn overlay_words(
    py: Python<'_>,
    rows: Vec<(i64, PyBackedBytes, PyBackedBytes)>,
    terms: Vec<String>,
    budget: Option<f64>,
) -> PyResult<(Vec<Vec<(i64, u32, u32)>>, u64, u64, bool)> {
    let deadline = Deadline::after(budget);
    let views: Vec<WordsRow> =
        rows.iter().map(|(first, chunk_lengths, words)| WordsRow { first: *first, chunk_lengths, words }).collect();
    let queries: Vec<&str> = terms.iter().map(String::as_str).collect();
    let counted = py.detach(|| words::overlay_words(&views, &queries, deadline));
    let outcome = counted.map_err(|err| PyValueError::new_err(err.to_string()))?;
    Ok((outcome.postings, outcome.reached, outcome.total_dl, outcome.completed))
}

/// One byte of class flags per code point (word 1, upper 2, lower 4,
/// digit 8, assigned 16) from the generated tables, for the parity check.
#[pyfunction]
fn lexical_char_classes(py: Python<'_>) -> Bound<'_, PyBytes> {
    PyBytes::new(py, &lexical::char_classes())
}

/// The generated casefold map as `(code point, fold)` pairs.
#[pyfunction]
fn lexical_casefolds() -> Vec<(u32, &'static str)> {
    lexical::casefolds().to_vec()
}

/// The Python shapes of a summary row, a block row, and their epoch-prefixed DB tuples.
type SummaryTuple<'py> = (Bound<'py, PyString>, u32, f64, f64, Bound<'py, PyBytes>);
type BlockTuple<'py> = (Bound<'py, PyString>, u32, u32, Bound<'py, PyBytes>, Bound<'py, PyBytes>, Bound<'py, PyBytes>);
type SummaryDbRow<'py> = (i64, Bound<'py, PyString>, u32, f64, f64, Bound<'py, PyBytes>);
type BlockDbRow<'py> =
    (i64, Bound<'py, PyString>, u32, u32, Bound<'py, PyBytes>, Bound<'py, PyBytes>, Bound<'py, PyBytes>);

/// Streaming lexical builder: feed `(doc_id, text)` in strictly increasing
/// doc-id order (each call returns the docs' token counts), `finish` for
/// `(n_docs, avg_dl)` — or `vocabulary` then `finish_under` a base's mean
/// length and one idf per term — then drain term-ordered summary and block rows.
#[pyclass]
struct LexicalBuilder {
    accumulator: Option<LexicalAccumulator>,
    drained: Option<DrainedLexical>,
}

impl LexicalBuilder {
    fn sealed(&mut self, py: Python<'_>) -> &mut DrainedLexical {
        if self.drained.is_none() {
            let accumulator = self.accumulator.take().expect("one of the two is always present");
            self.drained = Some(py.detach(|| accumulator.finish()));
        }
        self.drained.as_mut().expect("just installed")
    }
}

#[pymethods]
impl LexicalBuilder {
    #[new]
    fn new() -> Self {
        Self { accumulator: Some(LexicalAccumulator::new()), drained: None }
    }

    fn add_docs(&mut self, py: Python<'_>, docs: Vec<(i64, PyBackedStr)>) -> PyResult<Vec<u32>> {
        let Some(accumulator) = self.accumulator.as_mut() else {
            return Err(PyValueError::new_err(lexical::LexicalError::Sealed.to_string()));
        };
        py.detach(|| {
            docs.iter()
                .map(|(doc_id, text)| accumulator.add_doc(*doc_id, text).map_err(|err| PyValueError::new_err(err.to_string())))
                .collect()
        })
    }

    fn finish(&mut self, py: Python<'_>) -> (u64, f64) {
        let drained = self.sealed(py);
        (drained.n_docs, drained.avg_dl)
    }

    fn vocabulary(&self) -> PyResult<Vec<(String, u32)>> {
        let Some(accumulator) = self.accumulator.as_ref() else {
            return Err(PyValueError::new_err(lexical::LexicalError::Sealed.to_string()));
        };
        Ok(accumulator.vocabulary())
    }

    fn finish_under(&mut self, py: Python<'_>, avg_dl: f64, idfs: Vec<f64>) -> PyResult<(u64, f64)> {
        let Some(accumulator) = self.accumulator.take() else {
            return Err(PyValueError::new_err(lexical::LexicalError::Sealed.to_string()));
        };
        let terms = accumulator.distinct_terms();
        if idfs.len() != terms {
            self.accumulator = Some(accumulator);
            let refusal = lexical::LexicalError::IdfCount { given: idfs.len(), terms };
            return Err(PyValueError::new_err(refusal.to_string()));
        }
        let drained = py.detach(|| accumulator.finish_under(avg_dl, &idfs)).expect("the idf count was checked");
        let stats = (drained.n_docs, drained.avg_dl);
        self.drained = Some(drained);
        Ok(stats)
    }

    fn next_df_batch<'py>(&mut self, py: Python<'py>, row_cap: usize) -> Option<Vec<SummaryTuple<'py>>> {
        let drained = self.sealed(py);
        let mut out = Vec::new();
        let visited = drained.visit_next_df(row_cap, |term, df, idf, max_weight, blocks| {
            out.push((PyString::new(py, term), df, idf, max_weight, PyBytes::new(py, blocks)));
        });
        visited.then_some(out)
    }

    fn next_df_rows<'py>(&mut self, py: Python<'py>, epoch: i64, row_cap: usize) -> Option<Vec<SummaryDbRow<'py>>> {
        let drained = self.sealed(py);
        let mut out = Vec::new();
        let visited = drained.visit_next_df(row_cap, |term, df, idf, max_weight, blocks| {
            out.push((epoch, PyString::new(py, term), df, idf, max_weight, PyBytes::new(py, blocks)));
        });
        visited.then_some(out)
    }

    fn next_batch<'py>(&mut self, py: Python<'py>, row_cap: usize) -> Option<Vec<BlockTuple<'py>>> {
        let drained = self.sealed(py);
        let mut out = Vec::new();
        let visited = drained.visit_next_blocks(row_cap, |term, block_no, doc_count, hdr, ids, tfs, dls| {
            let doc_ids = PyBytes::new_with(py, hdr.len() + ids.len(), |buf| {
                buf[..hdr.len()].copy_from_slice(hdr);
                buf[hdr.len()..].copy_from_slice(ids);
                Ok(())
            })
            .expect("bytes allocation");
            out.push((
                PyString::new(py, term),
                block_no,
                doc_count,
                doc_ids,
                PyBytes::new(py, tfs),
                PyBytes::new(py, dls),
            ));
        });
        visited.then_some(out)
    }

    fn next_block_rows<'py>(&mut self, py: Python<'py>, epoch: i64, row_cap: usize) -> Option<Vec<BlockDbRow<'py>>> {
        let drained = self.sealed(py);
        let mut out = Vec::new();
        let visited = drained.visit_next_blocks(row_cap, |term, block_no, doc_count, hdr, ids, tfs, dls| {
            let doc_ids = PyBytes::new_with(py, hdr.len() + ids.len(), |buf| {
                buf[..hdr.len()].copy_from_slice(hdr);
                buf[hdr.len()..].copy_from_slice(ids);
                Ok(())
            })
            .expect("bytes allocation");
            out.push((
                epoch,
                PyString::new(py, term),
                block_no,
                doc_count,
                doc_ids,
                PyBytes::new(py, tfs),
                PyBytes::new(py, dls),
            ));
        });
        visited.then_some(out)
    }
}

/// BM25 top-`k` over fetched blocks `(term index, bound, doc_ids, tfs,
/// dls)` with `idfs` by term index; `candidates` is a sorted array of
/// native-endian int64 ids the result is restricted to.
#[pyfunction]
#[pyo3(signature = (blocks, idfs, avg_dl, k, candidates=None))]
fn lexical_score(
    py: Python<'_>,
    blocks: Vec<(usize, f64, PyBackedBytes, PyBackedBytes, PyBackedBytes)>,
    idfs: Vec<f64>,
    avg_dl: f64,
    k: usize,
    candidates: Option<PyBackedBytes>,
) -> PyResult<Vec<(i64, f64)>> {
    if blocks.iter().any(|b| b.0 >= idfs.len()) {
        return Err(PyValueError::new_err("block term index outside idfs"));
    }
    let set: Option<Vec<i64>> = candidates.map(|raw| unpack_i64(&raw));
    let views: Vec<ScoreBlock> = blocks
        .iter()
        .map(|(term, bound, ids, tfs, dls)| ScoreBlock { term: *term, bound: *bound, doc_ids: ids, tfs, dls })
        .collect();
    Ok(py.detach(|| lexical::score(&views, &idfs, avg_dl, k, set.as_deref())))
}

/// A term's summary blob decoded to packed native-endian arrays: the
/// blocks' first ids as int64 and their maximum weights as f64.
#[pyfunction]
fn decode_summary<'py>(py: Python<'py>, blob: PyBackedBytes) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
    let (firsts, maxes) =
        py.detach(|| lexical::decode_summary(&blob)).map_err(|err| PyValueError::new_err(err.to_string()))?;
    Ok((packed_i64(py, &firsts), packed_f64(py, &maxes)))
}

/// Per-query block selection over packed native-endian arrays: every
/// term's summary as its `(first_ids, max_weights)` int64/f64 bytes, the
/// sorted round-one `candidates` (int64) with their `scores` (f64), and
/// the current k-th score `theta`. The arrays are viewed in place when
/// their bytes are aligned (always, for `bytes` objects) and copied
/// otherwise; the answer is one block list per summary, in input order
/// (`select_blocks` in the crate).
#[pyfunction]
fn select_blocks(
    py: Python<'_>,
    summaries: Vec<(PyBackedBytes, PyBackedBytes)>,
    candidates: PyBackedBytes,
    scores: PyBackedBytes,
    theta: f64,
) -> Vec<Vec<usize>> {
    let views: Vec<(Cow<'_, [i64]>, Cow<'_, [f64]>)> =
        summaries.iter().map(|(firsts, maxes)| (view_i64(firsts), view_f64(maxes))).collect();
    let ids = view_i64(&candidates);
    let weights = view_f64(&scores);
    py.detach(|| {
        let borrowed: Vec<(&[i64], &[f64])> = views.iter().map(|(f, m)| (f.as_ref(), m.as_ref())).collect();
        lexical::select_blocks(&borrowed, &ids, &weights, theta)
    })
}

/// Cosine top-`k` over one fetched page: `query` as packed little-endian
/// float32, `ids` as packed native-endian int64, and `vectors` the rows
/// (little-endian float32, `query`'s width) concatenated in id order;
/// back, `(id, score)` by `score DESC, id ASC`. A torn buffer, an empty
/// query, or a page whose byte length disagrees with `ids` and `query`
/// is a `ValueError`.
#[pyfunction]
fn vector_topk(
    py: Python<'_>,
    query: PyBackedBytes,
    ids: PyBackedBytes,
    vectors: PyBackedBytes,
    k: usize,
) -> PyResult<Vec<(i64, f32)>> {
    if query.len() % 4 != 0 {
        return Err(PyValueError::new_err("query bytes are not whole float32 components"));
    }
    if ids.len() % 8 != 0 {
        return Err(PyValueError::new_err("id bytes are not whole int64 values"));
    }
    let components: Vec<f32> = query.chunks_exact(4).map(|c| f32::from_le_bytes(c.try_into().expect("4 bytes"))).collect();
    let rows = view_i64(&ids);
    py.detach(|| cosine_topk(&components, &rows, &vectors, k)).map_err(|err| PyValueError::new_err(err.to_string()))
}

/// The centrality prior per node as packed float64: `sources`, `targets`
/// and `parents` are packed int64 node indices (`parents` holds `-1` at
/// a root), `files` one byte per node, `measure` one of `in_degree`,
/// `pagerank` or `katz` with its parameters. A malformed graph or tree,
/// or a parameter out of range, is a `ValueError`.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn centrality_prior<'py>(
    py: Python<'py>,
    node_count: usize,
    sources: PyBackedBytes,
    targets: PyBackedBytes,
    parents: PyBackedBytes,
    files: PyBackedBytes,
    measure: &str,
    damping: f64,
    alpha: f64,
    iterations: u32,
    gamma: f64,
) -> PyResult<Bound<'py, PyBytes>> {
    for (name, raw) in [("sources", &sources), ("targets", &targets), ("parents", &parents)] {
        if raw.len() % 8 != 0 {
            return Err(PyValueError::new_err(format!("{name} bytes are not whole int64 values")));
        }
    }
    let measure = match measure {
        "in_degree" => Measure::InDegree,
        "pagerank" => Measure::PageRank { damping, iterations },
        "katz" => Measure::Katz { alpha, iterations },
        other => return Err(PyValueError::new_err(format!("unknown measure {other:?}"))),
    };
    let (sources, targets, parents) = (view_i64(&sources), view_i64(&targets), view_i64(&parents));
    let flags: Vec<bool> = files.iter().map(|&flag| flag != 0).collect();
    let values = py
        .detach(|| prior(node_count, &sources, &targets, &parents, &flags, measure, gamma))
        .map_err(|err| PyValueError::new_err(err.to_string()))?;
    Ok(packed_f64(py, &values))
}

/// Packed int64 bytes as a slice: a view when aligned, a copy otherwise.
fn view_i64(raw: &[u8]) -> Cow<'_, [i64]> {
    // SAFETY: every bit pattern is a valid i64; `align_to` only yields the
    // aligned middle, and the prefix/suffix check rejects a misaligned start.
    let (prefix, aligned, suffix) = unsafe { raw.align_to::<i64>() };
    if prefix.is_empty() && suffix.is_empty() { Cow::Borrowed(aligned) } else { Cow::Owned(unpack_i64(raw)) }
}

/// Packed f64 bytes as a slice: a view when aligned, a copy otherwise.
fn view_f64(raw: &[u8]) -> Cow<'_, [f64]> {
    // SAFETY: as `view_i64` — every bit pattern is a valid f64.
    let (prefix, aligned, suffix) = unsafe { raw.align_to::<f64>() };
    if prefix.is_empty() && suffix.is_empty() { Cow::Borrowed(aligned) } else { Cow::Owned(unpack_f64(raw)) }
}

fn packed_i64<'py>(py: Python<'py>, values: &[i64]) -> Bound<'py, PyBytes> {
    PyBytes::new_with(py, values.len() * 8, |buf| {
        for (chunk, value) in buf.chunks_exact_mut(8).zip(values) {
            chunk.copy_from_slice(&value.to_ne_bytes());
        }
        Ok(())
    })
    .expect("bytes allocation")
}

fn packed_f64<'py>(py: Python<'py>, values: &[f64]) -> Bound<'py, PyBytes> {
    PyBytes::new_with(py, values.len() * 8, |buf| {
        for (chunk, value) in buf.chunks_exact_mut(8).zip(values) {
            chunk.copy_from_slice(&value.to_ne_bytes());
        }
        Ok(())
    })
    .expect("bytes allocation")
}

fn unpack_i64(raw: &[u8]) -> Vec<i64> {
    raw.chunks_exact(8).map(|c| i64::from_ne_bytes(c.try_into().expect("8 bytes"))).collect()
}

fn unpack_f64(raw: &[u8]) -> Vec<f64> {
    raw.chunks_exact(8).map(|c| f64::from_ne_bytes(c.try_into().expect("8 bytes"))).collect()
}

/// The grep candidate kernel: per AND-group, the planner's chosen posting
/// blobs rarest-first; `allow` a sorted scoped allow-list or `None`; back,
/// at most `cap` sorted survivor doc ids and the uncapped count. Decode,
/// AND, OR, allow-intersect and cap happen inside; a malformed blob is a
/// `ValueError` carrying the codec's refusal message.
#[pyfunction]
#[pyo3(signature = (groups, allow, cap))]
fn candidate_ids(
    py: Python<'_>,
    groups: Vec<Vec<PyBackedBytes>>,
    allow: Option<Vec<i64>>,
    cap: usize,
) -> PyResult<(Vec<i64>, usize)> {
    let views: Vec<Vec<&[u8]>> = groups.iter().map(|group| group.iter().map(|b| b.as_ref()).collect()).collect();
    py.detach(|| candidates(&views, allow.as_deref(), cap))
        .map_err(|err| PyValueError::new_err(err.to_string()))
}

/// Exact `(lines_added, lines_removed)` between two UTF-8 text bodies under `\n`-line
/// Myers O(ND), or `None` when the post-trim changed region exceeds the edit-distance or
/// byte cap. Runs off the GIL.
#[pyfunction]
#[pyo3(signature = (old, new, max_edit_distance=DEFAULT_MAX_EDIT_DISTANCE))]
fn line_diff_stats(
    py: Python<'_>,
    old: PyBackedStr,
    new: PyBackedStr,
    max_edit_distance: usize,
) -> Option<(usize, usize)> {
    py.detach(|| diff_stats(old.as_bytes(), new.as_bytes(), max_edit_distance))
}

/// Batched `(lines_added, lines_removed)` over `(old, new)` text pairs, running off the
/// GIL and parallelizing large batches across rayon workers.
#[pyfunction]
#[pyo3(signature = (pairs, max_edit_distance=DEFAULT_MAX_EDIT_DISTANCE))]
fn line_diff_stats_batch(
    py: Python<'_>,
    pairs: Vec<(PyBackedStr, PyBackedStr)>,
    max_edit_distance: usize,
) -> Vec<Option<(usize, usize)>> {
    let views: Vec<(&[u8], &[u8])> = pairs.iter().map(|(old, new)| (old.as_bytes(), new.as_bytes())).collect();
    py.detach(|| diff_stats_batch(&views, max_edit_distance))
}

#[pymodule(name = "_native")]
fn native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("PROTOCOL_VERSION", PROTOCOL_VERSION)?;
    m.add("GRAMMAR_HEAP_STATUS", cuts::HEAP_EXIT)?;
    m.add("DIFF_MAX_EDIT_DISTANCE", DEFAULT_MAX_EDIT_DISTANCE)?;
    m.add("DIFF_MAX_CHANGED_BYTES", DEFAULT_MAX_CHANGED_BYTES)?;
    m.add("LEXICAL_UNICODE_VERSION", lexical::UNICODE_VERSION)?;
    m.add("LEXICAL_PYTHON_VERSION", lexical::PYTHON_VERSION)?;
    m.add("SHELL_PROGRAMS", shell::programs::NAMES.to_vec())?;
    m.add("SHELL_BUILTINS", shell::machine::builtin_names().to_vec())?;
    m.add("SHELL_KEYWORDS", shell::syntax::KEYWORDS.to_vec())?;
    m.add("GRAM_FOLD_LARGEST_ORBIT", GRAM_FOLD_LARGEST_ORBIT)?;
    m.add("GRAM_MAX_CLASS_MEMBERS", MAX_CLASS_MEMBERS)?;
    m.add("GRAM_MAX_VARIANT_WIDTH", MAX_VARIANT_WIDTH)?;
    m.add("SIGNATURE_GRAM_BITS", SIGNATURE_GRAM_BITS)?;
    m.add("SIGNATURE_HASHES", SIGNATURE_HASHES)?;
    m.add("SIGNATURE_FLOOR_BITS", SIGNATURE_FLOOR_BITS)?;
    m.add("SIGNATURE_CAP_BITS", SIGNATURE_CAP_BITS)?;
    m.add("SIGNATURE_STEP_BITS", SIGNATURE_STEP_BITS)?;
    m.add("SIGNATURE_GROUP_GRAMS", SIGNATURE_GROUP_GRAMS)?;
    m.add("SHELL_BUDGETS", crate::shell_binding::default_budgets())?;
    m.add("SHELL_BUDGET_STATUS", crate::shell_binding::BUDGET_STATUS)?;
    m.add("SHELL_DEADLINE_STATUS", crate::shell_binding::DEADLINE_STATUS)?;
    m.add("SHELL_CANCELLED_STATUS", crate::shell_binding::CANCELLED_STATUS)?;
    m.add("SHELL_ENV_BYTES", crate::shell_binding::ENV_BYTES)?;
    m.add("SHELL_HOST_SET", crate::shell_binding::HOST_SET.to_vec())?;
    m.add("SHELL_UNCOUNTED_OPS", crate::shell_binding::UNCOUNTED_OPS.to_vec())?;
    m.add("SHELL_GREP_LONG_NAMES", shell::programs::grep_long_names())?;
    m.add_function(wrap_pyfunction!(distinct_gram_count, m)?)?;
    m.add_function(wrap_pyfunction!(gram_signatures, m)?)?;
    m.add_function(wrap_pyfunction!(signature_tests_of, m)?)?;
    m.add_function(wrap_pyfunction!(gram_fold, m)?)?;
    m.add_function(wrap_pyfunction!(gram_fold_digest, m)?)?;
    m.add_function(wrap_pyfunction!(gram_fold_entries, m)?)?;
    m.add_function(wrap_pyfunction!(supported_grammars, m)?)?;
    m.add_function(wrap_pyfunction!(shell_manual, m)?)?;
    m.add_function(wrap_pyfunction!(shell_version, m)?)?;
    m.add_function(wrap_pyfunction!(shell_parse_options, m)?)?;
    m.add_function(wrap_pyfunction!(shell_parse_grep, m)?)?;
    m.add_function(wrap_pyfunction!(shell_parse_find, m)?)?;
    m.add_function(wrap_pyfunction!(grammar_worker, m)?)?;
    m.add_function(wrap_pyfunction!(cut_spans, m)?)?;
    m.add_function(wrap_pyfunction!(cut_references, m)?)?;
    m.add_function(wrap_pyfunction!(cut_imports, m)?)?;
    m.add_function(wrap_pyfunction!(tokenize, m)?)?;
    m.add_function(wrap_pyfunction!(overlay_postings, m)?)?;
    m.add_function(wrap_pyfunction!(chunk_words, m)?)?;
    m.add_function(wrap_pyfunction!(overlay_words, m)?)?;
    m.add_function(wrap_pyfunction!(lexical_char_classes, m)?)?;
    m.add_function(wrap_pyfunction!(lexical_casefolds, m)?)?;
    m.add_function(wrap_pyfunction!(lexical_score, m)?)?;
    m.add_function(wrap_pyfunction!(candidate_ids, m)?)?;
    m.add_function(wrap_pyfunction!(decode_summary, m)?)?;
    m.add_function(wrap_pyfunction!(select_blocks, m)?)?;
    m.add_function(wrap_pyfunction!(vector_topk, m)?)?;
    m.add_function(wrap_pyfunction!(centrality_prior, m)?)?;
    m.add_function(wrap_pyfunction!(glob_set, m)?)?;
    m.add_function(wrap_pyfunction!(hash_embedding, m)?)?;
    m.add_function(wrap_pyfunction!(hash_embedding_batch, m)?)?;
    m.add_function(wrap_pyfunction!(line_diff_stats, m)?)?;
    m.add_function(wrap_pyfunction!(line_diff_stats_batch, m)?)?;
    m.add_class::<PostingsBuilder>()?;
    m.add_class::<LexicalBuilder>()?;
    m.add_class::<ContentMatcher>()?;
    m.add_class::<SignatureFilter>()?;
    m.add_class::<GlobProgram>()?;
    m.add_class::<GlobSet>()?;
    m.add_class::<crate::shell_binding::ShellMachine>()?;
    Ok(())
}
