//! The probe: vfs-core's own grammar registry and walk, with a counted budget and a serialize shim that can be switched on.
//!
//! `probe one GRAMMAR FILE [LIMIT..] [chunk=BYTES] [shim] [raw]` runs one parse and prints one JSON line. A limit is
//! `NAME=FLOOR,PER_KB,CAP`: `budget` (callbacks), `bad` (callbacks with every version in error), `reads` (blocks the
//! lexer asked for), `state` (bytes the scanner serialized), `memory` (live bytes of the core).
//! `probe many [LIMIT..] [shim]` reads `grammar<TAB>path` lines on stdin and prints one JSON line a file.
//! `probe reset` shows what a parser stopped by its callback does with the next document.

#[allow(dead_code)]
mod chunk {
    include!(concat!(env!("OUT_DIR"), "/chunk.rs"));

    pub fn registry(name: &str) -> Option<Language> {
        language(name)
    }

    /// The merged spans' count, and one number that differs when any cut differs.
    pub fn spans_of(root: Node<'_>, chunk_size: usize) -> (usize, u64) {
        let spans = merge_spans(&atomic_spans(root, chunk_size), chunk_size);
        let mixed = spans.iter().fold(0u64, |hash, &(start, end)| {
            (hash ^ start as u64).wrapping_mul(0x0100_0000_01b3).rotate_left(17) ^ end as u64
        });
        (spans.len(), mixed)
    }
}

use std::cell::Cell;
use std::ffi::c_void;
use std::io::BufRead;
use std::ops::ControlFlow;
use std::time::Instant;
use std::{env, fs};
use tree_sitter::{Language, ParseOptions, ParseState, Parser, ffi};

type Serialize = unsafe extern "C" fn(*mut u8, *mut u8) -> u32;

const BUFFER: usize = 1024;
const SERIALIZE_AT: usize = 208; // offsetof(TSLanguage, external_scanner.serialize), 64-bit

thread_local! {
    static ORIGINAL: Cell<Option<Serialize>> = const { Cell::new(None) };
    static OVERFLOWED: Cell<u32> = const { Cell::new(0) };
    static STATE: Cell<u64> = const { Cell::new(0) };
    static LIVE: Cell<i64> = const { Cell::new(0) };
    static PEAK: Cell<i64> = const { Cell::new(0) };
}

const HEADER: usize = 16;

/// The core's allocations, counted: the size sits in a header before each block. The scanners' own are not seen.
fn charge(bytes: i64) {
    LIVE.set(LIVE.get() + bytes);
    PEAK.set(PEAK.get().max(LIVE.get()));
}

unsafe extern "C" {
    fn malloc(size: usize) -> *mut u8;
    fn calloc(count: usize, size: usize) -> *mut u8;
    fn realloc(block: *mut u8, size: usize) -> *mut u8;
    fn free(block: *mut u8);
}

unsafe fn sized(block: *mut u8, size: usize) -> *mut c_void {
    assert!(!block.is_null(), "tree-sitter failed to allocate {size} bytes");
    charge(size as i64);
    unsafe { block.cast::<usize>().write(size) };
    unsafe { block.add(HEADER).cast() }
}

unsafe extern "C" fn counted_malloc(size: usize) -> *mut c_void {
    unsafe { sized(malloc(size + HEADER), size) }
}

unsafe extern "C" fn counted_calloc(count: usize, size: usize) -> *mut c_void {
    unsafe { sized(calloc(1, count * size + HEADER), count * size) }
}

unsafe extern "C" fn counted_realloc(block: *mut c_void, size: usize) -> *mut c_void {
    if block.is_null() {
        return unsafe { counted_malloc(size) };
    }
    unsafe {
        let start = block.cast::<u8>().sub(HEADER);
        charge(-(start.cast::<usize>().read() as i64));
        sized(realloc(start, size + HEADER), size)
    }
}

unsafe extern "C" fn counted_free(block: *mut c_void) {
    if !block.is_null() {
        unsafe {
            let start = block.cast::<u8>().sub(HEADER);
            charge(-(start.cast::<usize>().read() as i64));
            free(start);
        }
    }
}

/// Runs the scanner's own serialize into a larger buffer, and hands the parser a length it can hold.
unsafe extern "C" fn shim(payload: *mut u8, buffer: *mut u8) -> u32 {
    let original = ORIGINAL.get().expect("set before the parse");
    let mut wide = [0u8; 8 * BUFFER];
    let length = unsafe { original(payload, wide.as_mut_ptr()) };
    STATE.set(STATE.get() + u64::from(length));
    if length as usize > BUFFER {
        OVERFLOWED.set(length);
        return 0;
    }
    unsafe { std::ptr::copy_nonoverlapping(wide.as_ptr(), buffer, length as usize) };
    length
}

/// A copy of the grammar's language table whose scanner serializes through the shim. Leaked: one a grammar.
fn shimmed(language: &Language) -> (Language, Option<Serialize>) {
    let abi = language.abi_version();
    let size = match abi { 13 => 224, 14 => 232, _ => 288 };
    let raw = language.clone().into_raw().cast::<u8>();
    unsafe {
        let original = raw.add(SERIALIZE_AT).cast::<Option<Serialize>>().read();
        let mut copy = vec![0u64; 288 / 8].into_boxed_slice();
        let target = copy.as_mut_ptr().cast::<u8>();
        std::ptr::copy_nonoverlapping(raw, target, size);
        if original.is_some() {
            target.add(SERIALIZE_AT).cast::<Serialize>().write(shim);
        }
        std::mem::forget(copy);
        (Language::from_raw(target.cast::<ffi::TSLanguage>()), original)
    }
}

#[derive(Clone, Copy, Default)]
struct Setup {
    budget: Option<[u64; 3]>,
    reads: Option<[u64; 3]>,
    state: Option<[u64; 3]>,
    bad: Option<[u64; 3]>,
    memory: Option<[u64; 3]>,
    chunk: Option<usize>,
    shim: bool,
    raw: bool,
    aligned: bool,
    hard: bool,
    recover: Option<[u64; 3]>,
}

/// `FLOOR,PER_KB,CAP`: a limit that grows with the body and then stops growing.
fn triple(text: &str) -> [u64; 3] {
    let numbers: Vec<u64> = text.split(',').map(|n| n.parse().expect("number")).collect();
    numbers.try_into().expect("FLOOR,PER_KB,CAP")
}

fn hwm_kb() -> u64 {
    let status = fs::read_to_string("/proc/self/status").unwrap_or_default();
    let line = status.lines().find(|line| line.starts_with("VmHWM")).unwrap_or("0 0");
    line.split_whitespace().nth(1).and_then(|n| n.parse().ok()).unwrap_or(0)
}

fn run(parser: &mut Parser, grammar: &str, body: &[u8], setup: Setup) -> String {
    let mut language = chunk::registry(grammar).expect("registered");
    OVERFLOWED.set(0);
    STATE.set(0);
    if setup.shim {
        let (wrapped, original) = shimmed(&language);
        ORIGINAL.set(original);
        language = wrapped;
    }
    parser.set_language(&language).expect("loads");
    let scaled = |[floor, per_kb, cap]: [u64; 3]| (floor + per_kb * body.len() as u64 / 1024).min(cap);
    let (limit, read_limit) = (setup.budget.map(scaled), setup.reads.map(scaled));
    let (state_limit, bad_limit) = (setup.state.map(scaled), setup.bad.map(scaled));
    let memory_limit = setup.memory.map(scaled);
    let live = LIVE.get();
    PEAK.set(live);
    let mut bad = 0u64;
    let (mut recoveries, mut scanned) = (0u64, 0u64);
    let recover_limit = setup.recover.map(scaled);
    let reads = Cell::new(0u64);
    let _ = fs::write("/proc/self/clear_refs", "5");
    let base_kb = hwm_kb();
    let (mut calls, mut last_byte, mut errored) = (0u64, 0usize, false);
    let (start, mut last, mut gap) = (Instant::now(), Instant::now(), 0f64);
    let mut progress = |state: &ParseState| {
        calls += 1;
        last_byte = state.current_byte_offset();
        errored = state.has_error();
        bad += u64::from(errored);
        recoveries = u64::from(state.recovery_count());
        scanned = state.scanner_byte_count();
        gap = gap.max(last.elapsed().as_secs_f64());
        last = Instant::now();
        if OVERFLOWED.get() > 0 || limit.is_some_and(|limit| calls > limit)
            || read_limit.is_some_and(|limit| reads.get() > limit)
            || state_limit.is_some_and(|limit| scanned > limit)
            || recover_limit.is_some_and(|limit| recoveries > limit)
            || bad_limit.is_some_and(|limit| bad > limit)
            || memory_limit.is_some_and(|limit| LIVE.get() - live > limit as i64)
        {
            return ControlFlow::Break(());
        }
        ControlFlow::Continue(())
    };
    let tree = if setup.raw {
        parser.parse(body, None)
    } else {
        let options = ParseOptions::new().progress_callback(&mut progress);
        let mut read = |offset: usize, _| {
            reads.set(reads.get() + 1);
            if setup.hard && read_limit.is_some_and(|limit| reads.get() > limit) {
                return &[] as &[u8];
            }
            let mut end = setup.chunk.map_or(body.len(), |chunk| body.len().min((offset / chunk + 1) * chunk));
            while setup.aligned && end < body.len() && body[end] & 0xC0 == 0x80 {
                end += 1;
            }
            body.get(offset..end).unwrap_or_default()
        };
        parser.parse_with_options(&mut read, None, Some(options))
    };
    let parse_s = start.elapsed().as_secs_f64();
    let peak_kb = hwm_kb();
    let parsed = tree.is_some() && OVERFLOWED.get() == 0 && !(setup.hard && read_limit.is_some_and(|limit| reads.get() > limit));
    let ((spans, cuts), error) = tree
        .as_ref()
        .filter(|_| parsed)
        .map_or(((0, 0), false), |tree| (chunk::spans_of(tree.root_node(), 2048), tree.root_node().has_error()));
    drop(tree);
    parser.reset();
    let total_s = start.elapsed().as_secs_f64();
    format!(
        "{{\"grammar\":\"{grammar}\",\"bytes\":{},\"parsed\":{parsed},\"calls\":{calls},\"reads\":{},\"state\":{},\"bad\":{bad},\"recover\":{recoveries},\"heap\":{},\"last_byte\":{last_byte},\"errored\":{},\"overflow\":{},\"spans\":{spans},\"cuts\":{cuts},\"parse_s\":{parse_s:.4},\"total_s\":{total_s:.4},\"max_gap_s\":{gap:.4},\"base_kb\":{base_kb},\"peak_kb\":{peak_kb}}}",
        body.len(),
        reads.get(),
        scanned,
        PEAK.get() - live,
        error || errored,
        OVERFLOWED.get(),
    )
}

fn show_reset() {
    let mut parser = Parser::new();
    parser.set_language(&chunk::registry("json").expect("registered")).expect("loads");
    let (first, second) = ("[1,".repeat(2000), "{\"a\": 1}");
    for reset in [false, true] {
        let mut stop = |_: &ParseState| ControlFlow::Break(());
        let mut read = |offset: usize, _| first.as_bytes().get(offset..).unwrap_or_default();
        let stopped = parser.parse_with_options(&mut read, None, Some(ParseOptions::new().progress_callback(&mut stop)));
        assert!(stopped.is_none());
        if reset {
            parser.reset();
        }
        let tree = parser.parse(second, None).expect("parses");
        let root = tree.root_node();
        println!("reset={reset} next document of {} bytes: root ends at {}, has_error={}", second.len(), root.end_byte(), root.has_error());
        parser.reset();
    }
}

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    let mut setup = Setup::default();
    for arg in &args {
        if let Some(limit) = arg.strip_prefix("budget=") {
            setup.budget = Some(triple(limit));
        }
        if let Some(limit) = arg.strip_prefix("reads=") {
            setup.reads = Some(triple(limit));
        }
        if let Some(limit) = arg.strip_prefix("state=") {
            setup.state = Some(triple(limit));
        }
        if let Some(limit) = arg.strip_prefix("bad=") {
            setup.bad = Some(triple(limit));
        }
        if let Some(limit) = arg.strip_prefix("recover=") {
            setup.recover = Some(triple(limit));
        }
        if let Some(limit) = arg.strip_prefix("memory=") {
            setup.memory = Some(triple(limit));
        }
        if let Some(size) = arg.strip_prefix("chunk=") {
            setup.chunk = Some(size.parse().expect("number"));
        }
        setup.shim |= arg == "shim";
        setup.raw |= arg == "raw";
        setup.aligned |= arg == "aligned";
        setup.hard |= arg == "hard";
    }
    unsafe { tree_sitter::set_allocator(Some(counted_malloc), Some(counted_calloc), Some(counted_realloc), Some(counted_free)) };
    match args[0].as_str() {
        "names" => chunk::GRAMMAR_NAMES.iter().for_each(|name| println!("{name}")),
        "reset" => show_reset(),
        "one" => println!("{}", run(&mut Parser::new(), &args[1], &fs::read(&args[2]).expect("readable"), setup)),
        "many" => {
            let mut parser = Parser::new();
            for line in std::io::stdin().lock().lines() {
                let line = line.expect("utf-8");
                let (grammar, path) = line.split_once('\t').expect("grammar<TAB>path");
                let Ok(body) = fs::read(path) else { continue };
                eprintln!("{path}");
                println!("{}\t{path}", run(&mut parser, grammar, &body, setup));
            }
        }
        other => panic!("unknown mode {other}"),
    }
}
