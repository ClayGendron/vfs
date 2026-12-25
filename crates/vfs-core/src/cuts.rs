//! An answer's places, on the wire and checked against the body they were read from.
//!
//! A parse runs in a worker process, and its answer holds no text: it says
//! where each piece stands in the body, as the bytes it starts and ends at.
//! This file holds both ends of that form. The worker writes places with the
//! `write_*` functions. The host reads them with [`spans`], [`references`]
//! and [`imports`], which check every place against the host's own copy of
//! the body before a row is made from it, and answer `None` for the whole
//! answer where one fails. A worker is not believed: its memory may be
//! damaged. The check is of shape and not of truth.
//!
//! An answer is a status byte, then for each part of the request one byte
//! that says whether its grammar is known, a count of rows, and the rows.
//! Every number but those two bytes, and the byte that marks a plain
//! import, is four bytes, little-endian. Everything a caller stores is read
//! off the body here: the text, the line numbers, and the folded line a
//! reference stands on. So no line number can fall outside the body, and no
//! text can hold a character the body does not hold. This file runs no
//! grammar.

/// An answer that holds rows.
pub const ROWS: u8 = 0;

/// The status a worker ends with when the parser's live heap passes its cap.
pub const HEAP_EXIT: i32 = 77;

/// An answer whose parse stopped at its count of reads; it holds nothing more.
pub const STOPPED: u8 = 2;

/// The folded line of a reference or an import is bounded to this many characters.
pub const MAX_CONTEXT_CHARS: usize = 256;

/// Where a piece of text stands in the body: the bytes it starts and ends at.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Place {
    pub start: u32,
    pub end: u32,
}

impl Place {
    pub fn new(start: usize, end: usize) -> Self {
        Place { start: start as u32, end: end as u32 }
    }
}

/// One import statement as places: the whole statement, and each path's identifiers.
///
/// A plain `import` holds one path a clause. A `from` import holds its
/// module first, with no places where it names only dots, and then its names.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ImportPlaces {
    pub statement: Place,
    pub plain: bool,
    pub dots: u32,
    pub paths: Vec<Vec<Place>>,
}

/// One chunk span: byte offsets into the body, 1-indexed line range, and
/// whether the span is over one chunk, which the host splits again.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SpanRow {
    pub start: u32,
    pub end: u32,
    pub line_start: u32,
    pub line_end: u32,
    pub oversized: bool,
}

/// A body's references: each destination with the index of its line in `lines`, folded once each.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct References<'a> {
    pub rows: Vec<(&'a str, usize)>,
    pub lines: Vec<String>,
}

/// One import statement: module paths, imported names, dot count, folded statement.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PythonImport {
    pub modules: Vec<String>,
    pub names: Vec<String>,
    pub level: usize,
    pub context: String,
}

// ---------------------------------------------------------------------------
// The worker's end: places onto the wire
// ---------------------------------------------------------------------------

/// A part whose grammar is not known, or whose parse gave no tree.
pub fn write_unknown(out: &mut Vec<u8>) {
    head(out, false, 0);
}

/// A part's spans or destinations.
pub fn write_places(out: &mut Vec<u8>, places: &[Place]) {
    head(out, true, places.len());
    places.iter().for_each(|place| write_place(out, *place));
}

/// A part's import statements.
pub fn write_imports(out: &mut Vec<u8>, rows: &[ImportPlaces]) {
    head(out, true, rows.len());
    for row in rows {
        write_place(out, row.statement);
        out.push(u8::from(row.plain));
        write_number(out, row.dots);
        write_number(out, row.paths.len() as u32);
        for path in &row.paths {
            write_number(out, path.len() as u32);
            path.iter().for_each(|place| write_place(out, *place));
        }
    }
}

/// Whether *text* is what no chunk need hold: white space, and the byte order mark.
pub fn blank(text: &str) -> bool {
    text.chars().all(|ch| ch.is_whitespace() || ch == '\u{feff}')
}

// ---------------------------------------------------------------------------
// The host's end: rows read off the body, or nothing
// ---------------------------------------------------------------------------

/// Each part's chunk spans with their lines, `None` for a part whose grammar is not known.
///
/// The whole answer is `None` where a part's spans do not cut its body: they
/// meet end to end, hold at least one byte each, end on whole characters,
/// and leave out blank text alone. Two neighbours together are over
/// `chunk_size`, since the splitter would have joined them.
pub fn spans(bodies: &[&[u8]], answer: &[u8], chunk_size: usize) -> Option<Vec<Option<Vec<SpanRow>>>> {
    let mut wire = Wire::rows(answer)?;
    let mut parts = Vec::with_capacity(bodies.len());
    for body in bodies {
        let body = std::str::from_utf8(body).ok()?;
        parts.push(match wire.part()? {
            Some(count) => Some(cut_spans(body, &mut wire, count, chunk_size)?),
            None => None,
        });
    }
    wire.at_end().then_some(parts)
}

/// The references of a body, in order, a line that holds many folded once.
pub fn references<'a>(body: &'a [u8], answer: &[u8]) -> Option<References<'a>> {
    let body = std::str::from_utf8(body).ok()?;
    let mut wire = Wire::rows(answer)?;
    let count = wire.part()??;
    let mut found = References::default();
    let (mut behind, mut line_ends) = (0, None);
    for _ in 0..count {
        let place = wire.place()?;
        let dest = held(body, place, behind)?;
        behind = place.end;
        let start = place.start as usize;
        if line_ends.is_none_or(|end| end < start) {
            let line_starts = memchr::memrchr(b'\n', &body.as_bytes()[..start]).map_or(0, |at| at + 1);
            let end = memchr::memchr(b'\n', &body.as_bytes()[start..]).map_or(body.len(), |at| start + at);
            found.lines.push(fold_line(&body[line_starts..end]));
            line_ends = Some(end);
        }
        found.rows.push((dest, found.lines.len() - 1));
    }
    wire.at_end().then_some(found)
}

/// The import statements of a Python body, in order.
pub fn imports(body: &[u8], answer: &[u8]) -> Option<Vec<PythonImport>> {
    let body = std::str::from_utf8(body).ok()?;
    let mut wire = Wire::rows(answer)?;
    let count = wire.part()??;
    let (mut rows, mut behind) = (Vec::new(), 0);
    for _ in 0..count {
        let statement = wire.place()?;
        let context = fold_line(held(body, statement, behind)?);
        behind = statement.end;
        let plain = match wire.byte()? {
            0 => false,
            1 => true,
            _ => return None,
        };
        let dots = wire.number()?;
        let mut paths = cut_paths(body, &mut wire, statement)?;
        // Only a `from` import that names dots alone has a path with no identifier, and it is the first.
        let first = usize::from(!plain && dots > 0);
        if dots > statement.end - statement.start || (plain && dots > 0) || paths.iter().skip(first).any(String::is_empty) {
            return None;
        }
        let names = if plain { Vec::new() } else { paths.split_off(1) };
        rows.push(PythonImport { modules: paths, names, level: dots as usize, context });
    }
    wire.at_end().then_some(rows)
}

/// Collapse whitespace runs to one space, trim, and cap the character count.
///
/// Whitespace is Unicode `White_Space`, as `char::is_whitespace` reads it, so
/// the separators U+001C to U+001F are kept as written.
pub fn fold_line(line: &str) -> String {
    let mut folded = String::with_capacity(line.len().min(MAX_CONTEXT_CHARS));
    let mut kept = 0usize;
    let mut pending_space = false;
    for ch in line.chars() {
        if ch.is_whitespace() {
            pending_space = kept > 0;
            continue;
        }
        if pending_space {
            if kept == MAX_CONTEXT_CHARS {
                break;
            }
            folded.push(' ');
            kept += 1;
            pending_space = false;
        }
        if kept == MAX_CONTEXT_CHARS {
            break;
        }
        folded.push(ch);
        kept += 1;
    }
    folded
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

fn head(out: &mut Vec<u8>, known: bool, count: usize) {
    out.push(u8::from(known));
    write_number(out, count as u32);
}

fn write_number(out: &mut Vec<u8>, number: u32) {
    out.extend(number.to_le_bytes());
}

fn write_place(out: &mut Vec<u8>, place: Place) {
    write_number(out, place.start);
    write_number(out, place.end);
}

/// An answer read from its front; every read is `None` past its end.
struct Wire<'a>(&'a [u8]);

impl<'a> Wire<'a> {
    /// The parts of an answer that holds rows.
    fn rows(answer: &'a [u8]) -> Option<Self> {
        let mut wire = Wire(answer);
        (wire.byte()? == ROWS).then_some(wire)
    }

    fn byte(&mut self) -> Option<u8> {
        let (first, rest) = self.0.split_first()?;
        self.0 = rest;
        Some(*first)
    }

    fn number(&mut self) -> Option<u32> {
        let (first, rest) = self.0.split_first_chunk::<4>()?;
        self.0 = rest;
        Some(u32::from_le_bytes(*first))
    }

    fn place(&mut self) -> Option<Place> {
        Some(Place { start: self.number()?, end: self.number()? })
    }

    /// A part's head: its count of rows, or `Some(None)` where its grammar is not known.
    fn part(&mut self) -> Option<Option<u32>> {
        match (self.byte()?, self.number()?) {
            (1, count) => Some(Some(count)),
            (0, 0) => Some(None),
            _ => None,
        }
    }

    fn at_end(&self) -> bool {
        self.0.is_empty()
    }
}

/// The text at `place`, or `None` where it is empty, starts before `behind`, or does not stand in the body.
fn held(body: &str, place: Place, behind: u32) -> Option<&str> {
    if place.start < behind || place.end <= place.start {
        return None;
    }
    body.get(place.start as usize..place.end as usize)
}

fn cut_spans(body: &str, wire: &mut Wire<'_>, count: u32, chunk_size: usize) -> Option<Vec<SpanRow>> {
    let mut rows: Vec<SpanRow> = Vec::new();
    for _ in 0..count {
        let place = wire.place()?;
        let (from, line_start) = match rows.last() {
            Some(last) if (place.end as usize).saturating_sub(last.start as usize) <= chunk_size => return None,
            Some(last) => (last.end, last.line_end + u32::from(body.as_bytes()[last.end as usize - 1] == b'\n')),
            None => {
                let before = body.get(..place.start as usize)?;
                blank(before).then_some((place.start, 1 + newlines(before)))?
            }
        };
        let text = held(body, place, from)?;
        if place.start != from {
            return None;
        }
        let line_end = line_start + newlines(text) - u32::from(text.ends_with('\n'));
        rows.push(SpanRow { start: place.start, end: place.end, line_start, line_end, oversized: text.len() > chunk_size });
    }
    let covered = rows.last().map_or(0, |last| last.end as usize);
    blank(&body[covered..]).then_some(rows)
}

/// A statement's paths, each its identifiers joined by dots; the first is there, and all stand in order in it.
fn cut_paths(body: &str, wire: &mut Wire<'_>, statement: Place) -> Option<Vec<String>> {
    let count = wire.number()?;
    if count == 0 {
        return None;
    }
    let (mut paths, mut behind) = (Vec::new(), statement.start);
    for _ in 0..count {
        let mut path = String::new();
        for _ in 0..wire.number()? {
            let place = wire.place()?;
            let identifier = held(body, place, behind)?;
            behind = place.end;
            if behind > statement.end {
                return None;
            }
            if !path.is_empty() {
                path.push('.');
            }
            path.push_str(identifier);
        }
        paths.push(path);
    }
    Some(paths)
}

fn newlines(text: &str) -> u32 {
    memchr::memchr_iter(b'\n', text.as_bytes()).count() as u32
}

#[cfg(test)]
mod tests {
    use super::*;

    fn wire(places: &[(u32, u32)]) -> Vec<u8> {
        let mut out = vec![ROWS];
        write_places(&mut out, &places.iter().map(|&(start, end)| Place { start, end }).collect::<Vec<_>>());
        out
    }

    fn cut(body: &str, places: &[(u32, u32)], chunk_size: usize) -> Option<Vec<SpanRow>> {
        spans(&[body.as_bytes()], &wire(places), chunk_size).map(|mut parts| parts.remove(0).expect("a known grammar"))
    }

    #[test]
    fn spans_carry_their_lines_and_whether_they_are_over_one_chunk() {
        let body = "\na\nbc\nd";
        let rows = cut(body, &[(1, 3), (3, 7)], 3).expect("sound");
        let shape: Vec<_> = rows.iter().map(|r| (r.start, r.end, r.line_start, r.line_end, r.oversized)).collect();
        assert_eq!(shape, [(1, 3, 2, 2, false), (3, 7, 3, 4, true)]);
    }

    /// Each fault of a set of spans refuses the whole answer; the sound one beside them does not.
    #[test]
    fn spans_that_do_not_cut_the_body_are_refused() {
        let body = "aé bcd";
        assert!(cut(body, &[(0, 3), (3, 7)], 3).is_some());
        for (why, places) in [
            ("a gap", [(0, 3), (4, 7)]),
            ("an overlap", [(0, 3), (2, 7)]),
            ("an empty span", [(0, 0), (0, 7)]),
            ("past the end", [(0, 3), (3, 8)]),
            ("ends before it starts", [(0, 3), (3, 1)]),
            ("inside a character", [(0, 2), (2, 7)]),
            ("text left out before", [(1, 3), (3, 7)]),
            ("text left out after", [(0, 3), (3, 6)]),
        ] {
            assert!(cut(body, &places, 3).is_none(), "{why}");
        }
        assert!(cut(body, &[], 3).is_none(), "no spans for text");
        assert!(cut(body, &[(0, 3), (3, 7)], 7).is_none(), "two neighbours that fit one chunk");
        assert_eq!(cut(" \u{feff}\n", &[], 3), Some(vec![]));
    }

    #[test]
    fn an_answer_whose_length_or_marks_are_wrong_is_refused() {
        let body = b"abcd".as_slice();
        let sound = wire(&[(0, 4)]);
        assert!(spans(&[body], &sound, 9).is_some());
        assert!(spans(&[body], &[sound.as_slice(), b"x"].concat(), 9).is_none());
        assert!(spans(&[body], &sound[..sound.len() - 1], 9).is_none());
        assert!(spans(&[body, body], &sound, 9).is_none());
        assert!(spans(&[body], &[], 9).is_none());
        for (at, byte) in [(0, STOPPED), (1, 0), (1, 7), (2, 9)] {
            let mut wrong = sound.clone();
            wrong[at] = byte;
            assert!(spans(&[body], &wrong, 9).is_none(), "byte {at} as {byte}");
        }
        assert!(spans(&[b"\xff\xff".as_slice()], &wire(&[(0, 2)]), 9).is_none(), "a body that is no text");
    }

    #[test]
    fn each_part_has_its_own_rows() {
        let mut answer = vec![ROWS];
        write_unknown(&mut answer);
        write_places(&mut answer, &[Place::new(0, 2)]);
        let parts = spans(&[b"zz", b"ab"], &answer, 9).expect("sound");
        assert!(parts[0].is_none());
        assert_eq!(parts[1].as_ref().map(Vec::len), Some(1));
    }

    #[test]
    fn references_share_the_line_they_stand_on() {
        let body = "one  a b\n\ntwo c\n";
        let found = references(body.as_bytes(), &wire(&[(5, 6), (7, 8), (14, 15)])).expect("sound");
        assert_eq!(found.rows, [("a", 0), ("b", 0), ("c", 1)]);
        assert_eq!(found.lines, ["one a b", "two c"]);
    }

    #[test]
    fn references_out_of_place_are_refused() {
        let body = "one a b";
        for places in [[(6, 7), (4, 5)], [(4, 6), (5, 7)], [(4, 5), (6, 6)], [(4, 5), (6, 9)]] {
            assert!(references(body.as_bytes(), &wire(&places)).is_none(), "{places:?}");
        }
    }

    fn import(body: &str, row: &ImportPlaces) -> Option<Vec<PythonImport>> {
        let mut out = vec![ROWS];
        write_imports(&mut out, std::slice::from_ref(row));
        imports(body.as_bytes(), &out)
    }

    /// A row is refused where its paths, its dots or its mark cannot be the statement's own.
    #[test]
    fn imports_out_of_place_are_refused() {
        let body = "from .a import b\nc";
        let sound = ImportPlaces {
            statement: Place::new(0, 16),
            plain: false,
            dots: 1,
            paths: vec![vec![Place::new(6, 7)], vec![Place::new(15, 16)]],
        };
        let row = import(body, &sound).expect("sound").remove(0);
        assert_eq!((row.modules, row.names, row.level), (vec!["a".to_string()], vec!["b".to_string()], 1));
        assert_eq!(row.context, "from .a import b");
        let wrong = [
            ImportPlaces { paths: vec![], ..sound.clone() },
            ImportPlaces { paths: vec![vec![Place::new(6, 7)], vec![]], ..sound.clone() },
            ImportPlaces { paths: vec![vec![Place::new(17, 18)]], ..sound.clone() },
            ImportPlaces { paths: vec![vec![Place::new(15, 16)], vec![Place::new(6, 7)]], ..sound.clone() },
            ImportPlaces { plain: true, ..sound.clone() },
            ImportPlaces { dots: 17, ..sound.clone() },
            ImportPlaces { dots: 0, paths: vec![vec![], vec![Place::new(15, 16)]], ..sound.clone() },
        ];
        for row in wrong {
            assert!(import(body, &row).is_none(), "{row:?}");
        }
        let mut marked = vec![ROWS];
        write_imports(&mut marked, std::slice::from_ref(&sound));
        marked[14] = 2;
        assert!(imports(body.as_bytes(), &marked).is_none(), "a mark that is neither");
    }

    #[test]
    fn the_fold_keeps_characters_outside_white_space() {
        assert_eq!(fold_line("a \u{1c}\u{1f} b\u{a0}\u{3000}c"), "a \u{1c}\u{1f} b c");
    }

    /// The fold said plainly: collapse, trim, then keep the first MAX_CONTEXT_CHARS characters.
    fn fold_then_take(line: &str) -> String {
        let collapsed: Vec<&str> = line.split_whitespace().collect();
        collapsed.join(" ").chars().take(MAX_CONTEXT_CHARS).collect()
    }

    #[test]
    fn fold_line_keeps_the_first_256_characters() {
        let alphabet = [' ', '\t', 'a', 'Z', 'é', '漢', '\u{3000}'];
        let mut state: u64 = 20_261_107;
        for _ in 0..200 {
            state = state.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1_442_695_040_888_963_407);
            let length = (state >> 33) as usize % 1_001;
            let line: String = (0..length)
                .map(|_| {
                    state = state.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1_442_695_040_888_963_407);
                    alphabet[(state >> 33) as usize % alphabet.len()]
                })
                .collect();
            assert_eq!(fold_line(&line), fold_then_take(&line), "{line:?}");
        }
    }
}
