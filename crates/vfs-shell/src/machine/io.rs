//! The hub every part of a running line shares: the requests it has asked
//! and the replies it has been given, its pipes, its output, its counted
//! bytes and its slice. A future here never wakes anything: the machine
//! polls until nothing moves, so a pending future is simply polled again.

use std::cell::RefCell;
use std::collections::{BTreeMap, VecDeque};
use std::future::Future;
use std::pin::Pin;
use std::rc::Rc;
use std::task::{Context, Poll};

use super::{Fatal, HostError, Reply, Request, RequestKey};

/// Bytes a pipe holds before its writer waits.
pub const PIPE_CAPACITY: usize = 64 * 1024;

/// Which stream of the line's own output a chunk belongs to.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Stream {
    Stdout,
    Stderr,
}

/// Output, requests, and pipeline statuses drained at the end of one machine step.
pub struct StepBatch {
    pub output: Vec<(Stream, Vec<u8>)>,
    pub requests: Vec<(RequestKey, Request)>,
    pub statuses: Vec<Vec<i32>>,
}

/// Pending host requests, in-flight keys, and received replies.
#[derive(Default)]
struct TransportState {
    requests: Vec<(RequestKey, Request)>,
    outstanding: BTreeMap<RequestKey, ()>,
    replies: BTreeMap<RequestKey, Reply>,
}

/// In-flight terminal plain `cat` output state used to disqualify concurrent stdout interleaving.
struct ActiveTerminal {
    overlapped: bool,
    writing: bool,
}

/// Buffered stdout/stderr chunks, output byte budget, and step progress flag.
struct OutputState {
    chunks: Vec<(Stream, Vec<u8>)>,
    written: u64,
    stdout_written: u64,
    limit: u64,
    progress: bool,
    terminal: Option<super::TerminalSpan>,
    active_terminal: Option<ActiveTerminal>,
    /// Where the line ended, set once by a line that ran to its end.
    end: Option<super::EndState>,
}

/// Memory, execution slice, loop, verb-call budgets, cancellation, and latched fatal state.
struct BudgetState {
    memory_used: usize,
    memory_limit: usize,
    ticks: u64,
    slice_end: u64,
    slice: u64,
    yielded: bool,
    loop_iterations: u64,
    loop_limit: u64,
    verb_calls: u64,
    verb_limit: u64,
    cancelled: bool,
    fatal: Option<Fatal>,
    probe: Option<Box<dyn FnMut() -> bool>>,
}

/// Open file writers, background job exit statuses, top-level pipeline statuses, and write refusals.
#[derive(Default)]
struct JobState {
    writers: Vec<std::rc::Weak<RefCell<super::files::FileWriter>>>,
    job_status: BTreeMap<u32, Option<i32>>,
    statuses: Vec<Vec<i32>>,
    refusals: Vec<(String, super::HostError)>,
}

pub struct Hub {
    transport: TransportState,
    output: OutputState,
    budgets: BudgetState,
    jobs: JobState,
    /// The most bytes any pipe held after a write, and whether a write found a pipe full.
    #[cfg(test)]
    pub pipe_peak: usize,
    #[cfg(test)]
    pub pipe_blocked: bool,
}

pub type HubRef = Rc<RefCell<Hub>>;

impl Hub {
    pub fn new(memory_limit: usize, slice: u64, loop_limit: u64) -> Hub {
        Hub {
            transport: TransportState::default(),
            output: OutputState {
                chunks: Vec::new(),
                written: 0,
                stdout_written: 0,
                limit: u64::MAX,
                progress: false,
                terminal: None,
                active_terminal: None,
                end: None,
            },
            budgets: BudgetState {
                memory_used: 0,
                memory_limit,
                ticks: 0,
                slice_end: slice,
                slice,
                yielded: false,
                loop_iterations: 0,
                loop_limit,
                verb_calls: 0,
                verb_limit: u64::MAX,
                cancelled: false,
                fatal: None,
                probe: None,
            },
            jobs: JobState::default(),
            #[cfg(test)]
            pipe_peak: 0,
            #[cfg(test)]
            pipe_blocked: false,
        }
    }

    // -- budgets & lifecycle -------------------------------------------------

    pub fn set_output_limit(&mut self, limit: u64) {
        self.output.limit = limit;
    }

    pub fn set_verb_limit(&mut self, limit: u64) {
        self.budgets.verb_limit = limit;
    }

    pub fn set_probe(&mut self, probe: Box<dyn FnMut() -> bool>) {
        self.budgets.probe = Some(probe);
    }

    pub fn cancel(&mut self) {
        self.budgets.cancelled = true;
    }

    pub fn is_cancelled(&self) -> bool {
        self.budgets.cancelled
    }

    pub fn fatal(&self) -> Option<Fatal> {
        self.budgets.fatal.clone()
    }

    pub fn latch_fatal(&mut self, fatal: Fatal) {
        self.budgets.fatal.get_or_insert(fatal);
    }

    pub fn memory_used(&self) -> usize {
        self.budgets.memory_used
    }

    /// Count `bytes` more held, or refuse when the budget would be passed.
    pub fn charge(&mut self, bytes: usize) -> Result<(), Fatal> {
        let used = self.budgets.memory_used.saturating_add(bytes);
        if used > self.budgets.memory_limit {
            return Err(Fatal::Budget(
                super::BudgetKey::MemoryBytes,
                self.budgets.memory_limit as u64,
            ));
        }
        self.budgets.memory_used = used;
        Ok(())
    }

    pub fn release(&mut self, bytes: usize) {
        self.budgets.memory_used = self.budgets.memory_used.saturating_sub(bytes);
    }

    /// Whether `bytes` more would fit, without counting them.
    pub fn fits(&self, bytes: usize) -> Result<(), Fatal> {
        if self.budgets.memory_used.saturating_add(bytes) > self.budgets.memory_limit {
            return Err(Fatal::Budget(
                super::BudgetKey::MemoryBytes,
                self.budgets.memory_limit as u64,
            ));
        }
        Ok(())
    }

    pub fn tick(&mut self) {
        self.budgets.ticks = self.budgets.ticks.saturating_add(1);
    }

    pub fn count_iteration(&mut self) -> Result<(), Fatal> {
        self.budgets.loop_iterations = self.budgets.loop_iterations.saturating_add(1);
        if self.budgets.loop_iterations > self.budgets.loop_limit {
            return Err(Fatal::Budget(
                super::BudgetKey::LoopIterations,
                self.budgets.loop_limit,
            ));
        }
        Ok(())
    }

    // -- output & stepping ---------------------------------------------------

    pub fn stdout_written(&self) -> u64 {
        self.output.stdout_written
    }

    pub fn clear_terminal(&mut self) {
        self.output.terminal = None;
        self.output.active_terminal = None;
    }

    pub fn begin_terminal(&mut self) {
        self.output.terminal = None;
        self.output.active_terminal = Some(ActiveTerminal {
            overlapped: false,
            writing: false,
        });
    }

    pub fn set_terminal_writing(&mut self, writing: bool) {
        if let Some(active) = &mut self.output.active_terminal {
            active.writing = writing;
        }
    }

    pub fn abort_terminal(&mut self) {
        self.clear_terminal();
    }

    pub fn finish_terminal(&mut self, open: RequestKey, start: u64) {
        let Some(active) = self.output.active_terminal.take() else {
            return;
        };
        if !active.overlapped {
            self.output.terminal = Some(super::TerminalSpan {
                open,
                start,
                end: self.output.stdout_written,
            });
        }
    }

    pub fn take_terminal(&mut self) -> Option<super::TerminalSpan> {
        self.output.terminal.take()
    }

    pub fn set_end(&mut self, end: super::EndState) {
        self.output.end = Some(end);
    }

    pub fn take_end(&mut self) -> Option<super::EndState> {
        self.output.end.take()
    }

    pub fn emit(&mut self, stream: Stream, bytes: &[u8]) -> Result<(), Fatal> {
        if bytes.is_empty() {
            return Ok(());
        }
        self.output.written = self.output.written.saturating_add(bytes.len() as u64);
        if self.output.written > self.output.limit {
            return Err(Fatal::Budget(
                super::BudgetKey::OutputBytes,
                self.output.limit,
            ));
        }
        self.charge(bytes.len())?;
        if stream == Stream::Stdout {
            self.output.stdout_written = self
                .output
                .stdout_written
                .saturating_add(bytes.len() as u64);
            let is_terminal_writer = self
                .output
                .active_terminal
                .as_ref()
                .is_some_and(|active| active.writing);
            if !is_terminal_writer {
                self.output.terminal = None;
                if let Some(active) = &mut self.output.active_terminal {
                    active.overlapped = true;
                }
            }
        }
        self.output.progress = true;
        if let Some((last, buffer)) = self.output.chunks.last_mut()
            && *last == stream
        {
            buffer.extend_from_slice(bytes);
            return Ok(());
        }
        self.output.chunks.push((stream, bytes.to_vec()));
        Ok(())
    }

    pub fn clear_progress(&mut self) {
        self.output.progress = false;
    }

    pub fn has_progress(&self) -> bool {
        self.output.progress
    }

    pub fn is_yielded(&self) -> bool {
        self.budgets.yielded
    }

    pub fn has_pending_requests(&self) -> bool {
        !self.transport.requests.is_empty()
    }

    pub fn has_outstanding(&self) -> bool {
        !self.transport.outstanding.is_empty()
    }

    pub fn begin_step(&mut self, replies: Vec<(RequestKey, Reply)>) {
        for (key, reply) in replies {
            if self.transport.outstanding.contains_key(&key) {
                self.transport.replies.insert(key, reply);
            }
        }
        self.budgets.slice_end = self.budgets.ticks.saturating_add(self.budgets.slice);
        self.budgets.yielded = false;
    }

    #[cfg(test)]
    pub fn deliver_reply_unchecked(&mut self, key: RequestKey, reply: Reply) {
        self.transport.replies.insert(key, reply);
    }

    pub fn finish_step(&mut self) -> StepBatch {
        let output = std::mem::take(&mut self.output.chunks);
        let released: usize = output.iter().map(|(_, bytes)| bytes.len()).sum();
        self.release(released);
        let requests = std::mem::take(&mut self.transport.requests);
        let statuses = std::mem::take(&mut self.jobs.statuses);
        let held: usize = statuses
            .iter()
            .map(|entry| super::status_bytes(entry))
            .sum();
        self.release(held);
        StepBatch {
            output,
            requests,
            statuses,
        }
    }

    // -- writers, jobs, and pipeline statuses --------------------------------

    pub fn register_writer(&mut self, writer: std::rc::Weak<RefCell<super::files::FileWriter>>) {
        self.jobs.writers.retain(|weak| weak.strong_count() > 0);
        self.jobs.writers.push(writer);
    }

    pub fn live_writers(&self) -> Vec<Rc<RefCell<super::files::FileWriter>>> {
        self.jobs
            .writers
            .iter()
            .filter_map(std::rc::Weak::upgrade)
            .collect()
    }

    pub fn push_refusal(&mut self, path: String, error: super::HostError) {
        self.jobs.refusals.push((path, error));
    }

    pub fn take_refusals(&mut self) -> Vec<(String, super::HostError)> {
        std::mem::take(&mut self.jobs.refusals)
    }

    pub fn push_status(&mut self, entry: Vec<i32>) {
        self.jobs.statuses.push(entry);
    }

    pub fn register_job(&mut self, pid: u32) {
        self.jobs.job_status.insert(pid, None);
    }

    pub fn finish_job(&mut self, pid: u32, status: i32) {
        self.jobs.job_status.insert(pid, Some(status));
    }

    pub fn has_job(&self, pid: u32) -> bool {
        self.jobs.job_status.contains_key(&pid)
    }

    pub fn job_status(&self, pid: u32) -> Option<i32> {
        self.jobs.job_status.get(&pid).copied().flatten()
    }
}

// ---------------------------------------------------------------------------
// Host calls and the slice
// ---------------------------------------------------------------------------

/// Ask the host for something, and wait for its reply.
pub fn host_call(hub: &HubRef, key: RequestKey, request: Request) -> HostCall {
    HostCall {
        hub: Rc::clone(hub),
        key,
        request: Some(request),
    }
}

pub struct HostCall {
    hub: HubRef,
    key: RequestKey,
    request: Option<Request>,
}

impl Future for HostCall {
    type Output = Result<Reply, Fatal>;

    fn poll(self: Pin<&mut Self>, _cx: &mut Context<'_>) -> Poll<Self::Output> {
        let this = self.get_mut();
        let mut hub = this.hub.borrow_mut();
        if let Some(fatal) = hub.budgets.fatal.clone() {
            return Poll::Ready(Err(fatal));
        }
        if let Some(request) = this.request.take() {
            if request.names_empty_path() {
                return Poll::Ready(Ok(Reply::Error(HostError::NotFound)));
            }
            if request.is_counted() {
                if hub.budgets.verb_calls >= hub.budgets.verb_limit {
                    let spent = Fatal::Budget(super::BudgetKey::VerbCalls, hub.budgets.verb_limit);
                    hub.budgets.fatal = Some(spent.clone());
                    return Poll::Ready(Err(spent));
                }
                hub.budgets.verb_calls = hub.budgets.verb_calls.saturating_add(1);
            }
            hub.transport.outstanding.insert(this.key.clone(), ());
            hub.transport.requests.push((this.key.clone(), request));
            hub.output.progress = true;
            return Poll::Pending;
        }
        match hub.transport.replies.remove(&this.key) {
            Some(reply) => {
                hub.transport.outstanding.remove(&this.key);
                hub.output.progress = true;
                Poll::Ready(Ok(reply))
            }
            None => Poll::Pending,
        }
    }
}

impl Drop for HostCall {
    fn drop(&mut self) {
        if self.request.is_none()
            && let Ok(mut hub) = self.hub.try_borrow_mut()
        {
            hub.transport.outstanding.remove(&self.key);
            hub.transport.replies.remove(&self.key);
        }
    }
}

/// A point where a long run hands control back when its slice is spent.
pub fn checkpoint(hub: &HubRef) -> Checkpoint {
    Checkpoint {
        hub: Rc::clone(hub),
        waited: false,
    }
}

pub struct Checkpoint {
    hub: HubRef,
    waited: bool,
}

impl Future for Checkpoint {
    type Output = Result<(), Fatal>;

    fn poll(self: Pin<&mut Self>, _cx: &mut Context<'_>) -> Poll<Self::Output> {
        let this = self.get_mut();
        let mut hub = this.hub.borrow_mut();
        if let Some(fatal) = hub.budgets.fatal.clone() {
            return Poll::Ready(Err(fatal));
        }
        if hub.budgets.cancelled {
            return Poll::Ready(Err(Fatal::Cancelled));
        }
        hub.tick();
        if this.waited {
            return Poll::Ready(Ok(()));
        }
        // The machine's own count and its host's fuel probe each end a slice; the first spent wins.
        let spent = hub.budgets.ticks >= hub.budgets.slice_end
            || hub.budgets.probe.as_mut().is_some_and(|probe| probe());
        if !spent {
            return Poll::Ready(Ok(()));
        }
        this.waited = true;
        hub.budgets.yielded = true;
        Poll::Pending
    }
}

// ---------------------------------------------------------------------------
// Pipes
// ---------------------------------------------------------------------------

pub struct PipeState {
    buffer: VecDeque<u8>,
    writers: usize,
    readers: usize,
    /// A reader is parked in a read the buffer cannot answer, and nothing was written since.
    wanted: bool,
    hub: HubRef,
}

impl PipeState {
    /// Mark a reader parked for more; the first mark moves the line, so a waiting writer runs.
    fn want(&mut self) {
        if !self.wanted {
            self.wanted = true;
            if let Ok(mut hub) = self.hub.try_borrow_mut() {
                hub.output.progress = true;
            }
        }
    }
}

/// A pipe's write end. Clones count as writers; the last one dropped ends the stream.
pub struct WriteEnd {
    pipe: Rc<RefCell<PipeState>>,
}

/// A pipe's read end. When the last one is dropped, writes fail as a broken pipe.
pub struct ReadEnd {
    pipe: Rc<RefCell<PipeState>>,
}

pub fn pipe(hub: &HubRef) -> (ReadEnd, WriteEnd) {
    let pipe = Rc::new(RefCell::new(PipeState {
        buffer: VecDeque::new(),
        writers: 1,
        readers: 1,
        wanted: false,
        hub: Rc::clone(hub),
    }));
    (
        ReadEnd {
            pipe: Rc::clone(&pipe),
        },
        WriteEnd { pipe },
    )
}

impl Clone for WriteEnd {
    fn clone(&self) -> Self {
        let mut state = self.pipe.borrow_mut();
        state.writers = state.writers.saturating_add(1);
        WriteEnd {
            pipe: Rc::clone(&self.pipe),
        }
    }
}

impl Drop for WriteEnd {
    fn drop(&mut self) {
        if let Ok(mut state) = self.pipe.try_borrow_mut() {
            state.writers = state.writers.saturating_sub(1);
            if let Ok(mut hub) = state.hub.try_borrow_mut() {
                hub.output.progress = true;
            }
        }
    }
}

impl Clone for ReadEnd {
    fn clone(&self) -> Self {
        let mut state = self.pipe.borrow_mut();
        state.readers = state.readers.saturating_add(1);
        ReadEnd {
            pipe: Rc::clone(&self.pipe),
        }
    }
}

impl Drop for ReadEnd {
    fn drop(&mut self) {
        if let Ok(mut state) = self.pipe.try_borrow_mut() {
            state.readers = state.readers.saturating_sub(1);
            if state.readers == 0 {
                let held = state.buffer.len();
                state.buffer.clear();
                if let Ok(mut hub) = state.hub.try_borrow_mut() {
                    hub.release(held);
                    hub.output.progress = true;
                }
            }
        }
    }
}

/// What a write to a pipe came to.
pub enum Written {
    All,
    Broken,
}

impl WriteEnd {
    /// Write all of `bytes`, waiting while the pipe is full.
    pub async fn write(&self, bytes: &[u8]) -> Result<Written, Fatal> {
        let mut rest = bytes;
        while !rest.is_empty() {
            let wrote = PipeWrite {
                end: self,
                bytes: rest,
            }
            .await?;
            match wrote {
                None => return Ok(Written::Broken),
                Some(count) => rest = rest.get(count..).unwrap_or_default(),
            }
        }
        Ok(Written::All)
    }

    /// Wait until a reader asks for more than the pipe holds: true when every reader has gone
    /// instead. Bytes the reader took are no demand; only a read left waiting is.
    pub fn wanted(&self) -> Wanted<'_> {
        Wanted { end: self }
    }
}

pub struct Wanted<'a> {
    end: &'a WriteEnd,
}

impl Future for Wanted<'_> {
    type Output = bool;

    fn poll(self: Pin<&mut Self>, _cx: &mut Context<'_>) -> Poll<bool> {
        let state = self.end.pipe.borrow();
        if state.readers == 0 {
            return Poll::Ready(true);
        }
        if state.wanted {
            return Poll::Ready(false);
        }
        Poll::Pending
    }
}

struct PipeWrite<'a> {
    end: &'a WriteEnd,
    bytes: &'a [u8],
}

impl Future for PipeWrite<'_> {
    type Output = Result<Option<usize>, Fatal>;

    fn poll(self: Pin<&mut Self>, _cx: &mut Context<'_>) -> Poll<Self::Output> {
        let mut state = self.end.pipe.borrow_mut();
        if state.readers == 0 {
            return Poll::Ready(Ok(None));
        }
        let room = PIPE_CAPACITY.saturating_sub(state.buffer.len());
        if room == 0 {
            #[cfg(test)]
            {
                state.hub.borrow_mut().pipe_blocked = true;
            }
            return Poll::Pending;
        }
        let count = room.min(self.bytes.len());
        let chunk = self.bytes.get(..count).unwrap_or_default();
        let hub = Rc::clone(&state.hub);
        let mut hub = hub.borrow_mut();
        if let Err(fatal) = hub.charge(count) {
            return Poll::Ready(Err(fatal));
        }
        hub.output.progress = true;
        state.wanted = false;
        state.buffer.extend(chunk.iter().copied());
        #[cfg(test)]
        {
            hub.pipe_peak = hub.pipe_peak.max(state.buffer.len());
        }
        Poll::Ready(Ok(Some(count)))
    }
}

impl ReadEnd {
    /// Up to `max` bytes, waiting for some; empty at the end of the stream.
    pub fn read(&self, max: usize) -> PipeRead<'_> {
        PipeRead {
            end: self,
            max,
            until: None,
        }
    }

    /// Bytes up to and including `delimiter`, or to the end of the stream.
    pub fn read_until(&self, delimiter: u8, max: usize) -> PipeRead<'_> {
        PipeRead {
            end: self,
            max,
            until: Some(delimiter),
        }
    }
}

pub struct PipeRead<'a> {
    end: &'a ReadEnd,
    max: usize,
    until: Option<u8>,
}

impl Future for PipeRead<'_> {
    type Output = Vec<u8>;

    fn poll(self: Pin<&mut Self>, _cx: &mut Context<'_>) -> Poll<Vec<u8>> {
        let mut state = self.end.pipe.borrow_mut();
        if state.buffer.is_empty() {
            if state.writers == 0 {
                return Poll::Ready(Vec::new());
            }
            state.want();
            return Poll::Pending;
        }
        let count = match self.until {
            Some(delimiter) => match state.buffer.iter().position(|byte| *byte == delimiter) {
                Some(at) => at.saturating_add(1).min(self.max),
                None if state.writers == 0 || state.buffer.len() >= self.max => {
                    state.buffer.len().min(self.max)
                }
                None => {
                    state.want();
                    return Poll::Pending;
                }
            },
            None => state.buffer.len().min(self.max),
        };
        let taken: Vec<u8> = state.buffer.drain(..count).collect();
        let hub = Rc::clone(&state.hub);
        let mut hub = hub.borrow_mut();
        hub.release(taken.len());
        hub.output.progress = true;
        Poll::Ready(taken)
    }
}

// ---------------------------------------------------------------------------
// Joining futures
// ---------------------------------------------------------------------------

pub type Task<'a, T> = Pin<Box<dyn Future<Output = T> + 'a>>;

/// Poll every future in order until all are done; results in the same order.
pub struct JoinAll<'a, T> {
    tasks: Vec<Option<Task<'a, T>>>,
    results: Vec<Option<T>>,
}

pub fn join_all<T>(tasks: Vec<Task<'_, T>>) -> JoinAll<'_, T> {
    let results = tasks.iter().map(|_| None).collect();
    JoinAll {
        tasks: tasks.into_iter().map(Some).collect(),
        results,
    }
}

// The results are never pinned: only the boxed tasks are polled in place.
impl<T> Unpin for JoinAll<'_, T> {}

impl<T> Future for JoinAll<'_, T> {
    type Output = Vec<T>;

    fn poll(self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<Vec<T>> {
        let this = self.get_mut();
        let mut pending = false;
        for (slot, result) in this.tasks.iter_mut().zip(this.results.iter_mut()) {
            if let Some(task) = slot {
                match task.as_mut().poll(cx) {
                    Poll::Ready(value) => {
                        *result = Some(value);
                        *slot = None;
                    }
                    Poll::Pending => pending = true,
                }
            }
        }
        if pending {
            return Poll::Pending;
        }
        Poll::Ready(this.results.iter_mut().filter_map(Option::take).collect())
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used)]
mod tests {
    use std::cell::RefCell;
    use std::future::Future;
    use std::pin::Pin;
    use std::rc::Rc;
    use std::task::{Context, Poll, Waker};

    use super::*;

    #[test]
    fn dropped_host_call_clears_outstanding_key() {
        let hub = Rc::new(RefCell::new(Hub::new(4096, 1000, 1000)));
        let key = RequestKey {
            task: vec![0],
            ordinal: 1,
        };
        let mut call = Box::pin(host_call(
            &hub,
            key.clone(),
            Request::Stat {
                path: "/a".to_owned(),
            },
        ));
        let waker = Waker::noop().clone();
        let mut cx = Context::from_waker(&waker);
        assert!(matches!(
            Pin::as_mut(&mut call).poll(&mut cx),
            Poll::Pending
        ));
        assert!(hub.borrow().transport.outstanding.contains_key(&key));
        drop(call);
        assert!(
            !hub.borrow().transport.outstanding.contains_key(&key),
            "dropping pending HostCall leaked key in hub.outstanding"
        );
    }
}
