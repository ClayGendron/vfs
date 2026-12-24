//! Prototype: one bounded parse. Allocator counts per thread; a Meter spans every parse of one body. Every grammar here has the reads of `markdown`.
use std::{alloc::{alloc, alloc_zeroed, dealloc, realloc, handle_alloc_error, Layout}, cell::Cell, ffi::c_void, ops::ControlFlow, sync::Once};
use tree_sitter::{ParseOptions, ParseState, Parser, Tree};
const HEADER: usize = 16;
thread_local! { static LIVE: Cell<i64> = const { Cell::new(0) }; }
fn charge(n: i64) { let _ = LIVE.try_with(|l| l.set(l.get() + n)); }
fn layout(size: usize) -> Layout { Layout::from_size_align(size + HEADER, HEADER).expect("fits") }
unsafe fn sized(p: *mut u8, size: usize) -> *mut c_void { if p.is_null() { handle_alloc_error(layout(size)) } charge(size as i64); unsafe { p.cast::<usize>().write(size); p.add(HEADER).cast() } }
unsafe extern "C" fn c_malloc(size: usize) -> *mut c_void { unsafe { sized(alloc(layout(size)), size) } }
unsafe extern "C" fn c_calloc(n: usize, size: usize) -> *mut c_void { let t = n.checked_mul(size).expect("fits"); unsafe { sized(alloc_zeroed(layout(t)), t) } }
unsafe extern "C" fn c_realloc(b: *mut c_void, size: usize) -> *mut c_void { if b.is_null() { return unsafe { c_malloc(size) } } unsafe { let s = b.cast::<u8>().sub(HEADER); let old = s.cast::<usize>().read(); charge(-(old as i64)); sized(realloc(s, layout(old), size + HEADER), size) } }
unsafe extern "C" fn c_free(b: *mut c_void) { if !b.is_null() { unsafe { let s = b.cast::<u8>().sub(HEADER); let old = s.cast::<usize>().read(); charge(-(old as i64)); dealloc(s, layout(old)) } } }
static HOOK: Once = Once::new();
pub fn parser() -> Parser { HOOK.call_once(|| unsafe { tree_sitter::set_allocator(Some(c_malloc), Some(c_calloc), Some(c_realloc), Some(c_free)) }); Parser::new() }
#[derive(Default, Debug, Clone, Copy)]
pub struct Meter { pub calls: u64, pub bad: u64, pub reads: u64, pub state: u64, pub rec: u64, pub live0: i64, pub size: u64, pub over: Option<&'static str>, pub peak: i64 }
impl Meter { pub fn new(size: usize) -> Self { Meter { size: size as u64 / 1024, live0: LIVE.get(), ..Default::default() } } }
pub fn parse(parser: &mut Parser, body: &[u8], m: &mut Meter) -> Option<Tree> {
    if m.over.is_some() { return None }
    let kb = m.size; let lim = |f: u64, r: u64, c: u64| (f + r * kb).min(c);
    let (lc, lb, lr, ls, lre) = (lim(256, 192, 65536), 4096, lim(1024, 192, 65536), lim(262144, 81920, 48 << 20), lim(1024, 288, 16384));
    let reads = Cell::new(m.reads); let (st0, re0) = (m.state, m.rec); let live0 = m.live0; let mut over = None; let (mut calls, mut bad, mut st, mut re, mut peak) = (m.calls, m.bad, 0, 0, m.peak);
    let tree = { let mut progress = |s: &ParseState| { calls += 1; bad += u64::from(s.has_error()); st = s.scanner_byte_count(); re = u64::from(s.recovery_count()); let live = LIVE.get() - live0; peak = peak.max(live);
        over = if calls > lc { Some("calls") } else if bad > lb { Some("bad") } else if reads.get() > lr { Some("reads") } else if st0 + st > ls { Some("state") } else if re0 + re > lre { Some("rec") } else if live > 256 << 20 { Some("heap") } else { None };
        if over.is_some() { ControlFlow::Break(()) } else { ControlFlow::Continue(()) } };
      let mut read = |o: usize, _| -> &[u8] { reads.set(reads.get() + 1); if reads.get() > lr { return &[] } let mut e = body.len().min((o / 1024 + 1) * 1024); while e < body.len() && body[e] & 0xC0 == 0x80 { e += 1 } body.get(o..e).unwrap_or_default() };
      parser.parse_with_options(&mut read, None, Some(ParseOptions::new().progress_callback(&mut progress))) };
    if over.is_none() && reads.get() > lr { over = Some("reads") }
    if over.is_none() && tree.is_none() { over = Some("length") }
    *m = Meter { calls, bad, reads: reads.get(), state: st0 + st, rec: re0 + re, over, peak, ..*m };
    if over.is_some() { parser.reset(); return None } tree
}
