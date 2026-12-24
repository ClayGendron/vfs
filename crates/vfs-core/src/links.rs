//! Markdown references off the tree-sitter-markdown trees.
//!
//! One entry point: a UTF-8 document body in, the places of its references
//! out. The grammar worker alone calls it, and keeps one `RefParser` from
//! body to body. The crate splices the two grammars itself: the block grammar parses the body,
//! and the inline grammar parses each `inline` or `pipe_table_cell` node
//! over the node's range minus its block continuation markers, one inline
//! tree at a time, walked and dropped before the next. A reference is a
//! link destination — an inline link, an image, or a reference
//! definition — or a code span shaped like a path. It is given as the bytes
//! its destination starts and ends at; the host reads the destination and
//! the line that holds it off its own copy of the body. An empty destination
//! is left out.
//! Fenced code, indented code and HTML blocks hold no references by
//! construction: the tree never yields link nodes inside them. The
//! destination is the text as written; the host decides what is an
//! in-mount reference (schemes, anchors, fragments) and resolves it.
//!
//! The walk is linear in the body: the block tree and each inline tree
//! are walked with their own cursors, whose steps cost constant time, and
//! only reference nodes are read.

use rayon::prelude::*;
use tree_sitter::{Node, Parser, Range, Tree};

use crate::cuts::Place;
use crate::worker::{Meter, parse};

/// The longest extension a bare file name may carry to count as a path.
const MAX_EXTENSION_CHARS: usize = 8;

/// The two Markdown grammars, one parser each; a worker keeps one.
pub struct RefParser {
    block: Parser,
    inline: Parser,
}

impl Default for RefParser {
    /// Both grammars load or the build is defective, so a failed load panics.
    fn default() -> Self {
        let mut block = Parser::new();
        block.set_language(&tree_sitter_md::LANGUAGE.into()).expect("the Markdown block grammar loads");
        let mut inline = Parser::new();
        inline.set_language(&tree_sitter_md::INLINE_LANGUAGE.into()).expect("the Markdown inline grammar loads");
        RefParser { block, inline }
    }
}

/// Where each reference of a body stands, in document order; a parse that stopped at its reads gives what it had.
pub fn markdown_refs(parser: &mut RefParser, body: &[u8], meter: &Meter) -> Vec<Place> {
    walk(parser, body, meter).0
}

/// References per body parsed in the calling process, in parallel: destinations with their folded lines.
pub fn markdown_refs_batch(bodies: &[&[u8]]) -> Vec<Vec<(String, String)>> {
    let read = |parser: &mut RefParser, body: &&[u8]| {
        let mut answer = vec![crate::cuts::ROWS];
        crate::cuts::write_places(&mut answer, &markdown_refs(parser, body, &Meter::new(usize::MAX)));
        let found = crate::cuts::references(body, &answer).unwrap_or_default();
        found.rows.iter().map(|(dest, line)| (dest.to_string(), found.lines[*line].clone())).collect()
    };
    bodies.par_iter().map_init(RefParser::default, read).collect()
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

/// The references of one body, and the bytes read off it to find them.
///
/// The block tree is walked with a `TreeCursor`; at an inline node, its
/// inline tree is parsed, walked in place of the node's block children,
/// and dropped. A failed inline parse skips that node. No step calls
/// `Node::parent`, which walks down from the root.
fn walk(parser: &mut RefParser, body: &[u8], meter: &Meter) -> (Vec<Place>, usize) {
    let mut refs = Vec::new();
    let mut decoded = 0;
    let Some(tree) = parse(&mut parser.block, body, meter) else {
        return (refs, decoded);
    };
    let mut cursor = tree.walk();
    loop {
        let node = cursor.node();
        visit(node, body, &mut refs, &mut decoded);
        let descended = if matches!(node.kind(), "inline" | "pipe_table_cell") {
            if let Some(inline) = parse_inline(&mut parser.inline, node, body, meter) {
                walk_inline(&inline, body, &mut refs, &mut decoded);
            }
            false
        } else {
            cursor.goto_first_child()
        };
        if descended {
            continue;
        }
        loop {
            if cursor.goto_next_sibling() {
                break;
            }
            if !cursor.goto_parent() {
                return (refs, decoded);
            }
        }
    }
}

/// The inline grammar's tree of one inline node, over its inline ranges.
fn parse_inline(inline: &mut Parser, node: Node<'_>, body: &[u8], meter: &Meter) -> Option<Tree> {
    inline.set_included_ranges(&inline_ranges(node)).ok()?;
    parse(inline, body, meter)
}

/// An inline node's range minus the range of every named child, in order.
///
/// The named children are block syntax inside the paragraph (continuation
/// markers, an `ERROR` node in a malformed body), never inline text; an
/// empty piece between adjacent children is kept.
fn inline_ranges(node: Node<'_>) -> Vec<Range> {
    let mut ranges = Vec::new();
    let mut range = node.range();
    let mut cursor = node.walk();
    for child in node.named_children(&mut cursor) {
        ranges.push(Range {
            start_byte: range.start_byte,
            start_point: range.start_point,
            end_byte: child.start_byte(),
            end_point: child.start_position(),
        });
        range.start_byte = child.end_byte();
        range.start_point = child.end_position();
    }
    ranges.push(range);
    ranges
}

/// One inline tree's nodes below its root, in document order.
fn walk_inline(tree: &Tree, body: &[u8], refs: &mut Vec<Place>, decoded: &mut usize) {
    let mut cursor = tree.walk();
    if !cursor.goto_first_child() {
        return;
    }
    // Our own depth: TreeCursor::depth and Node::parent both cost the node's depth.
    let mut depth = 1usize;
    loop {
        visit(cursor.node(), body, refs, decoded);
        if cursor.goto_first_child() {
            depth += 1;
            continue;
        }
        loop {
            if cursor.goto_next_sibling() {
                break;
            }
            cursor.goto_parent();
            depth -= 1;
            if depth == 0 {
                return;
            }
        }
    }
}

/// Record *node*'s destination when it is a reference; only reference nodes are read.
fn visit(node: Node<'_>, body: &[u8], refs: &mut Vec<Place>, decoded: &mut usize) {
    let kind = node.kind();
    if kind != "link_destination" && kind != "code_span" {
        return;
    }
    let range = node.byte_range();
    *decoded += range.len();
    let start = range.start;
    let Ok(text) = std::str::from_utf8(&body[range]) else { return };
    let dest = if kind == "link_destination" { Some(strip_angles(text)) } else { path_shaped(text) };
    // An empty destination names nothing, and holds no byte for a place to stand on.
    let Some(dest) = dest.filter(|dest| !dest.is_empty()) else { return };
    let start = start + (dest.as_ptr() as usize - text.as_ptr() as usize);
    // The host reads places in order; a grammar that gives one out of order loses that one alone.
    if refs.last().is_none_or(|last| last.end as usize <= start) {
        refs.push(Place::new(start, start + dest.len()));
    }
}

/// A destination written as `<...>` without its brackets.
fn strip_angles(dest: &str) -> &str {
    dest.strip_prefix('<').and_then(|inner| inner.strip_suffix('>')).unwrap_or(dest)
}

/// The path a code span names, if it is shaped like one.
///
/// The span's backtick runs come off and one surrounding space each
/// side is stripped as CommonMark reads it. What remains counts as a
/// path when it has no whitespace, only path characters, and either a
/// `/` or a short file extension.
fn path_shaped(span: &str) -> Option<&str> {
    let inner = span.trim_matches('`');
    let inner = match inner.strip_prefix(' ').and_then(|s| s.strip_suffix(' ')) {
        Some(stripped) if !stripped.trim().is_empty() => stripped,
        _ => inner,
    };
    let text = inner.trim();
    if text.is_empty() || !text.chars().all(is_path_char) {
        return None;
    }
    if !(text.contains('/') || has_extension(text)) {
        return None;
    }
    Some(text)
}

fn is_path_char(ch: char) -> bool {
    ch.is_alphanumeric() || "_.-/@+~%".contains(ch)
}

/// `name.ext` with a 1–8 alphanumeric extension and a non-empty stem.
fn has_extension(name: &str) -> bool {
    match name.rsplit_once('.') {
        Some((stem, ext)) => {
            !stem.is_empty() && (1..=MAX_EXTENSION_CHARS).contains(&ext.len()) && ext.chars().all(|c| c.is_ascii_alphanumeric())
        }
        None => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cuts::{MAX_CONTEXT_CHARS, ROWS, fold_line, references, write_places};

    fn costed(body: &str) -> (Vec<Place>, usize) {
        walk(&mut RefParser::default(), body.as_bytes(), &Meter::new(usize::MAX))
    }

    fn dests(body: &str) -> Vec<&str> {
        costed(body).0.iter().map(|place| &body[place.start as usize..place.end as usize]).collect()
    }

    /// Each reference of a body with its folded line, through the wire and the host's check.
    fn read(body: &str) -> (Vec<String>, Vec<String>) {
        let mut answer = vec![ROWS];
        write_places(&mut answer, &costed(body).0);
        let found = references(body.as_bytes(), &answer).expect("sound places");
        (found.rows.iter().map(|(dest, _)| dest.to_string()).collect(), found.lines)
    }

    #[test]
    fn links_images_and_definitions_yield_their_destinations() {
        let body = "See [spec](../specs/spec.md \"t\") and ![i](img.png) and [y](#a).\n\n[ref]: d.md\n[lab]: <e f.md> 'title'\n";
        assert_eq!(dests(body), ["../specs/spec.md", "img.png", "#a", "d.md", "e f.md"]);
    }

    #[test]
    fn code_spans_count_only_when_path_shaped() {
        let body = "`base.py` `storage/backends` `` `x.md` `` `not a path` `word` `a.toolongext` `.md` `vfs.storage`\n";
        // The double-backtick span holds literal backticks, so it is code, not a path.
        assert_eq!(dests(body), ["base.py", "storage/backends", "vfs.storage"]);
    }

    #[test]
    fn code_holds_no_references() {
        let body = "```\n[in fence](a.md)\n`b.md`\n```\n\n    [indented](c.md)\n\n`[code](d.md)` ok\n\n<a href=\"e.md\">raw</a>\n";
        assert_eq!(dests(body), Vec::<&str>::new());
    }

    #[test]
    fn reference_style_links_carry_no_destination_of_their_own() {
        let body = "[full][ref] and [ref] and [collapsed][]\n\n[ref]: target.md\n";
        assert_eq!(dests(body), ["target.md"]);
    }

    #[test]
    fn context_is_the_folded_referring_line() {
        assert_eq!(read("\n\n  a   [x](y.md)\t\tb  \n").1, ["a [x](y.md) b"]);
        let long = format!("[x](y.md) {}", "z".repeat(400));
        assert_eq!(read(&long).1[0].chars().count(), MAX_CONTEXT_CHARS);
    }

    #[test]
    fn tables_lists_and_quotes_are_prose() {
        let body = "| a | b |\n|---|---|\n| [t](h.md) | `i.md` |\n\n- item [j](k.md)\n> quote [l](m.md)\n";
        assert_eq!(dests(body), ["h.md", "i.md", "k.md", "m.md"]);
    }

    #[test]
    fn an_empty_destination_is_left_out() {
        assert_eq!(dests("[a]() [b](<>) [c](d.md)\n"), ["d.md"]);
    }

    /// The line is the one the path stands on, and never the one its backtick opens on.
    #[test]
    fn a_code_span_over_two_lines_gives_the_line_of_its_path() {
        assert_eq!(read("one `\na/b.md` two\n"), (vec!["a/b.md".to_string()], vec!["a/b.md` two".to_string()]));
    }

    #[test]
    fn a_body_past_its_reads_ends_its_inline_parses() {
        let body = "[a](b.md)\n\n".repeat(200);
        let meter = Meter::new(4);
        assert!(markdown_refs(&mut RefParser::default(), body.as_bytes(), &meter).len() < 200);
        assert!(meter.spent_out());
    }

    #[test]
    fn both_markdown_grammars_load() {
        let mut parser = RefParser::default();
        assert!(parser.block.parse("x", None).is_some());
        assert!(parser.inline.parse("x", None).is_some());
    }

    /// Every named child is cut out, the first included; the 0.5.3 binding kept the first.
    #[test]
    fn continuation_markers_are_left_out_of_the_inline_ranges() {
        let mut parser = RefParser::default();
        let tree = parser.block.parse("> a\n> b\n> c\n", None).expect("parses");
        let mut cursor = tree.walk();
        let inline = loop {
            if cursor.node().kind() == "inline" {
                break cursor.node();
            }
            assert!(cursor.goto_first_child() || cursor.goto_next_sibling(), "an inline node");
        };
        let spans: Vec<(usize, usize)> = inline_ranges(inline).iter().map(|r| (r.start_byte, r.end_byte)).collect();
        assert_eq!(spans, [(2, 4), (6, 8), (10, 11)]);
    }

    #[test]
    fn a_body_nested_past_the_scanner_cap_yields_its_reference() {
        assert_eq!(dests(&format!("{}[l](a.md)\n", "> ".repeat(2000))), ["a.md"]);
    }

    #[test]
    fn nested_list_markers_past_the_cap_parse() {
        assert!(dests(&format!("{}x\n", "- ".repeat(2000))).is_empty());
    }

    #[test]
    fn one_line_of_many_references_folds_once() {
        for count in [2_000, 4_000] {
            let body = "[x](a.md) ".repeat(count);
            let (refs, lines) = read(&body);
            assert_eq!(refs.len(), count);
            assert!(refs.iter().all(|dest| dest == "a.md"));
            assert_eq!(lines, [fold_line(&body)]);
        }
    }

    #[test]
    fn nested_blocks_decode_only_reference_nodes() {
        let body = format!("{}[x](a.md)\n", "> ".repeat(200));
        let (refs, decoded) = costed(&body);
        assert_eq!(refs.len(), 1);
        assert!(decoded <= 2 * body.len(), "{decoded} read of {}", body.len());
    }

    #[test]
    fn nested_images_yield_every_destination() {
        let body = format!("{}x{}", "![".repeat(4_000), "](a.md)".repeat(4_000));
        let (refs, decoded) = costed(&body);
        assert_eq!(refs.len(), 4_000);
        assert!(dests(&body).iter().all(|dest| *dest == "a.md"));
        assert!(decoded <= 2 * body.len(), "{decoded} read of {}", body.len());
    }

    #[test]
    fn references_on_separate_lines_fold_each_line() {
        let (refs, lines) = read("one [a](a.md)\ntwo [b](b.md)\nthree [c](c.md)\n");
        assert_eq!(refs, ["a.md", "b.md", "c.md"]);
        assert_eq!(lines, ["one [a](a.md)", "two [b](b.md)", "three [c](c.md)"]);
    }
}
