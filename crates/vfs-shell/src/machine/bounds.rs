//! The intervals of the `timeout`s a shell runs under.
//!
//! A `timeout` opens a bound on the shell that runs its command; the command's fork copies
//! the list, so the bound reaches the command and everything it starts, and never a sibling
//! pipeline stage. Each bound is shared among the copies, so a wait spent in a child is spent
//! for every bound above it, and a bound a child reached is seen by the `timeout` that opened it.
//!
//! ```text
//! timeout 3 xargs -n1 sleep <<< '1 1 1 1'
//!   bound 3000 ── xargs's fork ── sleep 1 (left 2000) ── sleep 1 (1000) ── sleep 1 (0, reached)
//! ```
//!
//! A call the host runs, a script or a tool started through `exec`, is handed what the tightest
//! bound has left, and the time it took, read on the host's clock, is spent from every bound.

use std::cell::Cell;
use std::rc::Rc;

/// The open bounds of one shell, outermost first.
#[derive(Clone, Debug, Default)]
pub struct Bounds(Vec<Rc<Bound>>);

/// One open `timeout`: the milliseconds its command may still wait, and whether a wait was cut
/// at it.
#[derive(Debug)]
pub struct Bound {
    left: Cell<u64>,
    reached: Cell<bool>,
}

impl Bound {
    /// Whether a wait under this bound was cut short at it.
    pub fn reached(&self) -> bool {
        self.reached.get()
    }
}

impl Bounds {
    /// Open a bound of `millis` for the command this shell runs next.
    pub fn open(&mut self, millis: u64) -> Rc<Bound> {
        let bound = Rc::new(Bound {
            left: Cell::new(millis),
            reached: Cell::new(false),
        });
        self.0.push(Rc::clone(&bound));
        bound
    }

    /// Close the innermost bound, once its command has ended.
    pub fn close(&mut self) {
        self.0.pop();
    }

    /// The part of a wait of `millis` the bounds allow.
    pub fn allowed(&self, millis: u64) -> u64 {
        self.0
            .iter()
            .map(|bound| bound.left.get())
            .fold(millis, u64::min)
    }

    /// Spend a wait of `asked` milliseconds out of one of `millis`, marking each bound it ended at.
    pub fn spend(&self, asked: u64, millis: u64) {
        for bound in &self.0 {
            let left = bound.left.get().saturating_sub(asked);
            bound.left.set(left);
            if left == 0 && asked < millis {
                bound.reached.set(true);
            }
        }
    }

    /// Whether any bound this shell runs under has been reached: nothing more should start.
    pub fn reached(&self) -> bool {
        self.0.iter().any(|bound| bound.reached())
    }

    /// Remaining milliseconds on the tightest open `timeout` bound, or `None` when unbounded.
    pub fn min_left(&self) -> Option<u64> {
        self.0.iter().map(|bound| bound.left.get()).min()
    }

    /// Spend `elapsed_ms` a call the host ran took, and mark each bound it left nothing of reached:
    /// once a bound is spent, no further call is started under it.
    pub fn charge(&self, elapsed_ms: u64) {
        for bound in &self.0 {
            let left = bound.left.get().saturating_sub(elapsed_ms);
            bound.left.set(left);
            if left == 0 {
                bound.reached.set(true);
            }
        }
    }
}
