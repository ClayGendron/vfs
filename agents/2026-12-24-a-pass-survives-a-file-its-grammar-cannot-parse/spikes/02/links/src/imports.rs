




























use rayon::prelude::*;
use crate::Counted;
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
    let Some(tree) = parser.parser.counted(body) else {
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

