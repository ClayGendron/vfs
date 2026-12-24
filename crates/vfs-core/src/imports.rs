//! Python import statements off the tree-sitter Python tree.
//!
//! One entry point: a UTF-8 Python body in, the places of its import
//! statements out. The grammar worker alone calls it, and keeps one
//! `PythonImportParser` from body to body. A row is one import statement:
//! where it stands, its count of leading dots, and where each identifier of
//! its module paths and imported names stands. The host reads the names and
//! the statement's folded line off its own copy of the body. A plain
//! `import` carries one path per clause and no names; a `from` import
//! carries one path (empty when it names only dots) and its names; a future
//! import is a `from` import of `__future__`. An alias is dropped, and a
//! path is its identifiers, never the raw text.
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
//! by index, and only import statements are read. A changed Python body
//! is parsed here and again by the chunker, and the tree costs about thirty
//! bytes per byte of ordinary source while held, and up to about three
//! hundred for a body of unclosed brackets, as for the chunker's parse of
//! the same body; one parse shared by the chunker and the extractors is the
//! direction that removes the second.

use rayon::prelude::*;
use tree_sitter::{Parser, TreeCursor};

use crate::cuts::{ImportPlaces, Place};
use crate::worker::{Meter, parse};

/// One parser with the Python grammar set; a worker keeps one.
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

/// Import statements in one body, in source order; a parse that stopped at its reads gives none.
pub fn python_imports(parser: &mut PythonImportParser, body: &[u8], meter: &Meter) -> Vec<ImportPlaces> {
    walk(parser, body, meter).0
}

/// Import statements per body parsed in the calling process, in parallel.
pub fn python_imports_batch(bodies: &[&[u8]]) -> Vec<Vec<crate::cuts::PythonImport>> {
    let read = |parser: &mut PythonImportParser, body: &&[u8]| {
        let mut answer = vec![crate::cuts::ROWS];
        crate::cuts::write_imports(&mut answer, &python_imports(parser, body, &Meter::new(usize::MAX)));
        crate::cuts::imports(body, &answer).unwrap_or_default()
    };
    bodies.par_iter().map_init(PythonImportParser::default, read).collect()
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

/// The statements of one body, and how many places were read off them.
///
/// The tree is walked with one `TreeCursor`. An import statement is read
/// in place and never descended into, since none nests inside another. No
/// step calls `Node::parent`, which walks down from the root.
fn walk(parser: &mut PythonImportParser, body: &[u8], meter: &Meter) -> (Vec<ImportPlaces>, usize) {
    let mut rows = Vec::new();
    let mut visited = 0;
    let Some(tree) = parse(&mut parser.parser, body, meter) else {
        return (rows, visited);
    };
    let mut cursor = tree.walk();
    loop {
        let node = cursor.node();
        let descended = if STATEMENT_KINDS.contains(&node.kind()) {
            if !node.has_error() {
                rows.push(read_statement(&mut cursor, body, &mut visited));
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
                return (rows, visited);
            }
        }
    }
}

/// The grammar's three import statement kinds.
const STATEMENT_KINDS: [&str; 3] = ["import_statement", "import_from_statement", "future_import_statement"];

/// The row of the clean statement under the cursor; the cursor ends where it began.
fn read_statement(cursor: &mut TreeCursor<'_>, body: &[u8], visited: &mut usize) -> ImportPlaces {
    let node = cursor.node();
    let plain = node.kind() == "import_statement";
    let mut row = ImportPlaces { statement: place(cursor), plain, dots: 0, paths: Vec::new() };
    for_each_child(cursor, |cursor| match (cursor.field_name(), cursor.node().kind()) {
        (Some("module_name"), "relative_import") => {
            let (dots, module) = relative_module(cursor, body, visited);
            row.dots = dots;
            row.paths.push(module);
        }
        (Some("module_name" | "name"), _) => row.paths.push(clause_path(cursor, visited)),
        // The module of a future import has no field, and `*` has no name.
        (_, "wildcard_import" | "__future__") => row.paths.push(vec![place(cursor)]),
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
fn clause_path(cursor: &mut TreeCursor<'_>, visited: &mut usize) -> Vec<Place> {
    if cursor.node().kind() != "aliased_import" {
        return dotted(cursor, visited);
    }
    let mut path = Vec::new();
    for_each_child(cursor, |cursor| {
        if cursor.field_name() == Some("name") {
            path = dotted(cursor, visited);
        }
    });
    path
}

/// A relative module's dot count and its path, empty when it names only dots.
fn relative_module(cursor: &mut TreeCursor<'_>, body: &[u8], visited: &mut usize) -> (u32, Vec<Place>) {
    let mut dots = 0;
    let mut module = Vec::new();
    for_each_child(cursor, |cursor| match cursor.node().kind() {
        "import_prefix" => {
            dots = body[cursor.node().byte_range()].iter().filter(|&&byte| byte == b'.').count() as u32;
        }
        "dotted_name" => module = dotted(cursor, visited),
        _ => {}
    });
    (dots, module)
}

/// Where a `dotted_name`'s identifiers stand, never its raw text.
fn dotted(cursor: &mut TreeCursor<'_>, visited: &mut usize) -> Vec<Place> {
    let mut path = Vec::new();
    for_each_child(cursor, |cursor| {
        *visited += 1;
        if cursor.node().kind() == "identifier" {
            path.push(place(cursor));
        }
    });
    path
}

fn place(cursor: &TreeCursor<'_>) -> Place {
    let node = cursor.node();
    Place::new(node.start_byte(), node.end_byte())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cuts::{MAX_CONTEXT_CHARS, PythonImport, ROWS, imports, write_imports};

    fn walked(body: &[u8]) -> (Vec<ImportPlaces>, usize) {
        walk(&mut PythonImportParser::default(), body, &Meter::new(usize::MAX))
    }

    /// The rows of a body as the host reads them, through the wire and its check.
    fn rows(body: &str) -> Vec<PythonImport> {
        let mut answer = vec![ROWS];
        write_imports(&mut answer, &walked(body.as_bytes()).0);
        imports(body.as_bytes(), &answer).expect("sound places")
    }

    fn firsts(body: &str) -> Vec<String> {
        rows(body).into_iter().map(|row| row.modules[0].clone()).collect()
    }

    fn shape(row: &PythonImport) -> (Vec<&str>, Vec<&str>, usize) {
        (
            row.modules.iter().map(String::as_str).collect(),
            row.names.iter().map(String::as_str).collect(),
            row.level,
        )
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
        assert_eq!(firsts(body), ["a", "b", "c", "d", "", "g"]);
    }

    #[test]
    fn context_is_the_statement_folded_and_bounded() {
        assert_eq!(rows("from a import (\n    b,\n    c as d,\n)\n")[0].context, "from a import ( b, c as d, )");
        assert_eq!(rows("if x: import a\n")[0].context, "import a");
        let names: Vec<String> = (0..200).map(|i| format!("name_{i}")).collect();
        let body = format!("from a import ({})\n", names.join(", "));
        let found = rows(&body);
        assert_eq!(found[0].names.len(), 200);
        assert_eq!(found[0].context.chars().count(), MAX_CONTEXT_CHARS);
    }

    #[test]
    fn a_statement_with_an_error_is_skipped_and_clean_ones_are_kept() {
        assert_eq!(firsts("import os\nfrom a import (b, c\nimport sys\n"), ["os"]);
        assert_eq!(firsts("import a.\nimport z\n"), Vec::<String>::new());
        assert_eq!(firsts("import os\ndef f(:\n    pass\nimport sys\n"), ["os", "sys"]);
    }

    #[test]
    fn a_python_2_statement_hides_no_import() {
        assert_eq!(firsts("import os\nprint 'x'\nimport sys\n"), ["os", "sys"]);
    }

    #[test]
    fn invalid_utf8_never_panics() {
        let body = b"import a\nx = '\xff\xfe'\nimport b\n";
        let found: Vec<&[u8]> =
            walked(body).0.iter().map(|row| &body[row.paths[0][0].start as usize..row.paths[0][0].end as usize]).collect();
        assert_eq!(found, [b"a", b"b"]);
    }

    #[test]
    fn a_statement_of_many_modules_is_visited_once() {
        for n in [2_000, 4_000] {
            let body = format!("import {}\n", vec!["a"; n].join(","));
            let (found, visited) = walked(body.as_bytes());
            assert_eq!((found.len(), found[0].paths.len(), visited), (1, n, n));
        }
    }

    #[test]
    fn only_import_statements_are_read() {
        let mut body: String = (0..4_000).map(|i| format!("x{i} = f(y, z)[0] + 1\n")).collect();
        body.push_str("import a.b\n");
        let (found, visited) = walked(body.as_bytes());
        // The two identifiers and the dot between them.
        assert_eq!((found.len(), visited), (1, 3));
    }

    /// The shortest forms of a statement and of a path fit eight bytes for each byte of the body, which caps an answer.
    #[test]
    fn a_row_takes_less_than_eight_bytes_a_byte() {
        for body in ["import a", "from.import b", "from a import*", &format!("import a{}", ",b".repeat(500))] {
            let mut answer = Vec::new();
            write_imports(&mut answer, &walked(body.as_bytes()).0);
            assert!(answer.len() > 5 && answer.len() < 5 + 8 * body.len(), "{} for {body:.20}", answer.len());
        }
    }

    #[test]
    fn a_body_past_its_reads_gives_nothing() {
        let (body, meter) = ("import a\n".repeat(2_000), Meter::new(1));
        assert!(python_imports(&mut PythonImportParser::default(), body.as_bytes(), &meter).is_empty());
        assert!(meter.spent_out());
    }

    #[test]
    fn empty_and_truncated_bodies_never_panic() {
        assert_eq!(firsts(""), Vec::<String>::new());
        assert_eq!(firsts("from a import (b,"), Vec::<String>::new());
        assert_eq!(firsts("import a."), Vec::<String>::new());
        assert_eq!(firsts("from . import"), Vec::<String>::new());
        assert_eq!(firsts("import a\nfrom b import (c,"), ["a"]);
    }

    #[test]
    fn identifiers_are_returned_as_written_without_nfkc() {
        assert_eq!(shape(&rows("import \u{fb01}le\n")[0]), (vec!["\u{fb01}le"], vec![], 0));
    }

    #[test]
    fn deep_nesting_never_panics() {
        let depth = 10_000;
        let parens = format!("import first\nx = {}1{}\nimport last\n", "(".repeat(depth), ")".repeat(depth));
        assert_eq!(firsts(&parens), ["first", "last"]);
        let unclosed = format!("import first\nx = {}\nimport last\n", "[".repeat(depth));
        assert_eq!(firsts(&unclosed).first().map(String::as_str), Some("first"));
        let blocks_depth = 2_000;
        let mut blocks = String::from("import first\n");
        for i in 0..blocks_depth {
            blocks.push_str(&" ".repeat(i));
            blocks.push_str("if x:\n");
        }
        blocks.push_str(&" ".repeat(blocks_depth));
        blocks.push_str("import deep\n");
        assert_eq!(firsts(&blocks), ["first", "deep"]);
    }
}
