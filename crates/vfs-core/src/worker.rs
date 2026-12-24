//! The grammar worker: the one place a parse of supplied text runs, in a process that may die.
//!
//! A grammar's scanner and the parser's core are C code that reads text a
//! caller wrote. A fault of theirs ends the process it happens in, so vfs
//! runs every parse in a child that holds nothing. [`serve`] is that child's
//! whole life: it says hello, then reads one request and writes one answer,
//! in turn, until its host closes the pipe or dies.
//!
//! Every frame is a length in four bytes, little-endian, and that many bytes.
//!
//! - The hello: the protocol number and the process id, four bytes each.
//! - A request: one byte for the operation, the chunk size, the count of
//!   parts, and for each part a byte for the length of its grammar's name,
//!   the name, the length of its text in four bytes, and the text.
//! - An answer: the form `cuts.rs` holds, places and no text.
//!
//! Three bounds are kept here. The live heap of the parser is counted in
//! tree-sitter's allocator, and past its cap the process ends with
//! [`HEAP_EXIT`]. The lexer's reads are counted for the whole request, in
//! blocks of 1 KB, and past their cap the parse stops and the worker lives.
//! The stack of the parsing thread has a stated size, since a main thread's
//! differs by platform. A step that never comes back to the parser is seen
//! by none of them, and the host's deadline ends the process.
//!
//! The body is parsed on a thread of its own while the first thread waits on
//! stdin. So a host's write always ends, and the end of the pipe, which a
//! host that dies leaves behind, ends the process in the middle of a parse.

use std::alloc::{Layout, alloc, dealloc, realloc};
use std::cell::Cell;
use std::ffi::c_void;
use std::io::{Read, Write, stdin, stdout};
use std::ops::ControlFlow;
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};
use std::sync::mpsc::channel;

use tree_sitter::{ParseOptions, ParseState, Parser, Tree};

use crate::chunk::spans;
use crate::cuts::{Place, ROWS, STOPPED, blank, write_imports, write_places, write_unknown};
use crate::imports::{PythonImportParser, python_imports};
use crate::links::{RefParser, markdown_refs};

/// The status a worker ends with when the parser's live heap passes its cap.
pub const HEAP_EXIT: i32 = 77;

/// The status a worker ends with when it cannot go on, a request it cannot read among the causes.
const BROKEN_EXIT: i32 = 70;

/// The bytes of one read of the lexer, before the end of the character that stands there.
const READ_BYTES: usize = 1024;

/// What a worker may spend, as its host's command line states it.
#[derive(Debug, Clone, Copy)]
pub struct Bounds {
    /// The parsing thread's stack, in bytes.
    pub stack: usize,
    /// The parser's live heap, in bytes.
    pub heap: usize,
    /// The lexer's reads in one request.
    pub reads: usize,
}

// ---------------------------------------------------------------------------
// The loop
// ---------------------------------------------------------------------------

/// Serve parses over stdin and stdout until the host closes the pipe or dies. Never returns.
pub fn serve(protocol: u32, bounds: Bounds) -> ! {
    HEAP_CAP.store(bounds.heap, Relaxed);
    // SAFETY: the four functions are one allocator, and nothing of tree-sitter's has been allocated yet.
    unsafe {
        tree_sitter::set_allocator(Some(counted_malloc), Some(counted_calloc), Some(counted_realloc), Some(counted_free));
    }
    let (hand, requests) = channel::<Vec<u8>>();
    let parsing = std::thread::Builder::new().stack_size(bounds.stack).spawn(move || {
        let _end = EndProcess;
        let mut parsers = Parsers::default();
        let hello = [protocol.to_le_bytes(), std::process::id().to_le_bytes()].concat();
        if send(&hello).is_err() {
            return;
        }
        for request in requests {
            let Some(answer) = parsers.answer(&request, bounds.reads) else { return };
            if send(&answer).is_err() {
                return;
            }
        }
    });
    if parsing.is_ok() {
        let mut source = stdin().lock();
        while let Ok(request) = receive(&mut source) {
            if hand.send(request).is_err() {
                break;
            }
        }
        end(0);
    }
    end(BROKEN_EXIT)
}

/// Ends the process when the parsing thread leaves its loop, by a return or a panic: nobody else would answer.
struct EndProcess;

impl Drop for EndProcess {
    fn drop(&mut self) {
        end(BROKEN_EXIT)
    }
}

unsafe extern "C" {
    fn _exit(code: i32) -> !;
}

/// End the process at once, running no exit handler beside the thread that may still be parsing.
fn end(status: i32) -> ! {
    // SAFETY: `_exit` takes any status and touches no memory of ours.
    unsafe { _exit(status) }
}

fn send(frame: &[u8]) -> std::io::Result<()> {
    let mut out = stdout().lock();
    out.write_all(&(frame.len() as u32).to_le_bytes())?;
    out.write_all(frame)?;
    out.flush()
}

fn receive(source: &mut impl Read) -> std::io::Result<Vec<u8>> {
    let mut head = [0u8; 4];
    source.read_exact(&mut head)?;
    let mut frame = vec![0u8; u32::from_le_bytes(head) as usize];
    source.read_exact(&mut frame)?;
    Ok(frame)
}

// ---------------------------------------------------------------------------
// One request
// ---------------------------------------------------------------------------

/// The parsers a worker keeps from request to request, each made at its first use.
#[derive(Default)]
struct Parsers {
    chunks: Option<Parser>,
    references: Option<RefParser>,
    imports: Option<PythonImportParser>,
}

impl Parsers {
    /// The answer to one request, or `None` where it is no request.
    fn answer(&mut self, request: &[u8], reads: usize) -> Option<Vec<u8>> {
        let request = Request::read(request)?;
        let meter = Meter::new(reads);
        let mut out = vec![ROWS];
        for (grammar, body) in request.parts {
            match request.operation {
                b'c' => {
                    let parser = self.chunks.get_or_insert_with(Parser::new);
                    match spans(parser, body, grammar, request.chunk_size, &meter) {
                        Some(places) => write_places(&mut out, &widened(body, places)?),
                        None => write_unknown(&mut out),
                    }
                }
                b'r' => write_places(&mut out, &markdown_refs(self.references.get_or_insert_default(), body, &meter)),
                b'i' => write_imports(&mut out, &python_imports(self.imports.get_or_insert_default(), body, &meter)),
                _ => return None,
            }
        }
        Some(if meter.spent_out() { vec![STOPPED] } else { out })
    }
}

/// A request's fields, read off its frame.
struct Request<'a> {
    operation: u8,
    chunk_size: usize,
    parts: Vec<(&'a str, &'a [u8])>,
}

impl<'a> Request<'a> {
    fn read(mut frame: &'a [u8]) -> Option<Self> {
        let operation = *take(&mut frame, 1)?.first()?;
        let chunk_size = number(&mut frame)?;
        let count = number(&mut frame)?;
        let mut parts = Vec::new();
        for _ in 0..count {
            let named = usize::from(*take(&mut frame, 1)?.first()?);
            let grammar = std::str::from_utf8(take(&mut frame, named)?).ok()?;
            let length = number(&mut frame)?;
            parts.push((grammar, take(&mut frame, length)?));
        }
        frame.is_empty().then_some(Request { operation, chunk_size, parts })
    }
}

fn take<'a>(frame: &mut &'a [u8], count: usize) -> Option<&'a [u8]> {
    let (taken, rest) = frame.split_at_checked(count)?;
    *frame = rest;
    Some(taken)
}

fn number(frame: &mut &[u8]) -> Option<usize> {
    Some(u32::from_le_bytes(take(frame, 4)?.try_into().ok()?) as usize)
}

/// The spans of a body, made to cover its text: the first and the last are widened over what a grammar left out.
///
/// A grammar skips some text that is not white space, and one whose tree
/// ends early leaves out the rest of the file. The host refuses such an
/// answer, by the same rule of what is blank, so a sound worker never sends one.
fn widened(body: &[u8], mut places: Vec<Place>) -> Option<Vec<Place>> {
    let text = std::str::from_utf8(body).ok()?;
    places.retain(|place| place.end > place.start);
    let (Some(first), Some(last)) = (places.first().copied(), places.last().copied()) else {
        return Some(if blank(text) { places } else { vec![Place::new(0, body.len())] });
    };
    if !blank(text.get(..first.start as usize)?) {
        places.first_mut()?.start = 0;
    }
    if !blank(text.get(last.end as usize..)?) {
        places.last_mut()?.end = body.len() as u32;
    }
    Some(places)
}

// ---------------------------------------------------------------------------
// The count of reads
// ---------------------------------------------------------------------------

/// The lexer's reads of one request against their cap: the parts of a notebook share it, and a Markdown body's trees.
pub struct Meter {
    cap: usize,
    spent: Cell<usize>,
}

impl Meter {
    pub fn new(cap: usize) -> Self {
        Meter { cap, spent: Cell::new(0) }
    }

    /// Whether the request has read more than its cap, so nothing it gives is whole.
    pub fn spent_out(&self) -> bool {
        self.spent.get() > self.cap
    }
}

/// One parse, or `None` where the request's reads are spent; the parser is then ready for the next body.
pub fn parse(parser: &mut Parser, body: &[u8], meter: &Meter) -> Option<Tree> {
    if meter.spent_out() {
        return None;
    }
    let mut read = |at: usize, _| {
        meter.spent.set(meter.spent.get() + 1);
        block(body, at)
    };
    let mut progress = |_: &ParseState| if meter.spent_out() { ControlFlow::Break(()) } else { ControlFlow::Continue(()) };
    let options = ParseOptions::new().progress_callback(&mut progress);
    let tree = parser.parse_with_options(&mut read, None, Some(options));
    if tree.is_none() {
        parser.reset();
    }
    tree
}

/// The text from `at` to the end of its 1 KB block, and on to the end of a character that the block would split.
fn block(body: &[u8], at: usize) -> &[u8] {
    if at >= body.len() {
        return &[];
    }
    let mut end = ((at / READ_BYTES + 1) * READ_BYTES).min(body.len());
    while end < body.len() && body[end] & 0xC0 == 0x80 {
        end += 1;
    }
    &body[at..end]
}

// ---------------------------------------------------------------------------
// The count of the heap
// ---------------------------------------------------------------------------

/// The bytes before each block that hold its size; the C allocator's alignment.
const HEADER: usize = 16;

static LIVE: AtomicUsize = AtomicUsize::new(0);
static HEAP_CAP: AtomicUsize = AtomicUsize::new(usize::MAX);

fn grow(bytes: usize) {
    if LIVE.fetch_add(bytes, Relaxed).saturating_add(bytes) > HEAP_CAP.load(Relaxed) {
        end(HEAP_EXIT)
    }
}

/// The layout of a block of `size` bytes and its header; a size no layout holds is past any cap.
fn layout(size: usize) -> Layout {
    let whole = size.checked_add(HEADER).and_then(|whole| Layout::from_size_align(whole, HEADER).ok());
    whole.unwrap_or_else(|| end(HEAP_EXIT))
}

/// Write the size of a block at its base and give the caller's part of it.
///
/// # Safety
/// `base` is null, or a block of at least `HEADER` bytes.
unsafe fn sized(base: *mut u8, size: usize) -> *mut c_void {
    if base.is_null() {
        end(HEAP_EXIT)
    }
    // SAFETY: the block holds its header, which is aligned for a `usize`.
    unsafe {
        base.cast::<usize>().write(size);
        base.add(HEADER).cast()
    }
}

/// The base and the size of a block this allocator gave.
///
/// # Safety
/// `held` came from [`sized`] and was not freed.
unsafe fn unsized_block(held: *mut c_void) -> (*mut u8, usize) {
    // SAFETY: the header stands before every pointer that was given.
    unsafe {
        let base = held.cast::<u8>().sub(HEADER);
        (base, base.cast::<usize>().read())
    }
}

unsafe extern "C" fn counted_malloc(size: usize) -> *mut c_void {
    grow(size);
    // SAFETY: the layout is never of zero bytes, since it holds the header.
    unsafe { sized(alloc(layout(size)), size) }
}

unsafe extern "C" fn counted_calloc(count: usize, size: usize) -> *mut c_void {
    let whole = count.checked_mul(size).unwrap_or_else(|| end(HEAP_EXIT));
    // SAFETY: the block just given holds `whole` bytes.
    unsafe {
        let held = counted_malloc(whole);
        held.cast::<u8>().write_bytes(0, whole);
        held
    }
}

unsafe extern "C" fn counted_realloc(held: *mut c_void, size: usize) -> *mut c_void {
    // SAFETY: tree-sitter hands back null or a block of this allocator, with the layout it was made by.
    unsafe {
        if held.is_null() {
            return counted_malloc(size);
        }
        let (base, was) = unsized_block(held);
        LIVE.fetch_sub(was, Relaxed);
        grow(size);
        sized(realloc(base, layout(was), layout(size).size()), size)
    }
}

unsafe extern "C" fn counted_free(held: *mut c_void) {
    if held.is_null() {
        return;
    }
    // SAFETY: as in `counted_realloc`.
    unsafe {
        let (base, was) = unsized_block(held);
        LIVE.fetch_sub(was, Relaxed);
        dealloc(base, layout(was));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cuts;

    fn request(operation: u8, chunk_size: u32, parts: &[(&str, &str)]) -> Vec<u8> {
        let mut out = vec![operation];
        out.extend(chunk_size.to_le_bytes());
        out.extend((parts.len() as u32).to_le_bytes());
        for (grammar, text) in parts {
            out.push(grammar.len() as u8);
            out.extend(grammar.as_bytes());
            out.extend((text.len() as u32).to_le_bytes());
            out.extend(text.as_bytes());
        }
        out
    }

    /// Each block ends on a character, runs to its boundary, and the blocks in turn are the text.
    #[test]
    fn a_block_ends_on_a_character_from_every_offset() {
        let text = "aé漢🎉".repeat(400);
        let body = text.as_bytes();
        for (at, _) in text.char_indices() {
            let read = block(body, at);
            assert!(std::str::from_utf8(read).is_ok_and(|read| !read.is_empty()));
            let end = at + read.len();
            assert!(end == body.len() || (end / READ_BYTES > at / READ_BYTES && end % READ_BYTES < 4), "{at}..{end}");
        }
        assert!(block(body, body.len()).is_empty() && block(body, body.len() + 9).is_empty());
    }

    #[test]
    fn reads_in_blocks_give_the_tree_of_the_whole_text() {
        let body = "def f(x):\n    return 'é漢🎉'\n\n\n".repeat(400);
        let mut parser = Parser::new();
        parser.set_language(&tree_sitter_python::LANGUAGE.into()).expect("loads");
        let whole = parser.parse(&body, None).expect("parses").root_node().to_sexp();
        let meter = Meter::new(usize::MAX);
        assert_eq!(parse(&mut parser, body.as_bytes(), &meter).expect("parses").root_node().to_sexp(), whole);
        assert!(meter.spent.get() >= body.len() / READ_BYTES);
    }

    #[test]
    fn a_request_past_its_reads_stops_and_the_next_one_is_whole() {
        let body = "x = 1\n".repeat(4_000);
        let asked = request(b'c', 64, &[("python", &body)]);
        let mut parsers = Parsers::default();
        assert_eq!(parsers.answer(&asked, 3), Some(vec![STOPPED]));
        let after = parsers.answer(&asked, usize::MAX);
        assert_eq!(after, Parsers::default().answer(&asked, usize::MAX));
        assert!(after.is_some_and(|answer| answer[0] == ROWS && answer.len() > 100));
    }

    /// The parts share one count: each alone stays under a cap that both together pass.
    #[test]
    fn the_parts_of_a_request_share_its_reads() {
        let body = "x = 1\n".repeat(400);
        let alone = request(b'c', 64, &[("python", &body)]);
        let both = request(b'c', 64, &[("python", &body), ("python", &body)]);
        let cap = (1..).find(|cap| Parsers::default().answer(&alone, *cap).is_some_and(|a| a[0] == ROWS)).expect("a cap");
        assert_eq!(Parsers::default().answer(&both, cap), Some(vec![STOPPED]));
    }

    #[test]
    fn every_operation_answers_each_part() {
        let mut parsers = Parsers::default();
        let chunks = parsers.answer(&request(b'c', 9, &[("no-such", "x"), ("json", "[1]")]), 999).expect("answers");
        let parts = cuts::spans(&[b"x", b"[1]"], &chunks, 9).expect("sound");
        assert!(parts[0].is_none() && parts[1].is_some());
        let links = parsers.answer(&request(b'r', 9, &[("", "[a](b.md)")]), 999).expect("answers");
        assert_eq!(cuts::references(b"[a](b.md)", &links).expect("sound").rows, [("b.md", 0)]);
        let imports = parsers.answer(&request(b'i', 9, &[("", "import a.b\n")]), 999).expect("answers");
        assert_eq!(cuts::imports(b"import a.b\n", &imports).expect("sound")[0].modules, ["a.b"]);
    }

    #[test]
    fn a_frame_that_is_no_request_is_refused() {
        let sound = request(b'c', 9, &[("json", "[1]")]);
        let mut parsers = Parsers::default();
        assert!(parsers.answer(&sound, 999).is_some());
        assert!(parsers.answer(&sound[..sound.len() - 1], 999).is_none());
        assert!(parsers.answer(&[sound.as_slice(), b"x"].concat(), 999).is_none());
        assert!(parsers.answer(&request(b'z', 9, &[("json", "[1]")]), 999).is_none());
        assert!(parsers.answer(&[], 999).is_none());
    }

    #[test]
    fn spans_are_widened_over_text_and_never_over_blanks() {
        let place = |start, end| Place { start, end };
        let wide = |body: &str, places: &[Place]| widened(body.as_bytes(), places.to_vec()).expect("text");
        assert_eq!(wide("%b\nc\nd", &[place(3, 4)]), [place(0, 6)]);
        assert_eq!(wide("\n b c \n", &[place(2, 3), place(3, 5)]), [place(2, 3), place(3, 5)]);
        assert_eq!(wide("b c", &[place(1, 1)]), [place(0, 3)]);
        assert_eq!(wide("\u{feff} \n", &[]), []);
    }

    #[test]
    fn the_counted_allocator_keeps_what_a_block_holds_and_gives_the_count_back() {
        // SAFETY: every pointer is one the allocator just gave.
        unsafe {
            let zeroed = counted_calloc(3, 8).cast::<u8>();
            assert!((0..24).all(|at| zeroed.add(at).read() == 0));
            zeroed.write(7);
            let grown = counted_realloc(zeroed.cast(), 4096).cast::<u8>();
            assert_eq!((grown.read(), grown as usize % HEADER), (7, 0));
            let fresh = counted_realloc(std::ptr::null_mut(), 0);
            assert!(LIVE.load(Relaxed) >= 4096);
            counted_free(fresh);
            counted_free(grown.cast());
            counted_free(std::ptr::null_mut());
        }
        assert_eq!(LIVE.load(Relaxed), 0);
    }
}
