//! SPIKE: the same worker as a program of its own, for its size and its start.
fn main() {
    let n: Vec<usize> = std::env::args().skip(1).map(|a| a.parse().expect("a number")).collect();
    vfs_core::worker::serve(25, n[0], n[1], n[2])
}
