//! SPIKE. One worker of the grammar pool: a loop over stdin and stdout that parses one body at a time.
//!
//! Frames are a little-endian `u32` length and that many bytes. The first frame out is the protocol
//! number. A request is an operation byte, the chunk size, the grammar's name and the body; an answer is
//! a status byte and its rows. The body is parsed on a thread of its own with a stated stack, while the
//! calling thread waits on stdin, so the host's death ends the process in the middle of a parse.

use std::alloc::{Layout, alloc, dealloc, realloc};
use std::cell::Cell;
use std::ffi::c_void;
use std::io::{Read, Write, stdin, stdout};
use std::ops::ControlFlow;
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};
use std::sync::mpsc::channel;

use tree_sitter::{ParseOptions, Parser, Tree};

use crate::chunk::split_batch_with;
use crate::imports::{PythonImportParser, python_imports};
use crate::links::{RefParser, markdown_refs};

/// The status a worker ends with when the live heap of the core passes its cap.
pub const HEAP_EXIT: i32 = 77;
const HEADER: usize = 16;
const READ: usize = 1024;

const ROWS: u8 = 0;
const DECLINED: u8 = 1;
const READS: u8 = 2;

static LIVE: AtomicUsize = AtomicUsize::new(0);
static PEAK: AtomicUsize = AtomicUsize::new(0);
static HEAP_CAP: AtomicUsize = AtomicUsize::new(usize::MAX);
static READS_CAP: AtomicUsize = AtomicUsize::new(0);
thread_local! {
    static SPENT: Cell<usize> = const { Cell::new(0) };
    static CALLBACKS: Cell<usize> = const { Cell::new(0) };
}

unsafe extern "C" {
    fn _exit(code: i32) -> !;
}

fn grow(bytes: usize) {
    let live = LIVE.fetch_add(bytes, Relaxed) + bytes;
    PEAK.fetch_max(live, Relaxed);
    if live > HEAP_CAP.load(Relaxed) {
        unsafe { _exit(HEAP_EXIT) }
    }
}

fn layout(size: usize) -> Layout {
    Layout::from_size_align(size + HEADER, HEADER).expect("a layout")
}

unsafe extern "C" fn counted_malloc(size: usize) -> *mut c_void {
    unsafe {
        grow(size);
        let base = alloc(layout(size));
        base.cast::<usize>().write(size);
        base.add(HEADER).cast()
    }
}

unsafe extern "C" fn counted_calloc(count: usize, size: usize) -> *mut c_void {
    unsafe {
        let whole = count * size;
        let out = counted_malloc(whole);
        out.cast::<u8>().write_bytes(0, whole);
        out
    }
}

unsafe extern "C" fn counted_realloc(old: *mut c_void, size: usize) -> *mut c_void {
    unsafe {
        if old.is_null() {
            return counted_malloc(size);
        }
        let base = old.cast::<u8>().sub(HEADER);
        let was = base.cast::<usize>().read();
        LIVE.fetch_sub(was, Relaxed);
        grow(size);
        let base = realloc(base, layout(was), size + HEADER);
        base.cast::<usize>().write(size);
        base.add(HEADER).cast()
    }
}

unsafe extern "C" fn counted_free(old: *mut c_void) {
    unsafe {
        if old.is_null() {
            return;
        }
        let base = old.cast::<u8>().sub(HEADER);
        let was = base.cast::<usize>().read();
        LIVE.fetch_sub(was, Relaxed);
        dealloc(base, layout(was));
    }
}

/// One parse, its reads counted in blocks of 1 KB that end on a character, when a cap is set.
pub fn parse(parser: &mut Parser, body: &[u8]) -> Option<Tree> {
    let cap = READS_CAP.load(Relaxed);
    if cap == 0 {
        return parser.parse(body, None);
    }
    let mut read = |at: usize, _| {
        SPENT.with(|spent| spent.set(spent.get() + 1));
        if at >= body.len() {
            return &body[..0];
        }
        let mut end = ((at / READ + 1) * READ).min(body.len());
        while end < body.len() && body[end] & 0xC0 == 0x80 {
            end += 1;
        }
        &body[at..end]
    };
    let mut progress = |_: &tree_sitter::ParseState| {
        CALLBACKS.with(|calls| calls.set(calls.get() + 1));
        if SPENT.with(Cell::get) > cap { ControlFlow::Break(()) } else { ControlFlow::Continue(()) }
    };
    let options = ParseOptions::new().progress_callback(&mut progress);
    let tree = parser.parse_with_options(&mut read, None, Some(options));
    if tree.is_none() {
        parser.reset();
    }
    tree
}

fn text(out: &mut Vec<u8>, value: &str) {
    out.extend((value.len() as u32).to_le_bytes());
    out.extend(value.as_bytes());
}

fn answer(request: &[u8], parser: &mut Parser, refs: &mut Option<RefParser>, imports: &mut Option<PythonImportParser>) -> Vec<u8> {
    SPENT.with(|spent| spent.set(0));
    CALLBACKS.with(|calls| calls.set(0));
    PEAK.store(LIVE.load(Relaxed), Relaxed);
    let size = u32::from_le_bytes(request[1..5].try_into().expect("four bytes")) as usize;
    let named = 6 + request[5] as usize;
    let grammar = std::str::from_utf8(&request[6..named]).unwrap_or("");
    let body = &request[named..];
    let mut out = vec![ROWS];
    match request[0] {
        b'c' => match split_batch_with(parser, body, grammar, size) {
            Some(rows) => {
                for row in rows {
                    for value in [row.start, row.end, row.line_start, row.line_end, u32::from(row.oversized)] {
                        out.extend(value.to_le_bytes());
                    }
                }
            }
            None => out[0] = DECLINED,
        },
        b'r' => {
            for found in markdown_refs(refs.get_or_insert_default(), body) {
                text(&mut out, &found.dest);
                text(&mut out, &found.context);
            }
        }
        b'i' => {
            for row in python_imports(imports.get_or_insert_default(), body) {
                text(&mut out, &row.context);
            }
        }
        // The counts of the last body, for the spike's tables.
        _ => out.extend(format!("{}", std::process::id()).as_bytes()),
    }
    let cap = READS_CAP.load(Relaxed);
    if cap > 0 && SPENT.with(Cell::get) > cap {
        return vec![READS];
    }
    out
}

fn send(frame: &[u8]) -> bool {
    let mut out = stdout().lock();
    out.write_all(&(frame.len() as u32).to_le_bytes()).and_then(|()| out.write_all(frame)).and_then(|()| out.flush()).is_ok()
}

/// Serve until the host closes stdin or dies. Never returns.
pub fn serve(protocol: u32, stack: usize, heap_cap: usize, reads_cap: usize) -> ! {
    if heap_cap > 0 {
        HEAP_CAP.store(heap_cap, Relaxed);
        unsafe { tree_sitter::set_allocator(Some(counted_malloc), Some(counted_calloc), Some(counted_realloc), Some(counted_free)) };
    }
    READS_CAP.store(reads_cap, Relaxed);
    let (hand, work) = channel::<Vec<u8>>();
    let parsing = std::thread::Builder::new().stack_size(stack).spawn(move || {
        let (mut parser, mut refs, mut imports) = (Parser::new(), None, None);
        if !send(&protocol.to_le_bytes()) {
            return;
        }
        while let Ok(request) = work.recv() {
            if !send(&answer(&request, &mut parser, &mut refs, &mut imports)) {
                unsafe { _exit(0) }
            }
        }
    });
    let mut source = stdin().lock();
    while parsing.is_ok() {
        let mut head = [0u8; 4];
        if source.read_exact(&mut head).is_err() {
            break;
        }
        let mut frame = vec![0u8; u32::from_le_bytes(head) as usize];
        if source.read_exact(&mut frame).is_err() || hand.send(frame).is_err() {
            break;
        }
    }
    unsafe { _exit(0) }
}
