//! The host's half of a word search. It works out which bytes of the store can matter, asks for them, and scores in whole numbers.
//! Everything crosses to the calling language as pointers to bytes that this side owns, or that the caller owns for the length of one call.
pub mod build;
pub mod codec;
pub mod search;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::slice::from_raw_parts;

unsafe fn bytes<'a>(p: *const u8, n: usize) -> &'a [u8] { if n == 0 { &[] } else { from_raw_parts(p, n) } }
fn split(b: &[u8]) -> Vec<Vec<u8>> { if b.is_empty() { vec![] } else { b.split(|&x| x == 0).map(|x| x.to_vec()).collect() } }
fn safe<T>(bad: T, f: impl FnOnce() -> T) -> T { catch_unwind(AssertUnwindSafe(f)).unwrap_or(bad) }

/// `flags`: 1 reads everything, 2 counts the whole index, 4 reads the tiers however few postings there are, for tests. The words and the path ranges are joined by a zero byte.
#[no_mangle]
pub unsafe extern "C" fn search_new(terms: *const u8, nt: usize, k: usize, flags: u32, lo: *const u8, nlo: usize, hi: *const u8, nhi: usize) -> *mut search::Search {
    let terms = split(bytes(terms, nt)).into_iter().map(|t| String::from_utf8(t).unwrap()).collect();
    Box::into_raw(Box::new(search::Search::new(terms, k, flags, split(bytes(lo, nlo)), split(bytes(hi, nhi)))))
}
/// Gives a search one fixed budget; see `search::Spend`. Called before the first question is sent.
#[no_mangle]
pub unsafe extern "C" fn search_spend(s: *mut search::Search, postings: u64, keep: usize, scored: usize, exact: u64, slices: u64) { (*s).follow(search::Spend { postings, keep, scored, exact, slices }) }
/// How many postings a search without a budget must have to visit before it reads the tiers.
#[no_mangle]
pub unsafe extern "C" fn search_tiers_above(s: *mut search::Search, n: u64) { (*s).tiers_above(n) }
/// 1 when every posting was counted, 0 when the budget was spent.
#[no_mangle]
pub unsafe extern "C" fn search_exact(s: *mut search::Search) -> u32 { (*s).exact as u32 }
/// 0 when the answer is ready, 1 for the opening question, 2 and 3 for a read of the store, 4 for how many of some texts hold each word, 5 for every count of every word in some texts, 9 when the kernel failed.
#[no_mangle]
pub unsafe extern "C" fn search_asking(s: *mut search::Search) -> u32 { (*s).asking() }
#[no_mangle]
pub unsafe extern "C" fn search_param(s: *mut search::Search, i: usize, n: *mut usize) -> *const u8 { let s = &*s; let p = &s.params[i]; *n = p.len(); p.as_ptr() }
#[no_mangle]
pub unsafe extern "C" fn search_feed(s: *mut search::Search, column: usize, p: *const u8, n: usize) -> u32 { safe(9, || { (*s).feed(column, bytes(p, n)); 0 }) }
#[no_mangle]
pub unsafe extern "C" fn search_end(s: *mut search::Search) -> u32 { safe(9, || { (*s).end(); 0 }) }
#[no_mangle]
pub unsafe extern "C" fn search_out(s: *mut search::Search, n: *mut usize) -> *const u8 { let s = &*s; *n = s.out.len(); s.out.as_ptr() }
#[no_mangle]
pub unsafe extern "C" fn search_notes(s: *mut search::Search, n: *mut usize) -> *const u8 { let s = &*s; *n = s.notes.len(); s.notes.as_ptr() }
#[no_mangle]
pub unsafe extern "C" fn search_free(s: *mut search::Search) { drop(Box::from_raw(s)) }

#[no_mangle]
pub unsafe extern "C" fn build_new(avg: f64, tiers_from: usize, segs: *const u32, n: usize) -> *mut build::Build { Box::into_raw(Box::new(build::Build::new(avg, tiers_from, from_raw_parts(segs, n)))) }
#[no_mangle]
pub unsafe extern "C" fn build_resume(b: *mut build::Build, info: *const u8, n: usize, page: u32, grids: *const u32, m: usize) -> u32 { safe(9, || { (*b).resume(bytes(info, n), page, from_raw_parts(grids, m)); 0 }) }
#[no_mangle]
pub unsafe extern "C" fn build_feed(b: *mut build::Build, what: u32, p: *const u8, n: usize) -> u32 { safe(9, || { (*b).feed(what, bytes(p, n)); 0 }) }
#[no_mangle]
pub unsafe extern "C" fn build_end(b: *mut build::Build, what: u32) -> u32 { safe(9, || { (*b).end(what); 0 }) }
/// Rows ready to be written: 0 the store, 1 the words, 2 the folders. `clear` is called once they are taken.
#[no_mangle]
pub unsafe extern "C" fn build_rows(b: *mut build::Build, which: u32, n: *mut usize) -> *const u8 { let o = match which { 0 => &(*b).store, 1 => &(*b).words, _ => &(*b).folders }; *n = o.buf.len(); o.buf.as_ptr() }
#[no_mangle]
pub unsafe extern "C" fn build_clear(b: *mut build::Build, which: u32) { match which { 0 => (*b).store.buf.clear(), 1 => (*b).words.buf.clear(), _ => (*b).folders.buf.clear() } }
#[no_mangle]
pub unsafe extern "C" fn build_finish(b: *mut build::Build, n: *mut usize) -> *const u8 { let m = Box::leak((*b).finish().into_boxed_slice()); *n = m.len(); m.as_ptr() }
#[no_mangle]
pub unsafe extern "C" fn build_free(b: *mut build::Build) { drop(Box::from_raw(b)) }
