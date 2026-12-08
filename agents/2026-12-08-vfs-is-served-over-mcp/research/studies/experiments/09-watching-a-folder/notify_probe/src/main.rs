//! Probe: what the `notify` crate reports on Linux for one watched folder.
//!
//! Usage: notify_probe <root> <handler_sleep_micros> <seconds> <print_limit>
//!
//! Watches <root> recursively with the recommended watcher, prints the first
//! <print_limit> events one per line, sleeps <handler_sleep_micros> inside the
//! handler for each event (a slow consumer), and after <seconds> prints a tally.

use std::collections::BTreeMap;
use std::path::Path;
use std::sync::{Arc, Mutex};
use std::thread::sleep;
use std::time::Duration;

use notify::{Config, Event, RecommendedWatcher, RecursiveMode, Watcher};

#[derive(Default)]
struct Tally {
    by_kind: BTreeMap<String, u64>,
    events: u64,
    rescans: u64,
    pathless: u64,
    errors: u64,
    printed: u64,
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let root = args[1].clone();
    let handler_sleep = Duration::from_micros(args[2].parse().expect("micros"));
    let seconds: u64 = args[3].parse().expect("seconds");
    let print_limit: u64 = args[4].parse().expect("print limit");

    let tally = Arc::new(Mutex::new(Tally::default()));
    let shared = Arc::clone(&tally);
    let prefix = root.clone();
    let handler = move |result: notify::Result<Event>| {
        let mut tally = shared.lock().expect("tally");
        match result {
            Ok(event) => {
                tally.events += 1;
                let kind = format!("{:?}", event.kind);
                *tally.by_kind.entry(kind.clone()).or_insert(0) += 1;
                if event.need_rescan() {
                    tally.rescans += 1;
                }
                if event.paths.is_empty() {
                    tally.pathless += 1;
                }
                if tally.printed < print_limit || event.need_rescan() {
                    tally.printed += 1;
                    let paths: Vec<String> = event
                        .paths
                        .iter()
                        .map(|p| p.strip_prefix(&prefix).unwrap_or(p).display().to_string())
                        .collect();
                    println!("event kind={kind} paths={paths:?} rescan={}", event.need_rescan());
                }
            }
            Err(error) => {
                tally.errors += 1;
                println!("error {error:?}");
            }
        }
        drop(tally);
        if !handler_sleep.is_zero() {
            sleep(handler_sleep);
        }
    };

    let mut watcher = RecommendedWatcher::new(handler, Config::default()).expect("watcher");
    watcher.watch(Path::new(&root), RecursiveMode::Recursive).expect("watch");
    println!("ready");
    sleep(Duration::from_secs(seconds));
    drop(watcher);

    let tally = tally.lock().expect("tally");
    println!(
        "tally events={} rescans={} pathless={} errors={}",
        tally.events, tally.rescans, tally.pathless, tally.errors
    );
    for (kind, count) in &tally.by_kind {
        println!("tally kind={kind} count={count}");
    }
}
