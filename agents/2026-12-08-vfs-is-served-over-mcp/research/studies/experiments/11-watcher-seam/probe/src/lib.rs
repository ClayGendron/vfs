//! A probe of the seam a folder watcher would cross: notify 9 behind a pyo3 class.
//!
//! notify's thread runs the callback, which drops left-out names, sorts what is
//! left into paths and subtrees, and fills a bounded set. One Python thread sits
//! in `next`, off the interpreter lock, until the set holds something or the
//! watch is closed. Nothing here is the build's code: it is the smallest thing
//! that answers whether the shape works.

use pyo3::prelude::*;

#[cfg(feature = "watch")]
mod watch {
    use std::collections::{BTreeSet, HashSet};
    use std::path::{Component, Path, PathBuf};
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::sync::{Arc, Condvar, Mutex};
    use std::time::Duration;

    use notify::event::{EventKind, ModifyKind};
    use notify::{Config, ErrorKind, EventKindMask, PathOp, RecommendedWatcher, Watcher};
    use pyo3::exceptions::PyOSError;
    use pyo3::prelude::*;

    #[derive(Default)]
    struct Pending {
        paths: HashSet<PathBuf>,
        subtrees: HashSet<PathBuf>,
        lost: bool,
        kept: bool,
        closed: bool,
        errors: Vec<String>,
    }

    struct Shared {
        pending: Mutex<Pending>,
        ready: Condvar,
        events: AtomicU64,
        dropped: AtomicU64,
        stats: AtomicU64,
    }

    struct Filter {
        root: PathBuf,
        drop_names: Vec<String>,
        drop_prefixes: Vec<String>,
        keep: Vec<PathBuf>,
        capacity: usize,
    }

    enum Verdict {
        Drop,
        Keep,
        Take(PathBuf),
    }

    impl Filter {
        fn judge(&self, path: &Path) -> Verdict {
            let Ok(relative) = path.strip_prefix(&self.root) else {
                return Verdict::Drop;
            };
            if self.keep.iter().any(|kept| kept == relative) {
                return Verdict::Keep;
            }
            for component in relative.components() {
                let Component::Normal(name) = component else {
                    return Verdict::Drop;
                };
                let name = name.to_string_lossy();
                if self.drop_names.iter().any(|n| *n == name) || self.drop_prefixes.iter().any(|p| name.starts_with(p.as_str())) {
                    return Verdict::Drop;
                }
            }
            Verdict::Take(relative.to_path_buf())
        }
    }

    #[pyclass(frozen)]
    pub struct FolderWatch {
        shared: Arc<Shared>,
        watcher: Mutex<Option<RecommendedWatcher>>,
        watched: Mutex<BTreeSet<PathBuf>>,
        root: PathBuf,
    }

    #[pymethods]
    impl FolderWatch {
        #[new]
        #[pyo3(signature = (root, *, drop_names, drop_prefixes, keep, capacity, stall_us = 0))]
        fn new(
            root: PathBuf,
            drop_names: Vec<String>,
            drop_prefixes: Vec<String>,
            keep: Vec<PathBuf>,
            capacity: usize,
            stall_us: u64,
        ) -> PyResult<Self> {
            let shared = Arc::new(Shared {
                pending: Mutex::new(Pending::default()),
                ready: Condvar::new(),
                events: AtomicU64::new(0),
                dropped: AtomicU64::new(0),
                stats: AtomicU64::new(0),
            });
            let filter = Filter { root: root.clone(), drop_names, drop_prefixes, keep, capacity };
            let sink = Arc::clone(&shared);
            let handler = move |outcome: notify::Result<notify::Event>| {
                sink.events.fetch_add(1, Ordering::Relaxed);
                // Probe only: a slow reader, to make the kernel's queue overflow on purpose.
                if stall_us > 0 {
                    std::thread::sleep(Duration::from_micros(stall_us));
                }
                let event = match outcome {
                    Ok(event) => event,
                    Err(error) => {
                        let mut pending = sink.pending.lock().expect("pending poisoned");
                        pending.lost = true;
                        pending.errors.push(format!("{error:?}"));
                        sink.ready.notify_one();
                        return;
                    }
                };
                let mut lost = event.need_rescan();
                let mut kept = false;
                let mut paths = Vec::new();
                let mut subtrees = Vec::new();
                let names = matches!(event.kind, EventKind::Create(_) | EventKind::Modify(ModifyKind::Name(_)));
                let removes = matches!(event.kind, EventKind::Remove(_));
                for path in &event.paths {
                    match filter.judge(path) {
                        Verdict::Drop => {
                            sink.dropped.fetch_add(1, Ordering::Relaxed);
                        }
                        Verdict::Keep => kept = true,
                        Verdict::Take(relative) => {
                            if removes {
                                paths.push(relative);
                                continue;
                            }
                            sink.stats.fetch_add(1, Ordering::Relaxed);
                            let directory = std::fs::symlink_metadata(path).map(|m| m.is_dir()).unwrap_or(false);
                            match (directory, names, event.need_rescan()) {
                                (true, true, _) | (true, _, true) => subtrees.push(relative),
                                (true, false, false) => {
                                    sink.dropped.fetch_add(1, Ordering::Relaxed);
                                }
                                (false, _, _) => paths.push(relative),
                            }
                        }
                    }
                }
                if event.need_rescan() && !subtrees.is_empty() {
                    lost = false;
                }
                if !lost && !kept && paths.is_empty() && subtrees.is_empty() {
                    return;
                }
                let mut pending = sink.pending.lock().expect("pending poisoned");
                pending.lost |= lost;
                pending.kept |= kept;
                pending.paths.extend(paths);
                pending.subtrees.extend(subtrees);
                if pending.paths.len() + pending.subtrees.len() > filter.capacity {
                    pending.paths.clear();
                    pending.subtrees.clear();
                    pending.lost = true;
                }
                sink.ready.notify_one();
            };
            let config = Config::default().with_event_kinds(EventKindMask::CORE);
            let watcher = RecommendedWatcher::new(handler, config).map_err(|e| PyOSError::new_err(format!("{e:?}")))?;
            Ok(Self { shared, watcher: Mutex::new(Some(watcher)), watched: Mutex::new(BTreeSet::new()), root })
        }

        /// Watch each directory, itself and not what is below it. Returns how many
        /// were placed and, when one could not be, the kind of the refusal.
        fn add(&self, py: Python<'_>, directories: Vec<PathBuf>) -> (usize, Option<String>) {
            py.detach(|| {
                let mut guard = self.watcher.lock().expect("watcher poisoned");
                let Some(watcher) = guard.as_mut() else {
                    return (0, Some("closed".to_owned()));
                };
                let total = directories.len();
                let ops = directories.iter().map(|d| PathOp::watch_non_recursive(self.root.join(d))).collect();
                let (placed, refusal) = match watcher.update_paths(ops) {
                    Ok(()) => (total, None),
                    Err(error) => {
                        let kind = match &error.source.kind {
                            ErrorKind::MaxFilesWatch => "limit".to_owned(),
                            ErrorKind::PathNotFound => "gone".to_owned(),
                            other => format!("{other:?}"),
                        };
                        let undone = error.remaining.len() + usize::from(error.origin.is_some());
                        (total - undone, Some(kind))
                    }
                };
                let mut watched = self.watched.lock().expect("watched poisoned");
                watched.extend(directories.into_iter().take(placed));
                (placed, refusal)
            })
        }

        /// Stop watching each directory and every watched directory below it.
        fn remove(&self, py: Python<'_>, directories: Vec<PathBuf>) -> usize {
            py.detach(|| {
                let mut guard = self.watcher.lock().expect("watcher poisoned");
                let Some(watcher) = guard.as_mut() else {
                    return 0;
                };
                let mut watched = self.watched.lock().expect("watched poisoned");
                let mut gone = Vec::new();
                for directory in &directories {
                    gone.extend(watched.iter().filter(|w| w.starts_with(directory)).cloned());
                }
                for path in &gone {
                    watched.remove(path);
                    let _ = watcher.unwatch(&self.root.join(path));
                }
                gone.len()
            })
        }

        /// Block, off the interpreter lock, until something is pending or the watch
        /// is closed; then wait `linger_ms` more so that a burst arrives as one batch.
        fn next(&self, py: Python<'_>, linger_ms: u64) -> (Vec<PathBuf>, Vec<PathBuf>, bool, bool, bool, Vec<String>) {
            py.detach(|| {
                let shared = &self.shared;
                let mut pending = shared.pending.lock().expect("pending poisoned");
                while !pending.closed && !pending.lost && !pending.kept && pending.paths.is_empty() && pending.subtrees.is_empty() {
                    pending = shared.ready.wait(pending).expect("pending poisoned");
                }
                if !pending.closed && linger_ms > 0 {
                    let (guard, _) = shared
                        .ready
                        .wait_timeout_while(pending, Duration::from_millis(linger_ms), |p| !p.closed)
                        .expect("pending poisoned");
                    pending = guard;
                }
                let taken = std::mem::take(&mut *pending);
                pending.closed = taken.closed;
                (
                    taken.paths.into_iter().collect(),
                    taken.subtrees.into_iter().collect(),
                    taken.lost,
                    taken.kept,
                    taken.closed,
                    taken.errors,
                )
            })
        }

        /// Drop the watcher, which ends notify's thread, and wake a caller in `next`.
        fn close(&self, py: Python<'_>) {
            py.detach(|| {
                let watcher = self.watcher.lock().expect("watcher poisoned").take();
                drop(watcher);
                let mut pending = self.shared.pending.lock().expect("pending poisoned");
                pending.closed = true;
                self.shared.ready.notify_all();
            });
        }

        /// (events the callback saw, paths it dropped, stats it made, directories watched).
        fn counts(&self) -> (u64, u64, u64, usize) {
            (
                self.shared.events.load(Ordering::Relaxed),
                self.shared.dropped.load(Ordering::Relaxed),
                self.shared.stats.load(Ordering::Relaxed),
                self.watched.lock().expect("watched poisoned").len(),
            )
        }
    }
}

#[pymodule(name = "watchprobe")]
fn probe_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    #[cfg(feature = "watch")]
    m.add_class::<watch::FolderWatch>()?;
    m.add("WATCH", cfg!(feature = "watch"))?;
    Ok(())
}
