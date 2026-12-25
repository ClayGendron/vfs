//! Copies vfs-core's chunk.rs, without its inner doc comment and its tests, so the probe runs the engine's own code.
use std::{env, fs, path::PathBuf};

fn main() {
    let source = env::var("VFS_CHUNK_RS").expect("VFS_CHUNK_RS names crates/vfs-core/src/chunk.rs");
    println!("cargo:rerun-if-env-changed=VFS_CHUNK_RS");
    println!("cargo:rerun-if-changed={source}");
    let text = fs::read_to_string(&source).expect("readable");
    let text = text.split("#[cfg(test)]").next().expect("nonempty");
    let kept: Vec<&str> = text.lines().filter(|line| !line.starts_with("//!")).collect();
    let out = PathBuf::from(env::var("OUT_DIR").expect("set")).join("chunk.rs");
    fs::write(out, kept.join("\n")).expect("writable");
}
