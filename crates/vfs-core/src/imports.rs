//! Python import statements off the tree-sitter Python tree.
//!
//! One batch entry point: UTF-8 Python bodies in, per-body statement rows
//! out, parsed in parallel with one `PythonImportParser` per worker. A row
//! is one import statement: its module paths, its imported names, its count
//! of leading dots, and the statement folded to one bounded line. A plain
//! `import` carries one path per clause and no names; a `from` import
//! carries one path (empty when it names only dots) and its names; a future
//! import is a `from` import of `__future__`. An alias is dropped, and a
//! path is its identifiers joined by dots, never the raw text.
//! Identifiers are not NFKC-normalised, so `import ﬁle` returns `ﬁle` where
//! Python imports `file`; the host normalises if it must.
//! Strings, docstrings and comments hold no statement node, so text that
//! looks like an import inside them is never returned. A statement whose
//! subtree holds an error or a missing node is skipped, because joining
//! identifiers across an error would name a module nobody wrote; the
//! body's clean statements are still returned. The grammar accepts a few
//! forms Python refuses, such as a dotted name after `from … import`, so a
//! name may hold a dot. No body raises or panics.
//!
//! The walk is linear in the body: the tree is walked once with a cursor,
//! a statement's children are read in one cursor pass by field name, never
//! by index, and only import statements are decoded. A changed Python body
//! is parsed here and again by the chunker, and the tree costs about thirty
//! bytes per byte of ordinary source while held, and up to about three
//! hundred for a body of unclosed brackets, as for the chunker's parse of
//! the same body; one parse shared by the chunker and the extractors is the
//! direction that removes the second.

use rayon::prelude::*;
use tree_sitter::{Parser, TreeCursor};

use crate::links::fold_line;

/// One import statement: module paths, imported names, dot count, folded line.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PythonImport {
    pub modules: Vec<String>,
    pub names: Vec<String>,
    pub level: usize,
    pub context: String,
}

/// One parser with the Python grammar set; build one per worker.
pub struct PythonImportParser {
    parser: Parser,
}

impl Default for PythonImportParser {
    /// The grammar loads or the build is defective, so a failed load panics.
    fn default() -> Self {
        let mut parser = Parser::new();
        parser.set_language(&tree_sitter_python::LANGUAGE.into()).expect("the Python grammar loads");
        PythonImportParser { parser }
    }
}

/// Import statements per body, in source order, parsed in parallel.
pub fn python_imports_batch(bodies: &[&[u8]]) -> Vec<Vec<PythonImport>> {
    bodies
        .par_iter()
        .map_init(PythonImportParser::default, |parser, body| python_imports(parser, body))
        .collect()
}

/// Import statements in one body; an unparseable body yields none.
pub fn python_imports(parser: &mut PythonImportParser, body: &[u8]) -> Vec<PythonImport> {
    walk(parser, body).0
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

/// What one walk cost: statements folded, and bytes handed to the decoder.
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
struct WalkCost {
    folds: usize,
    decoded_bytes: usize,
}

/// The statements of one body with the walk's cost.
///
/// The tree is walked with one `TreeCursor`. An import statement is read
/// in place and never descended into, since none nests inside another. No
/// step calls `Node::parent`, which walks down from the root.
fn walk(parser: &mut PythonImportParser, body: &[u8]) -> (Vec<PythonImport>, WalkCost) {
    let mut rows = Vec::new();
    let mut cost = WalkCost::default();
    let Some(tree) = parser.parser.parse(body, None) else {
        return (rows, cost);
    };
    let mut cursor = tree.walk();
    loop {
        let node = cursor.node();
        let descended = if STATEMENT_KINDS.contains(&node.kind()) {
            if !node.has_error() {
                rows.push(read_statement(&mut cursor, body, &mut cost));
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
                return (rows, cost);
            }
        }
    }
}

/// The grammar's three import statement kinds.
const STATEMENT_KINDS: [&str; 3] = ["import_statement", "import_from_statement", "future_import_statement"];

/// The row of the clean statement under the cursor; the cursor ends where it began.
fn read_statement(cursor: &mut TreeCursor<'_>, body: &[u8], cost: &mut WalkCost) -> PythonImport {
    let node = cursor.node();
    let plain = node.kind() == "import_statement";
    let mut row = PythonImport { modules: Vec::new(), names: Vec::new(), level: 0, context: fold(body, node.byte_range(), cost) };
    if node.kind() == "future_import_statement" {
        row.modules.push("__future__".to_string());
    }
    for_each_child(cursor, |cursor| match (cursor.field_name(), cursor.node().kind()) {
        (Some("module_name"), "relative_import") => {
            let (level, module) = relative_module(cursor, body, cost);
            row.level = level;
            row.modules.push(module);
        }
        (Some("module_name"), _) => row.modules.push(dotted(cursor, body, cost)),
        (Some("name"), _) => {
            let path = clause_path(cursor, body, cost);
            if plain { row.modules.push(path) } else { row.names.push(path) }
        }
        (_, "wildcard_import") => row.names.push("*".to_string()),
        _ => {}
    });
    row
}

/// Visit each child of the cursor's node in order, then return to the node.
fn for_each_child<'tree>(cursor: &mut TreeCursor<'tree>, mut visit: impl FnMut(&mut TreeCursor<'tree>)) {
    if !cursor.goto_first_child() {
        return;
    }
    loop {
        visit(cursor);
        if !cursor.goto_next_sibling() {
            break;
        }
    }
    cursor.goto_parent();
}

/// A `dotted_name` or an `aliased_import` clause as its path; the alias is dropped.
fn clause_path(cursor: &mut TreeCursor<'_>, body: &[u8], cost: &mut WalkCost) -> String {
    if cursor.node().kind() != "aliased_import" {
        return dotted(cursor, body, cost);
    }
    let mut path = String::new();
    for_each_child(cursor, |cursor| {
        if cursor.field_name() == Some("name") {
            path = dotted(cursor, body, cost);
        }
    });
    path
}

/// A relative module's dot count and its path, empty when it names only dots.
fn relative_module(cursor: &mut TreeCursor<'_>, body: &[u8], cost: &mut WalkCost) -> (usize, String) {
    let mut level = 0;
    let mut module = String::new();
    for_each_child(cursor, |cursor| match cursor.node().kind() {
        "import_prefix" => {
            let range = cursor.node().byte_range();
            cost.decoded_bytes += range.len();
            level = body[range].iter().filter(|&&byte| byte == b'.').count();
        }
        "dotted_name" => module = dotted(cursor, body, cost),
        _ => {}
    });
    (level, module)
}

/// A `dotted_name`'s identifiers joined by dots, never its raw text.
fn dotted(cursor: &mut TreeCursor<'_>, body: &[u8], cost: &mut WalkCost) -> String {
    let mut path = String::new();
    for_each_child(cursor, |cursor| {
        let node = cursor.node();
        if node.kind() == "identifier" {
            if !path.is_empty() {
                path.push('.');
            }
            let range = node.byte_range();
            cost.decoded_bytes += range.len();
            path.push_str(&String::from_utf8_lossy(&body[range]));
        }
    });
    path
}

/// The statement's own bytes folded to one bounded line, counted once.
fn fold(body: &[u8], range: std::ops::Range<usize>, cost: &mut WalkCost) -> String {
    cost.folds += 1;
    cost.decoded_bytes += range.len();
    fold_line(&String::from_utf8_lossy(&body[range]))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rows(body: &str) -> Vec<PythonImport> {
        python_imports(&mut PythonImportParser::default(), body.as_bytes())
    }

    fn firsts(body: &[u8]) -> Vec<String> {
        python_imports(&mut PythonImportParser::default(), body)
            .into_iter()
            .map(|row| row.modules[0].clone())
            .collect()
    }

    fn shape(row: &PythonImport) -> (Vec<&str>, Vec<&str>, usize) {
        (
            row.modules.iter().map(String::as_str).collect(),
            row.names.iter().map(String::as_str).collect(),
            row.level,
        )
    }

    fn costed(body: &str) -> (Vec<PythonImport>, WalkCost) {
        walk(&mut PythonImportParser::default(), body.as_bytes())
    }

    #[test]
    fn the_python_grammar_loads() {
        let mut parser = PythonImportParser::default();
        assert!(parser.parser.parse("x", None).is_some());
    }

    #[test]
    fn a_plain_import_carries_one_module_path_per_clause() {
        let found = rows("import a.b as x, c.d\n");
        assert_eq!(found.len(), 1);
        assert_eq!(shape(&found[0]), (vec!["a.b", "c.d"], vec![], 0));
    }

    #[test]
    fn a_from_import_carries_its_module_its_names_and_its_dot_count() {
        let body = "from a.b import c, d as e\nfrom . import x\nfrom ..y import z\nfrom .a import *\n";
        let found = rows(body);
        let shapes: Vec<_> = found.iter().map(shape).collect();
        assert_eq!(
            shapes,
            [
                (vec!["a.b"], vec!["c", "d"], 0),
                (vec![""], vec!["x"], 1),
                (vec!["y"], vec!["z"], 2),
                (vec!["a"], vec!["*"], 1),
            ]
        );
    }

    #[test]
    fn spacing_continuations_and_aliases_never_reach_a_path() {
        assert_eq!(shape(&rows("import  a\t.b   as   c\n")[0]), (vec!["a.b"], vec![], 0));
        assert_eq!(shape(&rows("from . . import q\n")[0]), (vec![""], vec!["q"], 2));
        assert_eq!(shape(&rows("from a import b, \\\n    c\n")[0]), (vec!["a"], vec!["b", "c"], 0));
        assert_eq!(shape(&rows("from a import (\n    b,\n    c as d,\n)\n")[0]), (vec!["a"], vec!["b", "c"], 0));
    }

    #[test]
    fn a_future_import_is_a_from_import_of_its_module() {
        assert_eq!(shape(&rows("from __future__ import annotations\n")[0]), (vec!["__future__"], vec!["annotations"], 0));
    }

    #[test]
    fn strings_and_comments_hold_no_imports() {
        let body = "s = \"import a\"\n# import b\n\"\"\"\nimport c\n>>> from d import e\n\"\"\"\nx = f'{1}import f'\nimport real\n";
        let found = rows(body);
        assert_eq!(found.len(), 1);
        assert_eq!(found[0].modules, ["real"]);
    }

    #[test]
    fn statements_at_any_depth_come_back_in_source_order() {
        let body = "import a; import b\nif x: import c\ndef f():\n    import d\n    class C:\n        from . import e\ntry:\n    import g\nexcept ImportError:\n    g = None\n";
        assert_eq!(firsts(body.as_bytes()), ["a", "b", "c", "d", "", "g"]);
    }

    #[test]
    fn context_is_the_statement_folded_and_bounded() {
        assert_eq!(rows("from a import (\n    b,\n    c as d,\n)\n")[0].context, "from a import ( b, c as d, )");
        assert_eq!(rows("if x: import a\n")[0].context, "import a");
        let names: Vec<String> = (0..200).map(|i| format!("name_{i}")).collect();
        let body = format!("from a import ({})\n", names.join(", "));
        let found = rows(&body);
        assert_eq!(found[0].names.len(), 200);
        assert_eq!(found[0].context.chars().count(), crate::links::MAX_CONTEXT_CHARS);
    }

    #[test]
    fn a_statement_with_an_error_is_skipped_and_clean_ones_are_kept() {
        assert_eq!(firsts(b"import os\nfrom a import (b, c\nimport sys\n"), ["os"]);
        assert_eq!(firsts(b"import a.\nimport z\n"), Vec::<String>::new());
        assert_eq!(firsts(b"import os\ndef f(:\n    pass\nimport sys\n"), ["os", "sys"]);
    }

    #[test]
    fn a_python_2_statement_hides_no_import() {
        assert_eq!(firsts(b"import os\nprint 'x'\nimport sys\n"), ["os", "sys"]);
    }

    #[test]
    fn invalid_utf8_never_panics() {
        assert_eq!(firsts(b"import a\nx = '\xff\xfe'\nimport b\n"), ["a", "b"]);
    }

    #[test]
    fn one_statement_of_many_modules_folds_once() {
        for n in [2_000, 4_000] {
            let body = format!("import {}\n", vec!["a"; n].join(","));
            let (found, cost) = costed(&body);
            assert_eq!(found.len(), 1);
            assert_eq!(found[0].modules.len(), n);
            assert_eq!(cost.folds, 1);
            assert!(cost.decoded_bytes <= 2 * body.len(), "{cost:?} for {} bytes", body.len());
        }
    }

    #[test]
    fn many_statements_fold_once_each() {
        for n in [2_000, 4_000] {
            let body: String = (0..n).map(|i| format!("import m{i}\n")).collect();
            let (found, cost) = costed(&body);
            assert_eq!(found.len(), n);
            assert_eq!(cost.folds, n);
            assert!(cost.decoded_bytes <= 2 * body.len(), "{cost:?} for {} bytes", body.len());
        }
    }

    #[test]
    fn only_import_statements_are_decoded() {
        let mut body: String = (0..4_000).map(|i| format!("x{i} = f(y, z)[0] + 1\n")).collect();
        body.push_str("import a\n");
        let (found, cost) = costed(&body);
        assert_eq!(found.len(), 1);
        assert_eq!(cost.folds, 1);
        assert!(cost.decoded_bytes <= 16, "{cost:?}");
    }

    #[test]
    fn batches_align_with_their_bodies() {
        let bodies: [&[u8]; 3] = [b"import a\n", b"x = 1\n", b"from . import b\nimport c, d\n"];
        let lengths: Vec<usize> = python_imports_batch(&bodies).iter().map(Vec::len).collect();
        assert_eq!(lengths, [1, 0, 2]);
        assert!(python_imports_batch(&[]).is_empty());
    }

    #[test]
    fn empty_and_truncated_bodies_never_panic() {
        assert_eq!(firsts(b""), Vec::<String>::new());
        assert_eq!(firsts(b"from a import (b,"), Vec::<String>::new());
        assert_eq!(firsts(b"import a."), Vec::<String>::new());
        assert_eq!(firsts(b"from . import"), Vec::<String>::new());
        assert_eq!(firsts(b"import a\nfrom b import (c,"), ["a"]);
    }

    #[test]
    fn identifiers_are_returned_as_written_without_nfkc() {
        assert_eq!(shape(&rows("import \u{fb01}le\n")[0]), (vec!["\u{fb01}le"], vec![], 0));
    }

    #[test]
    fn deep_nesting_never_panics() {
        let depth = 10_000;
        let parens = format!("import first\nx = {}1{}\nimport last\n", "(".repeat(depth), ")".repeat(depth));
        assert_eq!(firsts(parens.as_bytes()), ["first", "last"]);
        let unclosed = format!("import first\nx = {}\nimport last\n", "[".repeat(depth));
        assert_eq!(firsts(unclosed.as_bytes()).first().map(String::as_str), Some("first"));
        let blocks_depth = 2_000;
        let mut blocks = String::from("import first\n");
        for i in 0..blocks_depth {
            blocks.push_str(&" ".repeat(i));
            blocks.push_str("if x:\n");
        }
        blocks.push_str(&" ".repeat(blocks_depth));
        blocks.push_str("import deep\n");
        assert_eq!(firsts(blocks.as_bytes()), ["first", "deep"]);
    }
}
