//! Files over requests. A file opened for reading is read in chunks as it
//! is consumed. A file opened for writing holds its bytes and writes them
//! when the redirection that opened it ends, or when they reach a write
//! chunk, the first write creating, truncating or appending as its operator
//! says; a command that could act before its redirection ends has that first
//! write made when the file opens, as bash opens it. A read or a listing of
//! the same path writes first, so the line sees its own writes. A directory
//! is listed a page at a time, each page after the key the host gave the last.

use std::cell::RefCell;
use std::pin::Pin;
use std::rc::{Rc, Weak};
use std::task::{Context, Poll};

use super::exec::{Flow, sync_path};
use super::io::{self, HubRef};
use super::shell::Shell;
use super::{Entry, Fatal, HostError, Reply, Request, RequestKey, WriteMode};

/// Bytes one read asks for.
pub const CHUNK: usize = 64 * 1024;
/// Bytes a file being written holds before it writes them: each write past the first appends,
/// and a host may rewrite a whole body to append, so writes are few and large.
pub const WRITE_CHUNK: usize = 8 << 20;

/// Bytes held whole, read from the front.
pub struct ReadBuffer {
    pub data: Vec<u8>,
    pub pos: usize,
    hub: HubRef,
}

impl ReadBuffer {
    pub fn new(hub: &HubRef, data: Vec<u8>) -> Result<Rc<RefCell<ReadBuffer>>, Fatal> {
        hub.borrow_mut().charge(data.len())?;
        Ok(Rc::new(RefCell::new(ReadBuffer {
            data,
            pos: 0,
            hub: Rc::clone(hub),
        })))
    }

    pub fn rest(&self) -> &[u8] {
        self.data.get(self.pos..).unwrap_or_default()
    }

    pub fn advance(&mut self, count: usize) {
        self.pos = self.pos.saturating_add(count).min(self.data.len());
    }
}

impl Drop for ReadBuffer {
    fn drop(&mut self) {
        if let Ok(mut hub) = self.hub.try_borrow_mut() {
            hub.release(self.data.len());
        }
    }
}

/// A file read in chunks.
pub struct FileReader {
    pub path: String,
    /// The key of the read that opened the file, which every later read of it names.
    pub open: RequestKey,
    pub offset: u64,
    pub chunk: Vec<u8>,
    pub pos: usize,
    pub eof: bool,
    hub: HubRef,
}

impl FileReader {
    pub fn new(
        hub: &HubRef,
        path: String,
        open: RequestKey,
        first: Vec<u8>,
        eof: bool,
    ) -> Result<Rc<RefCell<FileReader>>, Fatal> {
        hub.borrow_mut().charge(first.len())?;
        let offset = first.len() as u64;
        Ok(Rc::new(RefCell::new(FileReader {
            path,
            open,
            offset,
            chunk: first,
            pos: 0,
            eof,
            hub: Rc::clone(hub),
        })))
    }

    pub fn rest(&self) -> &[u8] {
        self.chunk.get(self.pos..).unwrap_or_default()
    }

    pub fn advance(&mut self, count: usize) {
        self.pos = self.pos.saturating_add(count).min(self.chunk.len());
    }

    /// Read the next chunk once this one is consumed. Returns false at the end, or the host error.
    pub async fn refill(
        reader: &Rc<RefCell<FileReader>>,
        hub: &HubRef,
        key: RequestKey,
    ) -> Result<Result<bool, HostError>, Fatal> {
        let (path, open, offset) = {
            let mut this = reader.borrow_mut();
            if this.pos < this.chunk.len() {
                return Ok(Ok(true));
            }
            if this.eof {
                return Ok(Ok(false));
            }
            let old = std::mem::take(&mut this.chunk).len();
            this.pos = 0;
            this.hub.borrow_mut().release(old);
            (this.path.clone(), this.open.clone(), this.offset)
        };
        let reply = super::io::host_call(
            hub,
            key,
            Request::Read {
                path,
                open,
                offset,
                length: CHUNK as u64,
            },
        )
        .await?;
        let mut this = reader.borrow_mut();
        match reply {
            Reply::Data { bytes, eof } => {
                this.hub.borrow_mut().charge(bytes.len())?;
                this.offset = this.offset.saturating_add(bytes.len() as u64);
                this.eof = eof || bytes.is_empty();
                this.chunk = bytes;
                this.pos = 0;
                Ok(Ok(!this.chunk.is_empty()))
            }
            Reply::Error(error) => {
                this.eof = true;
                Ok(Err(error))
            }
            _ => {
                this.eof = true;
                Ok(Err(HostError::Invalid))
            }
        }
    }
}

impl Drop for FileReader {
    fn drop(&mut self) {
        if let Ok(mut hub) = self.hub.try_borrow_mut() {
            hub.release(self.chunk.len());
        }
    }
}

/// A file being written: bytes held until the next flush. Nothing is written when it opens: its
/// first flush creates, truncates or appends to the file with the bytes held, in one request.
pub struct FileWriter {
    pub path: String,
    buffer: Vec<u8>,
    /// How the first write treats the file; `None` once it has been written.
    pending: Option<WriteMode>,
    /// The refusal not yet reported; taken once by whoever says so.
    pub error: Option<HostError>,
    /// A write was refused: the writer sends nothing again, whoever holds it.
    failed: bool,
    /// A flush's request is awaiting its reply; another flush waits for it, so each range of
    /// bytes, and the opening mode, is sent once and in order.
    in_flight: bool,
    /// The task path of the shell that opened the writer; that shell and its children own it.
    owner: Vec<u32>,
    hub: HubRef,
}

impl FileWriter {
    /// A writer for `path`, already judged openable, that writes nothing until its first flush.
    pub fn open(
        hub: &HubRef,
        path: String,
        mode: WriteMode,
        owner: &[u32],
    ) -> Rc<RefCell<FileWriter>> {
        let writer = Rc::new(RefCell::new(FileWriter {
            path,
            buffer: Vec::new(),
            pending: Some(mode),
            error: None,
            failed: false,
            in_flight: false,
            owner: owner.to_vec(),
            hub: Rc::clone(hub),
        }));
        let mut hub = hub.borrow_mut();
        hub.writers.retain(|weak| weak.strong_count() > 0);
        hub.writers.push(Rc::downgrade(&writer));
        writer
    }

    /// Hold `bytes`; true when a chunk is held and should be written.
    pub fn push(&mut self, hub: &HubRef, bytes: &[u8]) -> Result<bool, Fatal> {
        if self.failed {
            return Ok(false);
        }
        hub.borrow_mut().charge(bytes.len())?;
        self.buffer.extend_from_slice(bytes);
        Ok(self.buffer.len() >= WRITE_CHUNK)
    }

    /// Whether a flush would write: bytes are held, or the file is not yet created or truncated.
    pub fn is_dirty(&self) -> bool {
        !self.failed && (!self.buffer.is_empty() || self.pending.is_some())
    }

    /// Whether the shell at `task` owns this writer: it or one of its parents opened it.
    pub fn owned_by(&self, task: &[u32]) -> bool {
        self.owner.starts_with(task)
    }

    /// Write what is held as one request: the opening mode the first time, appending after.
    /// A flush already awaiting its reply is waited for first; bytes held meanwhile go next.
    pub async fn flush(
        writer: &Rc<RefCell<FileWriter>>,
        hub: &HubRef,
        key: RequestKey,
    ) -> Result<(), Fatal> {
        Landed(Rc::clone(writer)).await;
        let (path, data, mode) = {
            let mut this = writer.borrow_mut();
            if !this.is_dirty() {
                return Ok(());
            }
            let data = std::mem::take(&mut this.buffer);
            this.hub.borrow_mut().release(data.len());
            // The opening mode holds until a write is accepted: a refused writer never appends.
            let mode = this.pending.unwrap_or(WriteMode::Append);
            this.in_flight = true;
            (this.path.clone(), data, mode)
        };
        let _guard = InFlightGuard(Rc::clone(writer));
        let reply = super::io::host_call(hub, key, Request::Write { path, data, mode }).await;
        drop(_guard);
        let mut this = writer.borrow_mut();
        let reply = reply?;
        match reply {
            Reply::Error(error) => {
                this.error = Some(error);
                this.failed = true;
                let held = std::mem::take(&mut this.buffer);
                this.hub.borrow_mut().release(held.len());
            }
            _ => this.pending = None,
        }
        Ok(())
    }
}

/// Clears `in_flight` even if a `flush` future is dropped before its reply arrives.
struct InFlightGuard(Rc<RefCell<FileWriter>>);

impl Drop for InFlightGuard {
    fn drop(&mut self) {
        if let Ok(mut this) = self.0.try_borrow_mut() {
            this.in_flight = false;
        }
    }
}

/// Ready once no flush of the writer is awaiting its reply.
struct Landed(Rc<RefCell<FileWriter>>);

impl Future for Landed {
    type Output = ();

    fn poll(self: Pin<&mut Self>, _cx: &mut Context<'_>) -> Poll<()> {
        if self.0.borrow().in_flight {
            Poll::Pending
        } else {
            Poll::Ready(())
        }
    }
}

impl Drop for FileWriter {
    fn drop(&mut self) {
        if let Ok(mut hub) = self.hub.try_borrow_mut() {
            hub.release(self.buffer.len());
            if let Some(error) = self.error.take() {
                hub.refusals.push((std::mem::take(&mut self.path), error));
            }
        }
    }
}

/// The refusals no one has reported yet, each with its path, taken so each is said once: those
/// of writers still open, and those of writers a child shell ended.
pub fn unreported(hub: &HubRef) -> Vec<(String, HostError)> {
    let writers: Vec<_> = hub
        .borrow()
        .writers
        .iter()
        .filter_map(Weak::upgrade)
        .collect();
    let mut refused = std::mem::take(&mut hub.borrow_mut().refusals);
    refused.extend(writers.iter().filter_map(|writer| {
        let mut this = writer.try_borrow_mut().ok()?;
        let error = this.error.take()?;
        Some((this.path.clone(), error))
    }));
    refused
}

/// What the line says of a write its host refused.
pub fn refusal_text(lineno: u32, path: &str, error: HostError) -> String {
    format!("bash: line {lineno}: {path}: {}\n", error.message())
}

/// The writers the shell at `task` owns that hold bytes: those it or its children opened.
pub fn owned_dirty_writers(hub: &HubRef, task: &[u32]) -> Vec<Rc<RefCell<FileWriter>>> {
    hub.borrow()
        .writers
        .iter()
        .filter_map(Weak::upgrade)
        .filter(|writer| {
            writer
                .try_borrow()
                .is_ok_and(|this| this.is_dirty() && this.owned_by(task))
        })
        .collect()
}

/// The writers holding bytes for `path`, or for a path under it.
pub fn dirty_writers(hub: &HubRef, path: &str) -> Vec<Rc<RefCell<FileWriter>>> {
    let under = format!("{}/", path.trim_end_matches('/'));
    hub.borrow()
        .writers
        .iter()
        .filter_map(Weak::upgrade)
        .filter(|writer| {
            writer.try_borrow().is_ok_and(|this| {
                this.is_dirty() && (this.path == path || this.path.starts_with(&under))
            })
        })
        .collect()
}

// ---------------------------------------------------------------------------
// Listings
// ---------------------------------------------------------------------------

/// One page of a directory, its names in byte order, and the key of the next page while more
/// may follow. A key that does not pass the one asked with is the host's fault, refused as
/// `Invalid`; a host whose keys ascend without end is stopped by the line's verb budget. The
/// caller writes the path first.
pub async fn list_page(
    sh: &mut Shell,
    path: &str,
    after: Option<String>,
) -> Result<Result<(Vec<Entry>, Option<String>), HostError>, Flow> {
    let key = sh.key();
    let request = Request::List {
        path: path.to_owned(),
        after: after.clone(),
    };
    Ok(match io::host_call(&sh.hub, key, request).await? {
        Reply::Entries { mut entries, next } => {
            if let (Some(next), Some(after)) = (&next, &after)
                && next.as_bytes() <= after.as_bytes()
            {
                return Ok(Err(HostError::Invalid));
            }
            let bytes: usize = entries
                .iter()
                .map(|entry| {
                    entry
                        .name
                        .len()
                        .saturating_add(std::mem::size_of::<Entry>())
                })
                .sum();
            sh.hub.borrow().fits(bytes)?;
            entries.sort_by(|a, b| a.name.cmp(&b.name));
            Ok((entries, next))
        }
        Reply::Error(error) => Err(error),
        _ => Err(HostError::Invalid),
    })
}

/// Every child of a directory, in byte order of name: the line's writes to it first, then each
/// page until one carries no key.
pub async fn list_all(sh: &mut Shell, path: &str) -> Result<Result<Vec<Entry>, HostError>, Flow> {
    sync_path(sh, path).await?;
    let mut all = Vec::new();
    let mut held = 0usize;
    let mut after = None;
    loop {
        let (entries, next) = match list_page(sh, path, after).await? {
            Ok(page) => page,
            Err(error) => return Ok(Err(error)),
        };
        let added: usize = entries
            .iter()
            .map(|entry| {
                entry
                    .name
                    .len()
                    .saturating_add(std::mem::size_of::<Entry>())
            })
            .sum();
        held = held.saturating_add(added);
        sh.hub.borrow().fits(held)?;
        all.extend(entries);
        match next {
            Some(next) => after = Some(next),
            None => return Ok(Ok(all)),
        }
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::panic)]
mod tests {
    use std::cell::RefCell;
    use std::future::Future;
    use std::pin::Pin;
    use std::rc::Rc;
    use std::task::{Context, Poll, Waker};

    use super::*;
    use crate::machine::io::Hub;

    #[test]
    fn refill_over_memory_budget_does_not_double_release_on_drop() {
        let hub = Rc::new(RefCell::new(Hub::new(115, 1000, 1000)));
        hub.borrow_mut().charge(100).unwrap();
        let open = RequestKey {
            task: vec![0],
            ordinal: 1,
        };
        let reader = FileReader::new(&hub, "/a".to_owned(), open, vec![b'x'; 10], false).unwrap();
        reader.borrow_mut().advance(10);
        assert_eq!(hub.borrow().memory_used, 110);

        let key = RequestKey {
            task: vec![0],
            ordinal: 2,
        };
        let mut fut = Box::pin(FileReader::refill(&reader, &hub, key.clone()));
        let waker = Waker::noop().clone();
        let mut cx = Context::from_waker(&waker);
        assert!(matches!(Pin::as_mut(&mut fut).poll(&mut cx), Poll::Pending));
        hub.borrow_mut().replies.insert(
            key,
            Reply::Data {
                bytes: vec![b'y'; 20],
                eof: true,
            },
        );
        let result = match Pin::as_mut(&mut fut).poll(&mut cx) {
            Poll::Ready(res) => res,
            Poll::Pending => panic!("expected refill to finish"),
        };
        assert!(matches!(
            result,
            Err(Fatal::Budget(super::super::BudgetKey::MemoryBytes, 115))
        ));
        drop(fut);
        drop(reader);
        assert_eq!(hub.borrow().memory_used, 100);
    }

    #[test]
    fn flush_dropped_mid_flight_clears_in_flight() {
        let hub = Rc::new(RefCell::new(Hub::new(4096, 1000, 1000)));
        let writer = FileWriter::open(&hub, "/out".to_owned(), WriteMode::Truncate, &[0]);
        writer.borrow_mut().push(&hub, b"hello").unwrap();

        let key = RequestKey {
            task: vec![0],
            ordinal: 1,
        };
        let mut fut = Box::pin(FileWriter::flush(&writer, &hub, key));
        let waker = Waker::noop().clone();
        let mut cx = Context::from_waker(&waker);
        assert!(matches!(Pin::as_mut(&mut fut).poll(&mut cx), Poll::Pending));
        assert!(writer.borrow().in_flight);
        drop(fut);
        assert!(
            !writer.borrow().in_flight,
            "dropping flush mid-flight left in_flight true"
        );
    }
}
