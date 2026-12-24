//! Structure-aware chunk spans: tree-sitter parse, walk, and merge.
//!
//! One grammar registry (grammar crates pinned by Cargo.lock: all from
//! crates.io but SCSS, which comes from its project's repository at a
//! fixed commit) and one entry point: a UTF-8 body in, the places of its
//! chunk spans out. The grammar worker alone calls it, with one `Parser` it
//! keeps from body to body. The engine returns **byte spans**, never text:
//! the host reads the text and its lines off its own copy of the body,
//! filters whitespace-only chunks, and re-splits oversized leaves with its
//! character splitter. A body whose grammar is unknown returns `None`, and
//! the host falls back wholesale.

use rayon::prelude::*;
use tree_sitter::{Language, Node, Parser};

use crate::cuts::{Place, SpanRow};
use crate::worker::{Meter, parse};

/// Grammar names the registry serves, sorted; the host's coverage
/// contract pins its extension map against this list.
pub const GRAMMAR_NAMES: &[&str] = &[
    "bash", "c", "cmake", "cpp", "csharp", "css", "cuda", "d", "dart", "elixir", "elm", "erlang",
    "fish", "fsharp", "gleam", "go", "graphql", "groovy", "haskell", "hcl", "html", "ini", "java",
    "javascript", "json", "julia", "kotlin", "less", "lua", "make", "markdown", "nim", "nix", "ocaml",
    "odin", "perl", "php", "powershell", "proto", "python", "r", "rst", "ruby", "rust", "scala",
    "scss", "solidity", "sql", "svelte", "swift", "terraform", "toml", "tsx", "typescript", "vim",
    "xml", "yaml", "zig",
];

/// The merged chunk spans of one body, in order and end to end; `None` where the grammar is unknown or gave no tree.
pub fn spans(parser: &mut Parser, body: &[u8], grammar: &str, chunk_size: usize, meter: &Meter) -> Option<Vec<Place>> {
    parser.set_language(&language(grammar)?).ok()?;
    let tree = parse(parser, body, meter)?;
    let merged = merge_spans(&atomic_spans(tree.root_node(), chunk_size), chunk_size);
    Some(merged.into_iter().map(|(start, end)| Place::new(start, end)).collect())
}

/// Split every `(body, grammar)` pair in the calling process, in parallel, each span with its lines.
pub fn split_batch(bodies: &[(&[u8], &str)], chunk_size: usize) -> Vec<Option<Vec<SpanRow>>> {
    let split = |parser: &mut Parser, (body, grammar): &(&[u8], &str)| {
        let places = spans(parser, body, grammar, chunk_size, &Meter::new(usize::MAX))?;
        let line_at = |byte: u32| memchr::memchr_iter(b'\n', &body[..byte as usize]).count() as u32 + 1;
        let row = |Place { start, end }: Place| SpanRow {
            start,
            end,
            line_start: line_at(start),
            line_end: line_at(start.max(end.saturating_sub(1))),
            oversized: (end - start) as usize > chunk_size,
        };
        Some(places.into_iter().map(row).collect())
    };
    bodies.par_iter().map_init(Parser::new, split).collect()
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

fn language(name: &str) -> Option<Language> {
    Some(match name {
        "bash" => tree_sitter_bash::LANGUAGE.into(),
        "c" => tree_sitter_c::LANGUAGE.into(),
        "cmake" => tree_sitter_cmake::LANGUAGE.into(),
        "cpp" => tree_sitter_cpp::LANGUAGE.into(),
        "csharp" => tree_sitter_c_sharp::LANGUAGE.into(),
        "css" => tree_sitter_css::LANGUAGE.into(),
        "cuda" => tree_sitter_cuda::LANGUAGE.into(),
        "d" => tree_sitter_d::LANGUAGE.into(),
        "dart" => tree_sitter_dart::LANGUAGE.into(),
        "elixir" => tree_sitter_elixir::LANGUAGE.into(),
        "elm" => tree_sitter_elm::LANGUAGE.into(),
        "erlang" => tree_sitter_erlang::LANGUAGE.into(),
        "fish" => tree_sitter_fish::language(),
        "fsharp" => tree_sitter_fsharp::LANGUAGE_FSHARP.into(),
        "gleam" => tree_sitter_gleam::LANGUAGE.into(),
        "go" => tree_sitter_go::LANGUAGE.into(),
        "graphql" => tree_sitter_graphql::LANGUAGE.into(),
        "groovy" => tree_sitter_groovy::LANGUAGE.into(),
        "haskell" => tree_sitter_haskell::LANGUAGE.into(),
        "hcl" | "terraform" => tree_sitter_hcl::LANGUAGE.into(),
        "html" => tree_sitter_html::LANGUAGE.into(),
        "ini" => tree_sitter_ini::LANGUAGE.into(),
        "java" => tree_sitter_java::LANGUAGE.into(),
        "javascript" => tree_sitter_javascript::LANGUAGE.into(),
        "json" => tree_sitter_json::LANGUAGE.into(),
        "julia" => tree_sitter_julia::LANGUAGE.into(),
        "kotlin" => tree_sitter_kotlin_ng::LANGUAGE.into(),
        "less" => tree_sitter_less::language(),
        "lua" => tree_sitter_lua::LANGUAGE.into(),
        "make" => tree_sitter_make::LANGUAGE.into(),
        "markdown" => tree_sitter_md::LANGUAGE.into(),
        "nim" => tree_sitter_nim::LANGUAGE.into(),
        "nix" => tree_sitter_nix::LANGUAGE.into(),
        "ocaml" => tree_sitter_ocaml::LANGUAGE_OCAML.into(),
        "odin" => tree_sitter_odin::LANGUAGE.into(),
        "perl" => tree_sitter_perl::LANGUAGE.into(),
        "php" => tree_sitter_php::LANGUAGE_PHP.into(),
        "powershell" => tree_sitter_powershell::LANGUAGE.into(),
        "proto" => tree_sitter_proto::LANGUAGE.into(),
        "python" => tree_sitter_python::LANGUAGE.into(),
        "r" => tree_sitter_r::LANGUAGE.into(),
        "rst" => tree_sitter_rst::LANGUAGE.into(),
        "ruby" => tree_sitter_ruby::LANGUAGE.into(),
        "rust" => tree_sitter_rust::LANGUAGE.into(),
        "scala" => tree_sitter_scala::LANGUAGE.into(),
        "scss" => tree_sitter_scss::language(),
        "solidity" => tree_sitter_solidity::LANGUAGE.into(),
        "sql" => tree_sitter_sequel::LANGUAGE.into(),
        "svelte" => tree_sitter_svelte_ng::LANGUAGE.into(),
        "swift" => tree_sitter_swift::LANGUAGE.into(),
        "toml" => tree_sitter_toml_ng::LANGUAGE.into(),
        "tsx" => tree_sitter_typescript::LANGUAGE_TSX.into(),
        "typescript" => tree_sitter_typescript::LANGUAGE_TYPESCRIPT.into(),
        "vim" => tree_sitter_vim::language(),
        "xml" => tree_sitter_xml::LANGUAGE_XML.into(),
        "yaml" => tree_sitter_yaml::LANGUAGE.into(),
        "zig" => tree_sitter_zig::LANGUAGE.into(),
        _ => return None,
    })
}

/// Contiguous, body-covering byte spans, each as coarse as fits budget:
/// iterative in-order descent — a node is emitted whole if it fits or
/// has no named children, otherwise its named children are walked with
/// interstitial gaps (punctuation, comments) as their own spans.
fn atomic_spans(root: Node<'_>, chunk_size: usize) -> Vec<(usize, usize)> {
    enum Item<'a> {
        Emit((usize, usize)),
        Walk(Node<'a>),
    }
    let mut spans = Vec::new();
    let mut stack = vec![Item::Walk(root)];
    while let Some(item) = stack.pop() {
        let node = match item {
            Item::Emit(span) => {
                spans.push(span);
                continue;
            }
            Item::Walk(node) => node,
        };
        let (start, end) = (node.start_byte(), node.end_byte());
        if end - start <= chunk_size || node.named_child_count() == 0 {
            spans.push((start, end));
            continue;
        }
        let mut items = Vec::new();
        let mut cursor = start;
        let mut walker = node.walk();
        for child in node.named_children(&mut walker) {
            if child.start_byte() > cursor {
                items.push(Item::Emit((cursor, child.start_byte())));
            }
            items.push(Item::Walk(child));
            cursor = child.end_byte();
        }
        if cursor < end {
            items.push(Item::Emit((cursor, end)));
        }
        items.reverse();
        stack.extend(items);
    }
    spans
}

/// Greedily merge contiguous spans while the merged byte length fits budget.
fn merge_spans(spans: &[(usize, usize)], chunk_size: usize) -> Vec<(usize, usize)> {
    let mut out = Vec::new();
    let mut current: Option<(usize, usize)> = None;
    for &(start, end) in spans {
        current = match current {
            None => Some((start, end)),
            Some((cur_start, _)) if end - cur_start <= chunk_size => Some((cur_start, end)),
            Some(done) => {
                out.push(done);
                Some((start, end))
            }
        };
    }
    out.extend(current);
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cuts::{self, ROWS, write_places};

    const PY: &str = "def f(x):\n    return x + 1\n\n\ndef g(y):\n    return y * 2\n";

    fn places(body: &str, grammar: &str, chunk_size: usize) -> Option<Vec<Place>> {
        spans(&mut Parser::new(), body.as_bytes(), grammar, chunk_size, &Meter::new(usize::MAX))
    }

    /// The rows of a body as the host reads them, through the wire and its check.
    fn rows(body: &str, grammar: &str, chunk_size: usize) -> Vec<SpanRow> {
        let mut answer = vec![ROWS];
        write_places(&mut answer, &places(body, grammar, chunk_size).expect("a known grammar"));
        cuts::spans(&[body.as_bytes()], &answer, chunk_size).expect("sound places").remove(0).expect("a known grammar")
    }

    #[test]
    fn every_registered_grammar_loads() {
        for name in GRAMMAR_NAMES {
            assert!(language(name).is_some(), "{name} failed to load");
        }
    }

    #[test]
    fn a_markdown_body_nested_past_the_scanner_cap_chunks() {
        let body = format!("{}x\n", "> ".repeat(2000));
        let spans = rows(&body, "markdown", 64);
        assert_eq!(spans[0].start, 0);
        assert_eq!(spans[spans.len() - 1].end as usize, body.len());
        assert!(spans.windows(2).all(|pair| pair[0].end == pair[1].start));
    }

    #[test]
    fn unknown_grammar_is_none() {
        assert_eq!(places("x", "no-such-grammar", 2048), None);
    }

    #[test]
    fn spans_are_contiguous_and_cover_the_body() {
        let rows = rows(PY, "python", 16);
        assert_eq!(rows.first().expect("nonempty").start, 0);
        assert_eq!(rows.last().expect("nonempty").end as usize, PY.len());
        for pair in rows.windows(2) {
            assert_eq!(pair[0].end, pair[1].start);
        }
    }

    #[test]
    fn a_fitting_body_is_one_span() {
        let rows = rows(PY, "python", 4096);
        assert_eq!(rows.len(), 1);
        assert!(!rows[0].oversized);
        assert_eq!((rows[0].line_start, rows[0].line_end), (1, 6));
    }

    #[test]
    fn line_ranges_are_one_indexed_and_tight() {
        // Budget 32 splits the two defs apart; each function spans its own lines.
        let rows = rows(PY, "python", 32);
        assert!(rows.len() >= 2);
        assert_eq!(rows[0].line_start, 1);
        assert_eq!(rows.last().expect("nonempty").line_end, 6);
    }

    #[test]
    fn an_indivisible_leaf_over_budget_is_marked_oversized() {
        let body = format!("x = \"{}\"\n", "a".repeat(64));
        let rows = rows(&body, "python", 16);
        assert!(rows.iter().any(|row| row.oversized));
    }

    #[test]
    fn a_parser_kept_from_body_to_body_cuts_each_as_alone() {
        let (mut kept, meter) = (Parser::new(), Meter::new(usize::MAX));
        let mut cut = |body: &str, grammar| spans(&mut kept, body.as_bytes(), grammar, 16, &meter);
        for (body, grammar) in [(PY, "python"), ("[1, 2]", "json"), ("x", "no-such"), (PY, "python")] {
            assert_eq!(cut(body, grammar), places(body, grammar, 16));
        }
    }
}
