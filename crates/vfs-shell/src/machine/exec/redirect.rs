//! Path normalization, buffered write flushing, file opening, and redirection setup.

use super::*;

// ---------------------------------------------------------------------------
// Paths and files
// ---------------------------------------------------------------------------

/// `path` made absolute against the working directory, with `.` and `..` resolved.
pub fn absolute(sh: &Shell, path: &str) -> String {
    let joined = if path.starts_with('/') {
        path.to_owned()
    } else {
        format!("{}/{}", sh.cwd, path)
    };
    normalize(&joined)
}

pub fn normalize(path: &str) -> String {
    let mut parts: Vec<&str> = Vec::new();
    for part in path.split('/') {
        match part {
            "" | "." => {}
            ".." => {
                parts.pop();
            }
            other => parts.push(other),
        }
    }
    format!("/{}", parts.join("/"))
}

/// Write out the files this shell owns or holds open: those it or its children opened, and
/// those its descriptors write to. The line's own shell owns every writer.
pub async fn flush_all(sh: &mut Shell) -> Result<(), Fatal> {
    let mut writers = files::owned_dirty_writers(&sh.hub, &sh.exec.task);
    for fd in sh.fds.values() {
        if let Fd::FileOut(writer) = fd
            && writer.try_borrow().is_ok_and(|this| this.is_dirty())
            && !writers.iter().any(|held| Rc::ptr_eq(held, writer))
        {
            writers.push(Rc::clone(writer));
        }
    }
    for writer in writers {
        let key = sh.key();
        FileWriter::flush(&writer, &sh.hub, key).await?;
    }
    Ok(())
}

/// Write out bytes held for `path` before it is read.
pub async fn sync_path(sh: &mut Shell, path: &str) -> Result<(), Fatal> {
    sh.sync_path(path).await
}

/// A whole file's bytes, or why it cannot be read.
pub async fn read_whole(sh: &mut Shell, path: &str) -> Result<Result<Vec<u8>, HostError>, Fatal> {
    read_whole_marked(sh, path, false)
        .await
        .map(|res| res.map(|(_, bytes)| bytes))
}

/// A whole file's bytes together with its open handle, marked as a terminal plain `cat` open.
pub async fn read_whole_terminal(
    sh: &mut Shell,
    path: &str,
) -> Result<Result<(RequestKey, Vec<u8>), HostError>, Fatal> {
    read_whole_marked(sh, path, true).await
}

async fn read_whole_marked(
    sh: &mut Shell,
    path: &str,
    terminal: bool,
) -> Result<Result<(RequestKey, Vec<u8>), HostError>, Fatal> {
    let mut bytes = Vec::new();
    let mut offset = 0u64;
    let mut open = None;
    loop {
        let (handle, reply) = sh
            .read_path_marked(path, open.as_ref(), offset, files::CHUNK as u64, terminal)
            .await?;
        let key = open.get_or_insert(handle).clone();
        match reply {
            Reply::Data { bytes: chunk, eof } => {
                sh.hub
                    .borrow()
                    .fits(bytes.len().saturating_add(chunk.len()))?;
                offset = offset.saturating_add(chunk.len() as u64);
                let empty = chunk.is_empty();
                bytes.extend_from_slice(&chunk);
                if eof || empty {
                    return Ok(Ok((key, bytes)));
                }
            }
            Reply::Error(error) => return Ok(Err(error)),
            _ => return Ok(Err(HostError::Invalid)),
        }
    }
}

/// Open `path` for reading as a descriptor.
pub async fn open_read(sh: &mut Shell, path: &str) -> Result<Result<Fd, HostError>, Fatal> {
    if let Some(fd) = device(sh, path, true) {
        return Ok(fd);
    }
    let absolute = absolute(sh, path);
    let (handle, reply) = sh
        .read_path(&absolute, None, 0, files::CHUNK as u64)
        .await?;
    match reply {
        Reply::Data { bytes, eof } => Ok(Ok(Fd::FileIn(FileReader::new(
            &sh.hub, absolute, handle, bytes, eof,
        )?))),
        Reply::Error(error) => Ok(Err(error)),
        _ => Ok(Err(HostError::Invalid)),
    }
}

/// The special files under `/dev` the shell itself provides.
pub(super) fn device(sh: &Shell, path: &str, reading: bool) -> Option<Result<Fd, HostError>> {
    match path {
        "/dev/null" => Some(Ok(if reading {
            Fd::Buffer(ReadBuffer::new(&sh.hub, Vec::new()).ok()?)
        } else {
            Fd::Null
        })),
        "/dev/stdin" => Some(sh.fds.get(&0).cloned().ok_or(HostError::NotFound)),
        "/dev/stdout" => Some(sh.fds.get(&1).cloned().ok_or(HostError::NotFound)),
        "/dev/stderr" => Some(sh.fds.get(&2).cloned().ok_or(HostError::NotFound)),
        _ => {
            let number = path.strip_prefix("/dev/fd/")?.parse::<u32>().ok()?;
            Some(sh.fds.get(&number).cloned().ok_or(HostError::NotFound))
        }
    }
}

/// Open `path` for writing as a descriptor.
pub async fn open_write(
    sh: &mut Shell,
    path: &str,
    mode: WriteMode,
) -> Result<Result<Fd, HostError>, Fatal> {
    if let Some(fd) = device(sh, path, false) {
        return Ok(fd);
    }
    let absolute = absolute(sh, path);
    sync_path(sh, &absolute).await?;
    if sh.exec.defer_writes {
        if let Err(error) = openable(sh, &absolute).await? {
            return Ok(Err(error));
        }
        return Ok(Ok(Fd::FileOut(FileWriter::open(
            &sh.hub,
            absolute,
            mode,
            &sh.exec.task,
        ))));
    }
    // The command may act before it ends, so the file is created, truncated or judged now, as bash
    // opens it, and a refusal stops the command before it runs.
    let writer = FileWriter::open(&sh.hub, absolute, mode, &sh.exec.task);
    let key = sh.key();
    FileWriter::flush(&writer, &sh.hub, key).await?;
    let refused = writer.borrow_mut().error.take();
    Ok(match refused {
        Some(error) => Err(error),
        None => Ok(Fd::FileOut(writer)),
    })
}

/// Whether a simple command can act on nothing before its redirections end, so a file it writes
/// can wait for one write of all its bytes: it only prints, or `cat` copies an input its own
/// redirections give it. `printf -v` sets a variable, and `cat` of an inherited input consumes it.
pub(super) fn writes_nothing_else(
    sh: &Shell,
    name: &str,
    words: &[String],
    redirects: &[Redirect],
) -> bool {
    if sh.functions.contains_key(name) {
        return false;
    }
    match name {
        "echo" | ":" | "true" => true,
        "printf" => !words.iter().skip(1).any(|word| word.starts_with("-v")),
        "cat" => {
            words.len() == 1
                && redirects.iter().any(|redirect| {
                    matches!(redirect.fd, RedirFd::Default | RedirFd::Number(0))
                        && match (&redirect.op, &redirect.target) {
                            (RedirOp::HereDoc | RedirOp::HereString, _) => true,
                            // A literal file of its own; `/dev/stdin` and its kin are the input it inherits.
                            (RedirOp::Read, RedirTarget::Word(word)) => word
                                .static_text()
                                .is_some_and(|path| !path.starts_with("/dev/")),
                            _ => false,
                        }
                })
        }
        _ => false,
    }
}

/// Judge, by reading alone, whether `path` can be opened for writing: not a directory, and in a
/// directory that exists. The write itself waits for the redirection's first flush.
pub(super) async fn openable(sh: &mut Shell, path: &str) -> Result<Result<(), HostError>, Fatal> {
    match sh.stat_path(path).await? {
        Reply::Stat {
            kind: super::super::EntryKind::Directory,
            ..
        } => Ok(Err(HostError::IsADirectory)),
        Reply::Error(HostError::NotFound) => {
            let parent = path
                .rsplit_once('/')
                .map_or("/", |(dir, _)| if dir.is_empty() { "/" } else { dir });
            match sh.stat_path(parent).await? {
                Reply::Stat {
                    kind: super::super::EntryKind::Directory,
                    ..
                } => Ok(Ok(())),
                Reply::Stat { .. } => Ok(Err(HostError::NotADirectory)),
                Reply::Error(error) => Ok(Err(error)),
                _ => Ok(Ok(())),
            }
        }
        Reply::Error(error) => Ok(Err(error)),
        _ => Ok(Ok(())),
    }
}

// ---------------------------------------------------------------------------
// Redirections
// ---------------------------------------------------------------------------

/// What a command's redirections replaced, to put back when it ends.
pub struct Saved {
    pub(super) previous: Vec<(u32, Option<Fd>)>,
    pub(super) opened: Vec<Fd>,
    /// What the redirections made of descriptor 0, when they touched it: true for something
    /// to read, false for `/dev/null`, a closed descriptor, or one that can only be written.
    pub(super) input: Option<bool>,
}

/// Apply redirections; on failure the command is not run and this is its status.
pub async fn apply_redirects(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    redirects: &[Redirect],
) -> Result<Result<Saved, i32>, Flow> {
    let mut saved = Saved {
        previous: Vec::new(),
        opened: Vec::new(),
        input: None,
    };
    for redirect in redirects {
        match apply_one(ctx, sh, redirect, &mut saved).await {
            Ok(Ok(())) => {}
            Ok(Err(message)) => {
                sh.error_text(&format!("bash: line {}: {}\n", sh.lineno, message))
                    .await?;
                restore(sh, saved).await?;
                return Ok(Err(1));
            }
            Err(Flow::CommandFailed(code)) => {
                restore(sh, saved).await?;
                return Ok(Err(code));
            }
            Err(flow) => {
                restore(sh, saved).await?;
                return Err(flow);
            }
        }
    }
    Ok(Ok(saved))
}

pub(super) async fn apply_one(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    redirect: &Redirect,
    saved: &mut Saved,
) -> Result<Result<(), String>, Flow> {
    let default_fd = match redirect.op {
        RedirOp::Read
        | RedirOp::ReadWrite
        | RedirOp::DupIn
        | RedirOp::HereDoc
        | RedirOp::HereString => 0,
        _ => 1,
    };
    let (fd, var) = match &redirect.fd {
        RedirFd::Default => (default_fd, None),
        RedirFd::Number(n) => (*n, None),
        RedirFd::Variable(name) => {
            let fd = (sh.next_fd.max(10)..)
                .find(|n| !sh.fds.contains_key(n))
                .unwrap_or(10);
            (fd, Some(name.clone()))
        }
    };
    let target_fd = match redirect.op {
        RedirOp::HereDoc => {
            let RedirTarget::HereDoc(index) = &redirect.target else {
                return Ok(Err("bad here-document".to_owned()));
            };
            let Some(doc) = ctx.script.heredocs.get(*index) else {
                return Ok(Err("bad here-document".to_owned()));
            };
            if let Some(warning) = &doc.missing_delimiter
                && sh.warned_heredocs.insert(*index)
            {
                sh.error_text(&format!("bash: {warning}\n")).await?;
            }
            let text = if doc.quoted {
                doc.body.static_text().unwrap_or_default()
            } else {
                expand_single(ctx, sh, &doc.body, Mode::Single).await?
            };
            Some(Fd::Buffer(ReadBuffer::new(&sh.hub, text.into_bytes())?))
        }
        RedirOp::HereString => {
            let RedirTarget::Word(word) = &redirect.target else {
                return Ok(Err("bad here-string".to_owned()));
            };
            let mut text = expand_single(ctx, sh, word, Mode::Single).await?;
            text.push('\n');
            Some(Fd::Buffer(ReadBuffer::new(&sh.hub, text.into_bytes())?))
        }
        _ => None,
    };
    if let Some(target) = target_fd {
        replace_fd(sh, saved, fd, Some(target), var.as_deref());
        return Ok(Ok(()));
    }
    let RedirTarget::Word(word) = &redirect.target else {
        return Ok(Err("bad redirection".to_owned()));
    };
    let fields = expand_fields(ctx, sh, word).await?;
    let raw = word.static_text().unwrap_or_default();
    let target = match fields.as_slice() {
        [one] => one.clone(),
        _ => {
            return Ok(Err(format!(
                "{}: ambiguous redirect",
                if raw.is_empty() { "$".to_owned() } else { raw }
            )));
        }
    };
    match redirect.op {
        RedirOp::DupIn | RedirOp::DupOut => {
            if target == "-" {
                replace_fd(sh, saved, fd, None, var.as_deref());
                return Ok(Ok(()));
            }
            let (number, close_source) = match target.strip_suffix('-') {
                Some(base) => (base.parse::<u32>().ok(), true),
                None => (target.parse::<u32>().ok(), false),
            };
            match number {
                Some(source) => {
                    let Some(copy) = sh.fds.get(&source).cloned() else {
                        return Ok(Err(format!("{source}: Bad file descriptor")));
                    };
                    replace_fd(sh, saved, fd, Some(copy), var.as_deref());
                    if close_source {
                        replace_fd(sh, saved, source, None, None);
                    }
                    Ok(Ok(()))
                }
                None if redirect.op == RedirOp::DupOut
                    && matches!(redirect.fd, RedirFd::Default) =>
                {
                    let opened = match open_write(sh, &target, WriteMode::Truncate).await? {
                        Ok(fd) => fd,
                        Err(error) => return Ok(Err(format!("{}: {}", target, error.message()))),
                    };
                    saved.opened.push(opened.clone());
                    replace_fd(sh, saved, 1, Some(opened.clone()), None);
                    replace_fd(sh, saved, 2, Some(opened), None);
                    Ok(Ok(()))
                }
                None => Ok(Err(format!("{target}: ambiguous redirect"))),
            }
        }
        RedirOp::Read | RedirOp::ReadWrite => {
            let opened = match open_read(sh, &target).await? {
                Ok(fd) => fd,
                Err(HostError::NotFound) if redirect.op == RedirOp::ReadWrite => {
                    match open_write(sh, &target, WriteMode::Append).await? {
                        // The created file is written when the redirection ends, as any other.
                        Ok(created) => {
                            saved.opened.push(created);
                            Fd::Buffer(ReadBuffer::new(&sh.hub, Vec::new())?)
                        }
                        Err(error) => return Ok(Err(format!("{}: {}", target, error.message()))),
                    }
                }
                Err(error) => return Ok(Err(format!("{}: {}", target, error.message()))),
            };
            replace_fd(sh, saved, fd, Some(opened), var.as_deref());
            if fd == 0 && target == "/dev/null" {
                saved.input = Some(false);
            }
            Ok(Ok(()))
        }
        RedirOp::Write
        | RedirOp::Clobber
        | RedirOp::Append
        | RedirOp::WriteBoth
        | RedirOp::AppendBoth => {
            let append = matches!(redirect.op, RedirOp::Append | RedirOp::AppendBoth);
            if sh.options.noclobber
                && matches!(redirect.op, RedirOp::Write | RedirOp::WriteBoth)
                && device(sh, &target, false).is_none()
            {
                let absolute = absolute(sh, &target);
                let reply = sh.stat_path(&absolute).await?;
                if matches!(
                    reply,
                    Reply::Stat {
                        kind: super::super::EntryKind::File,
                        ..
                    }
                ) {
                    return Ok(Err(format!("{target}: cannot overwrite existing file")));
                }
            }
            // With noclobber set, the one write refuses a file that appeared since the check above.
            let mode = if append {
                WriteMode::Append
            } else if sh.options.noclobber
                && matches!(redirect.op, RedirOp::Write | RedirOp::WriteBoth)
            {
                WriteMode::CreateNew
            } else {
                WriteMode::Truncate
            };
            let opened = match open_write(sh, &target, mode).await? {
                Ok(fd) => fd,
                Err(error) => return Ok(Err(format!("{}: {}", target, error.message()))),
            };
            saved.opened.push(opened.clone());
            if matches!(redirect.op, RedirOp::WriteBoth | RedirOp::AppendBoth) {
                replace_fd(sh, saved, 1, Some(opened.clone()), None);
                replace_fd(sh, saved, 2, Some(opened), None);
            } else {
                replace_fd(sh, saved, fd, Some(opened), var.as_deref());
            }
            Ok(Ok(()))
        }
        RedirOp::HereDoc | RedirOp::HereString => Ok(Ok(())),
    }
}

pub(super) fn replace_fd(
    sh: &mut Shell,
    saved: &mut Saved,
    fd: u32,
    value: Option<Fd>,
    var: Option<&str>,
) {
    if let Some(name) = var {
        // `{name}>file` keeps its descriptor open after the command.
        let var = sh.vars.entry(name);
        var.value = Some(Value::Scalar(fd.to_string()));
        match value {
            Some(value) => {
                sh.fds.insert(fd, value);
            }
            None => {
                sh.fds.remove(&fd);
            }
        }
        return;
    }
    if fd == 0 {
        // What descriptor 0 now is decides, whichever operator put it there: `0>&3` copies a reader.
        let readable = matches!(value, Some(Fd::PipeIn(_) | Fd::Buffer(_) | Fd::FileIn(_)));
        saved.input = Some(readable);
    }
    let previous = match value {
        Some(value) => sh.fds.insert(fd, value),
        None => sh.fds.remove(&fd),
    };
    saved.previous.push((fd, previous));
}

/// Put back what redirections replaced, writing out files they opened.
/// Put back the descriptors a command's redirections replaced, and write what its files hold.
/// False when a write was refused: the line has said so, and the command fails with status 1.
pub async fn restore(sh: &mut Shell, saved: Saved) -> Result<bool, Flow> {
    for (fd, previous) in saved.previous.into_iter().rev() {
        match previous {
            Some(value) => {
                sh.fds.insert(fd, value);
            }
            None => {
                sh.fds.remove(&fd);
            }
        }
    }
    let mut written = true;
    for opened in saved.opened {
        if let Fd::FileOut(writer) = opened {
            let key = sh.key();
            FileWriter::flush(&writer, &sh.hub, key).await?;
            let failed = writer.borrow_mut().error.take();
            if let Some(error) = failed {
                let path = writer.borrow().path.clone();
                sh.error_text(&files::refusal_text(sh.lineno, &path, error))
                    .await?;
                written = false;
            }
        }
    }
    Ok(written)
}

/// The status of a writer whose reader has gone, as a process ended by `SIGPIPE` exits.
pub const BROKEN_PIPE: i32 = 141;

/// Write to a descriptor; a broken pipe ends this shell as SIGPIPE would.
pub async fn write_or_die(sh: &mut Shell, fd: u32, bytes: &[u8]) -> Result<bool, Flow> {
    match sh.write_fd(fd, bytes).await? {
        WriteOutcome::Done => Ok(true),
        WriteOutcome::Broken => Err(Flow::Exit(BROKEN_PIPE)),
        WriteOutcome::BadFd => Ok(false),
    }
}
