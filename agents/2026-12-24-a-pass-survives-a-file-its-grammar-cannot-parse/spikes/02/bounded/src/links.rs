





















use memchr::memchr_iter;
use rayon::prelude::*;
use crate::bounded::{self, Meter};
use tree_sitter::{Node, Parser, Range, Tree};

/// The folded referring line is bounded to this many characters.
pub const MAX_CONTEXT_CHARS: usize = 256;

/// The longest extension a bare file name may carry to count as a path.
const MAX_EXTENSION_CHARS: usize = 8;

/// One reference: the destination text as written and the line holding it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MarkdownRef {
    pub dest: String,
    pub context: String,
}

/// The two Markdown grammars, one parser each; build one per worker.
pub struct RefParser {
    block: Parser,
    inline: Parser,
}

impl Default for RefParser {
    /// Both grammars load or the build is defective, so a failed load panics.
    fn default() -> Self {
        let mut block = bounded::parser();
        block.set_language(&tree_sitter_md::LANGUAGE.into()).expect("the Markdown block grammar loads");
        let mut inline = bounded::parser();
        inline.set_language(&tree_sitter_md::INLINE_LANGUAGE.into()).expect("the Markdown inline grammar loads");
        RefParser { block, inline }
    }
}

/// References per body, in document order, parsed in parallel.
pub fn markdown_refs_batch(bodies: &[&[u8]]) -> Vec<Vec<MarkdownRef>> {
    bodies
        .par_iter()
        .map_init(RefParser::default, |parser, body| markdown_refs(parser, body))
        .collect()
}

/// References in one body; an unparseable body (a cancelled parse) yields none.
pub fn markdown_refs(parser: &mut RefParser, body: &[u8]) -> Vec<MarkdownRef> {
    walk(parser, body).0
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

/// What one walk cost: lines folded, and bytes handed to the decoder.
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
struct WalkCost {
    folds: usize,
    decoded_bytes: usize,
}

/// The references of one body with the walk's cost.
///
/// The block tree is walked with a `TreeCursor`; at an inline node, its
/// inline tree is parsed, walked in place of the node's block children,
/// and dropped. A failed inline parse skips that node. No step calls
/// `Node::parent`, which walks down from the root.
fn walk(parser: &mut RefParser, body: &[u8]) -> (Vec<MarkdownRef>, WalkCost) {
    let mut refs = Vec::new();
    let mut cost = WalkCost::default();
    let mut meter = Meter::new(body.len());
    let r = (|| -> usize { 0 })(); let _ = r;
    let Some(tree) = bounded::parse(&mut parser.block, body, &mut meter) else {
        crate::LAST.set(meter); return (refs, cost);
    };
    let mut lines = LineContexts::new(body);
    let mut cursor = tree.walk();
    loop {
        let node = cursor.node();
        visit(node, body, &mut lines, &mut refs, &mut cost);
        let descended = if matches!(node.kind(), "inline" | "pipe_table_cell") {
            if let Some(inline) = parse_inline(&mut parser.inline, node, body, &mut meter) {
                walk_inline(&inline, body, &mut lines, &mut refs, &mut cost);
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
                crate::LAST.set(meter); return (refs, cost);
            }
        }
    }
}

/// The inline grammar's tree of one inline node, over its inline ranges.
fn parse_inline(inline: &mut Parser, node: Node<'_>, body: &[u8], meter: &mut Meter) -> Option<Tree> {
    inline.set_included_ranges(&inline_ranges(node)).ok()?;
    bounded::parse(inline, body, meter)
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
fn walk_inline(tree: &Tree, body: &[u8], lines: &mut LineContexts<'_>, refs: &mut Vec<MarkdownRef>, cost: &mut WalkCost) {
    let mut cursor = tree.walk();
    if !cursor.goto_first_child() {
        return;
    }
    // Our own depth: TreeCursor::depth and Node::parent both cost the node's depth.
    let mut depth = 1usize;
    loop {
        visit(cursor.node(), body, lines, refs, cost);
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

/// Record *node* when it is a reference; only reference nodes are decoded.
fn visit(node: Node<'_>, body: &[u8], lines: &mut LineContexts<'_>, refs: &mut Vec<MarkdownRef>, cost: &mut WalkCost) {
    let kind = node.kind();
    if kind != "link_destination" && kind != "code_span" {
        return;
    }
    let range = node.byte_range();
    cost.decoded_bytes += range.len();
    let text = String::from_utf8_lossy(&body[range]);
    let dest = if kind == "link_destination" {
        Some(strip_angles(&text).to_string())
    } else {
        path_shaped(&text)
    };
    if let Some(dest) = dest {
        refs.push(MarkdownRef { dest, context: lines.context_at(node.start_byte(), cost) });
    }
}

/// A body's newline offsets, found once, and the last line folded.
struct LineContexts<'a> {
    body: &'a [u8],
    newlines: Vec<usize>,
    last: Option<(usize, String)>,
}

impl<'a> LineContexts<'a> {
    fn new(body: &'a [u8]) -> Self {
        Self { body, newlines: memchr_iter(b'\n', body).collect(), last: None }
    }

    /// The folded line holding byte `at`, found by bisection, folded once per line.
    fn context_at(&mut self, at: usize, cost: &mut WalkCost) -> String {
        let index = self.newlines.partition_point(|&newline| newline < at);
        let start = if index == 0 { 0 } else { self.newlines[index - 1] + 1 };
        if let Some((cached, folded)) = &self.last
            && *cached == start
        {
            return folded.clone();
        }
        let end = self.newlines.get(index).copied().unwrap_or(self.body.len());
        cost.folds += 1;
        cost.decoded_bytes += end - start;
        let folded = fold_line(&String::from_utf8_lossy(&self.body[start..end]));
        self.last = Some((start, folded.clone()));
        folded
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
fn path_shaped(span: &str) -> Option<String> {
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
    Some(text.to_string())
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

