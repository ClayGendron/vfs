//! The rules the crate's own source is held to: it names no host, it can
//! reach no file, process, network, environment, thread or clock, and it
//! holds no unsafe code.
#![allow(
    clippy::unwrap_used,
    clippy::panic,
    clippy::string_slice,
    clippy::arithmetic_side_effects,
    clippy::indexing_slicing
)]

use std::fs;
use std::path::{Path, PathBuf};

fn sources() -> Vec<(PathBuf, String)> {
    let mut out = Vec::new();
    walk(&Path::new(env!("CARGO_MANIFEST_DIR")).join("src"), &mut out);
    assert!(!out.is_empty());
    out
}

fn walk(dir: &Path, out: &mut Vec<(PathBuf, String)>) {
    for entry in fs::read_dir(dir).unwrap() {
        let path = entry.unwrap().path();
        if path.is_dir() {
            walk(&path, out);
        } else if path.extension().is_some_and(|ext| ext == "rs") {
            let text = fs::read_to_string(&path).unwrap();
            out.push((path, text));
        }
    }
}

/// No file in the crate names the first host; host-specific manuals, spellings, and branding
/// enter through `Config`.
#[test]
fn no_identifier_names_the_first_host() {
    for (path, text) in sources() {
        assert!(
            !text.to_lowercase().contains("vfs"),
            "{} names the first host",
            path.display()
        );
    }
}

/// The modules of `std` that reach past the machine.
const FORBIDDEN: &[&str] = &["fs", "process", "net", "env", "thread", "time", "os", "io"];

/// The names a path through `std` reaches, grouped imports included.
fn std_paths(code: &str) -> Vec<String> {
    let mut found = Vec::new();
    let mut rest = code;
    while let Some(at) = rest.find("std::") {
        let after = &rest[at + 5..];
        if let Some(group) = after.strip_prefix('{') {
            let end = group.find('}').unwrap_or(group.len());
            for item in group[..end].split(',') {
                let name = item
                    .trim()
                    .split(|c: char| !c.is_alphanumeric() && c != '_')
                    .next()
                    .unwrap_or("");
                found.push(name.to_owned());
            }
        } else {
            let name: String = after
                .chars()
                .take_while(|c| c.is_alphanumeric() || *c == '_')
                .collect();
            found.push(name);
        }
        rest = &rest[at + 5..];
    }
    found
}

#[test]
fn nothing_reaches_past_the_machine() {
    for (path, text) in sources() {
        let code: String = text
            .lines()
            .filter(|line| !line.trim_start().starts_with("//"))
            .collect::<Vec<_>>()
            .join("\n");
        for name in std_paths(&code) {
            assert!(
                !FORBIDDEN.contains(&name.as_str()),
                "{} reaches std::{name}",
                path.display()
            );
        }
        for token in [
            "fs::File",
            "process::Command",
            "TcpStream",
            "UdpSocket",
            "SystemTime",
            "Instant::",
            "thread_local!",
            "extern crate",
        ] {
            assert!(!code.contains(token), "{} uses {token}", path.display());
        }
    }
}

#[test]
fn the_rule_sees_a_grouped_import() {
    assert_eq!(
        std_paths("use std::{env as _e, fs as _f, process as _p};"),
        vec!["env", "fs", "process"]
    );
    assert_eq!(std_paths("let x = std::fs::read(p);"), vec!["fs"]);
}

#[test]
fn the_crate_holds_no_unsafe_code() {
    for (path, text) in sources() {
        let code: String = text
            .lines()
            .filter(|line| !line.trim_start().starts_with("//"))
            .collect();
        assert!(
            !code.contains("unsafe"),
            "{} holds unsafe code",
            path.display()
        );
    }
    let manifest =
        fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join("Cargo.toml")).unwrap();
    assert!(manifest.contains("unsafe_code = \"forbid\""));
}

#[test]
fn the_crate_has_no_dependencies() {
    let manifest =
        fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join("Cargo.toml")).unwrap();
    let deps = manifest
        .split("[dependencies]")
        .nth(1)
        .unwrap()
        .split('[')
        .next()
        .unwrap();
    assert!(
        deps.trim().is_empty(),
        "the crate declares dependencies: {deps}"
    );
}

/// Top-level module layer rank: dependencies must strictly point downward (`target < source`).
fn layer_rank(module: &str) -> Option<u8> {
    match module {
        "syntax" | "specs" => Some(0),
        "manuals" => Some(1),
        "machine" => Some(2),
        "programs" => Some(3),
        "host" => Some(4),
        _ => None,
    }
}

/// Production source lines only (excluding `//` comments and trailing top-level `#[cfg(test)]` modules).
fn production_code(text: &str) -> String {
    let mut out = Vec::new();
    for line in text.lines() {
        if line.starts_with("#[cfg(test)]") {
            break;
        }
        if !line.trim_start().starts_with("//") {
            out.push(line);
        }
    }
    out.join("\n")
}

/// Extract every `crate::<module>` top-level module name referenced in `code`.
fn crate_imports(code: &str) -> Vec<String> {
    let mut found = Vec::new();
    let mut rest = code;
    while let Some(at) = rest.find("crate::") {
        let after = &rest[at + 7..];
        if let Some(group) = after.strip_prefix('{') {
            let end = group.find('}').unwrap_or(group.len());
            for item in group[..end].split(',') {
                let name = item
                    .trim()
                    .split(|c: char| !c.is_alphanumeric() && c != '_')
                    .next()
                    .unwrap_or("");
                if !name.is_empty() {
                    found.push(name.to_owned());
                }
            }
        } else {
            let name: String = after
                .chars()
                .take_while(|c| c.is_alphanumeric() || *c == '_')
                .collect();
            if !name.is_empty() {
                found.push(name);
            }
        }
        rest = after;
    }
    found
}

#[test]
fn modules_form_a_strict_acyclic_dag() {
    let src_root = Path::new(env!("CARGO_MANIFEST_DIR")).join("src");
    let mut violations = Vec::new();
    for (path, text) in sources() {
        let rel = path.strip_prefix(&src_root).unwrap();
        let Some(first) = rel.components().next() else {
            continue;
        };
        let owner = first.as_os_str().to_str().unwrap().trim_end_matches(".rs");
        let Some(owner_rank) = layer_rank(owner) else {
            continue;
        };
        let code = production_code(&text);
        for target in crate_imports(&code) {
            if target == owner {
                continue;
            }
            if let Some(target_rank) = layer_rank(&target)
                && target_rank >= owner_rank
            {
                violations.push(format!(
                    "{} (layer {owner_rank}) imports crate::{target} (layer {target_rank})",
                    rel.display()
                ));
            }
        }
    }
    assert!(
        violations.is_empty(),
        "module layer violations:\n{}",
        violations.join("\n")
    );
}

#[test]
fn production_code_scans_past_indented_cfg_test_fields() {
    let sample = "struct Hub {\n    #[cfg(test)]\n    pub field: bool,\n}\nuse crate::programs::run;\n#[cfg(test)]\nmod tests {\n    use crate::programs::NAMES;\n}\n";
    let code = production_code(sample);
    assert!(
        crate_imports(&code).iter().any(|m| m == "programs"),
        "indented #[cfg(test)] truncated production scan:\n{code}"
    );
    assert!(
        !code.contains("NAMES"),
        "top-level #[cfg(test)] module should still be excluded"
    );
    let io_text =
        fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join("src/machine/io.rs"))
            .unwrap();
    let io_code = production_code(&io_text);
    assert!(
        io_code.contains("impl Hub"),
        "machine/io.rs production scan stopped before impl Hub"
    );
}

#[test]
fn every_source_file_has_a_module_doc() {
    let src_root = Path::new(env!("CARGO_MANIFEST_DIR")).join("src");
    let mut missing = Vec::new();
    for (path, text) in sources() {
        let first = text.lines().next().unwrap_or("");
        if !first.starts_with("//!") {
            let rel = path.strip_prefix(&src_root).unwrap();
            missing.push(rel.display().to_string());
        }
    }
    assert!(
        missing.is_empty(),
        "Rust source files missing //! module doc:\n{}",
        missing.join("\n")
    );
}
