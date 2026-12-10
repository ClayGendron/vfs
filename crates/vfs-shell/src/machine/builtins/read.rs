//! Input-reading builtins: `read` and `mapfile` (`readarray`), plus delimited record reading.

use super::*;

// ---------------------------------------------------------------------------
// Reading
// ---------------------------------------------------------------------------

/// One line of `fd`, without its newline, as a program reads an answer to its prompt; `None`
/// when the stream is at its end or `fd` is not open.
pub(crate) async fn read_answer(sh: &mut Shell, fd: u32) -> Result<Option<Vec<u8>>, Flow> {
    Ok(match read_record(sh, fd, Some(b'\n'), None).await? {
        Ok(Some(record)) if record.delimited || !record.bytes.is_empty() => Some(record.bytes),
        _ => None,
    })
}

/// What one read of a record found.
pub(super) struct Record {
    pub(super) bytes: Vec<u8>,
    /// The delimiter ended it, rather than the end of the stream or a count.
    pub(super) delimited: bool,
    pub(super) eof: bool,
}

/// Read up to `delimiter` (kept out of the bytes), or `count` characters, from `fd`.
pub(super) async fn read_record(
    sh: &mut Shell,
    fd: u32,
    delimiter: Option<u8>,
    count: Option<usize>,
) -> Result<Result<Option<Record>, HostError>, Flow> {
    let Some(source) = sh.fds.get(&fd).cloned() else {
        return Ok(Ok(None));
    };
    let mut bytes = Vec::new();
    let mut chars = 0usize;
    let mut pending = 0usize;
    let reached = |bytes: &Vec<u8>, chars: usize| {
        count.is_some_and(|n| chars >= n) && !bytes.is_empty() || count == Some(0)
    };
    match source {
        Fd::Buffer(buffer) => {
            let mut buffer = buffer.borrow_mut();
            loop {
                if reached(&bytes, chars) && !continues_utf8(buffer.rest()) {
                    return Ok(Ok(Some(Record {
                        bytes,
                        delimited: false,
                        eof: false,
                    })));
                }
                let Some(&byte) = buffer.rest().first() else {
                    return Ok(Ok(Some(Record {
                        bytes,
                        delimited: false,
                        eof: true,
                    })));
                };
                buffer.advance(1);
                if Some(byte) == delimiter {
                    return Ok(Ok(Some(Record {
                        bytes,
                        delimited: true,
                        eof: false,
                    })));
                }
                if byte & 0xc0 != 0x80 {
                    chars = chars.saturating_add(1);
                }
                bytes.push(byte);
                if count.is_some_and(|n| chars >= n) && !continues_utf8(buffer.rest()) {
                    return Ok(Ok(Some(Record {
                        bytes,
                        delimited: false,
                        eof: false,
                    })));
                }
            }
        }
        Fd::FileIn(reader) => loop {
            let next = reader.borrow().rest().first().copied();
            let byte = match next {
                Some(byte) => byte,
                None => {
                    let key = sh.key();
                    match FileReader::refill(&reader, &sh.hub, key).await? {
                        Ok(true) => continue,
                        Ok(false) => {
                            return Ok(Ok(Some(Record {
                                bytes,
                                delimited: false,
                                eof: true,
                            })));
                        }
                        Err(error) => return Ok(Err(error)),
                    }
                }
            };
            reader.borrow_mut().advance(1);
            if Some(byte) == delimiter {
                return Ok(Ok(Some(Record {
                    bytes,
                    delimited: true,
                    eof: false,
                })));
            }
            if byte & 0xc0 != 0x80 {
                chars = chars.saturating_add(1);
            }
            bytes.push(byte);
            if count.is_some_and(|n| chars >= n) && !continues_utf8(reader.borrow().rest()) {
                return Ok(Ok(Some(Record {
                    bytes,
                    delimited: false,
                    eof: false,
                })));
            }
        },
        Fd::PipeIn(end) => loop {
            if count == Some(0) {
                return Ok(Ok(Some(Record {
                    bytes,
                    delimited: false,
                    eof: false,
                })));
            }
            let chunk = match delimiter {
                Some(d) if count.is_none() => end.read_until(d, usize::MAX).await,
                _ => end.read(1).await,
            };
            if chunk.is_empty() {
                return Ok(Ok(Some(Record {
                    bytes,
                    delimited: false,
                    eof: true,
                })));
            }
            sh.hub
                .borrow()
                .fits(bytes.len().saturating_add(chunk.len()))?;
            for byte in chunk {
                if Some(byte) == delimiter {
                    return Ok(Ok(Some(Record {
                        bytes,
                        delimited: true,
                        eof: false,
                    })));
                }
                if byte & 0xc0 != 0x80 {
                    chars = chars.saturating_add(1);
                }
                pending = utf8_pending(byte, pending);
                bytes.push(byte);
            }
            if count.is_some_and(|n| chars >= n) && pending == 0 {
                return Ok(Ok(Some(Record {
                    bytes,
                    delimited: false,
                    eof: false,
                })));
            }
        },
        Fd::Terminal(_) | Fd::Null => Ok(Ok(Some(Record {
            bytes,
            delimited: false,
            eof: true,
        }))),
        Fd::PipeOut(_) | Fd::FileOut(_) => Ok(Ok(None)),
    }
}

pub(super) fn continues_utf8(rest: &[u8]) -> bool {
    rest.first().is_some_and(|b| b & 0xc0 == 0x80)
}

pub(super) fn char_count(bytes: &[u8]) -> usize {
    bytes.iter().filter(|b| **b & 0xc0 != 0x80).count()
}

/// The continuation bytes still owed after `byte`, given those owed before it.
pub(super) fn utf8_pending(byte: u8, pending: usize) -> usize {
    match byte {
        0xc0..=0xdf => 1,
        0xe0..=0xef => 2,
        0xf0..=0xf7 => 3,
        0x80..=0xbf => pending.saturating_sub(1),
        _ => 0,
    }
}

pub(super) async fn read(sh: &mut Shell, args: &[String]) -> Status {
    let mut raw = false;
    let mut array: Option<String> = None;
    let mut delimiter = Some(b'\n');
    let mut count: Option<usize> = None;
    let mut exact = false;
    let mut fd = 0u32;
    let mut names = Vec::new();
    let mut index = 0;
    while let Some(arg) = args.get(index) {
        index = index.saturating_add(1);
        if names.is_empty() && arg.starts_with('-') && arg.len() > 1 && arg != "--" {
            let mut flags = arg.chars().skip(1);
            while let Some(flag) = flags.next() {
                let rest: String = flags.clone().collect();
                let mut value = || -> Option<String> {
                    if rest.is_empty() {
                        let v = args.get(index).cloned();
                        index = index.saturating_add(1);
                        v
                    } else {
                        Some(rest.clone())
                    }
                };
                match flag {
                    'r' => raw = true,
                    's' | 'e' | 'E' => {}
                    'a' => {
                        array = value();
                        break;
                    }
                    'd' => {
                        delimiter = Some(value().unwrap_or_default().bytes().next().unwrap_or(0));
                        break;
                    }
                    'n' | 'N' => {
                        let text = value().unwrap_or_default();
                        match text.parse::<usize>() {
                            Ok(n) => count = Some(n),
                            Err(_) => {
                                err(sh, "read", &format!("{text}: invalid number")).await?;
                                return Ok(1);
                            }
                        }
                        exact = flag == 'N';
                        break;
                    }
                    // The prompt shows only on a terminal, and no input here is one.
                    'p' => {
                        let _ = value();
                        break;
                    }
                    't' => {
                        let _ = value();
                        break;
                    }
                    'i' => {
                        let _ = value();
                        break;
                    }
                    'u' => {
                        let text = value().unwrap_or_default();
                        match text.parse::<u32>() {
                            Ok(n) => fd = n,
                            Err(_) => {
                                err(
                                    sh,
                                    "read",
                                    &format!("{text}: invalid file descriptor specification"),
                                )
                                .await?;
                                return Ok(1);
                            }
                        }
                        break;
                    }
                    other => {
                        err(sh, "read", &format!("-{other}: invalid option")).await?;
                        err_usage(sh, "read", "read [-Eers] [-a array] [-d delim] [-i text] [-n nchars] [-N nchars] [-p prompt] [-t timeout] [-u fd] [name ...]").await?;
                        return Ok(2);
                    }
                }
            }
            continue;
        }
        if arg == "--" && names.is_empty() {
            continue;
        }
        names.push(arg.clone());
    }
    for name in names.iter().chain(array.iter()) {
        if parse_target(name).is_none() {
            err(sh, "read", &format!("`{name}': not a valid identifier")).await?;
            return Ok(1);
        }
    }
    if exact {
        delimiter = None;
    }
    // Read a record, joining lines ended by a backslash when not raw.
    let mut text: Vec<u8> = Vec::new();
    let mut eof;
    let mut escaped_positions: Vec<usize> = Vec::new();
    let mut escape_next = false;
    loop {
        let record = match read_record(
            sh,
            fd,
            delimiter,
            count.map(|n| n.saturating_sub(char_count(&text))),
        )
        .await?
        {
            Ok(Some(record)) => record,
            Ok(None) => {
                err(
                    sh,
                    "read",
                    &format!("{fd}: invalid file descriptor: Bad file descriptor"),
                )
                .await?;
                return Ok(1);
            }
            Err(error) => {
                err(
                    sh,
                    "read",
                    &format!("read error: {fd}: {}", error.message()),
                )
                .await?;
                return Ok(1);
            }
        };
        eof = record.eof && !record.delimited;
        if raw || exact {
            text.extend_from_slice(&record.bytes);
            break;
        }
        // Process backslashes: a backslash escapes the next byte and is removed.
        let mut bytes = record.bytes.iter().copied().peekable();
        let mut continued = false;
        if escape_next && let Some(next) = bytes.next() {
            escaped_positions.push(text.len());
            text.push(next);
        }
        escape_next = false;
        while let Some(byte) = bytes.next() {
            if byte == b'\\' {
                match bytes.next() {
                    Some(next) => {
                        escaped_positions.push(text.len());
                        text.push(next);
                    }
                    None => {
                        if record.delimited && delimiter == Some(b'\n') {
                            continued = true;
                        } else if !record.delimited && !record.eof {
                            escape_next = true;
                            continued = true;
                        }
                    }
                }
            } else {
                text.push(byte);
            }
        }
        // A count is of characters after escapes, so a pair read short reads on.
        let cut = !record.delimited && !record.eof;
        if cut && count.is_some_and(|n| char_count(&text) < n) {
            continued = true;
        }
        if continued {
            continue;
        }
        break;
    }
    let line = String::from_utf8_lossy(&text).into_owned();
    let ifs = sh.ifs().unwrap_or_default();
    let ifs = if sh.vars.get("IFS").is_none() {
        " \t\n".to_owned()
    } else {
        ifs
    };
    if let Some(name) = array {
        let fields = if exact {
            vec![line]
        } else {
            split_escaped(&line, &ifs, 0, &escaped_positions)
        };
        let map: BTreeMap<i64, String> = fields
            .into_iter()
            .enumerate()
            .map(|(i, v)| (i64::try_from(i).unwrap_or(0), v))
            .collect();
        set_value(sh, &name, Value::Indexed(map))?;
        if let Some(var) = sh.vars.get_mut(&name) {
            var.attrs &= !vars::ASSOC;
        }
    } else if names.is_empty() {
        assign_scalar(sh, "REPLY", line, false).await?;
    } else if exact {
        let mut names_iter = names.iter();
        if let Some(first) = names_iter.next() {
            assign_scalar(sh, first, line, false).await?;
        }
        for name in names_iter {
            assign_scalar(sh, name, String::new(), false).await?;
        }
    } else {
        let fields = split_escaped(&line, &ifs, names.len(), &escaped_positions);
        for (n, name) in names.iter().enumerate() {
            let value = fields.get(n).cloned().unwrap_or_default();
            match parse_target(name) {
                Some((base, Some(sub))) => {
                    let index = if sh.vars.get(&base).is_some_and(Var::is_assoc) {
                        Index::Key(sub)
                    } else {
                        Index::Number(super::super::arith::evaluate(sh, &sub).unwrap_or(0))
                    };
                    assign_element(sh, &base, index, value, false).await?;
                }
                _ => assign_scalar(sh, name, value, false).await?,
            }
        }
    }
    Ok(i32::from(eof))
}

/// Split a read line, where escaped characters never delimit.
pub(super) fn split_escaped(line: &str, ifs: &str, max: usize, escaped: &[usize]) -> Vec<String> {
    if escaped.is_empty() {
        return split_read(line, ifs, max);
    }
    // Replace escaped IFS characters by private-use stand-ins while splitting.
    let mut marked = String::new();
    let mut byte_index = 0usize;
    let mut stand_ins = BTreeMap::new();
    for ch in line.chars() {
        if escaped.contains(&byte_index) && ifs.contains(ch) {
            let stand_in = char::from_u32(
                0xF0000u32.saturating_add(u32::try_from(stand_ins.len()).unwrap_or(0)),
            )
            .unwrap_or(ch);
            stand_ins.insert(stand_in, ch);
            marked.push(stand_in);
        } else {
            marked.push(ch);
        }
        byte_index = byte_index.saturating_add(ch.len_utf8());
    }
    split_read(&marked, ifs, max)
        .into_iter()
        .map(|field| {
            field
                .chars()
                .map(|c| stand_ins.get(&c).copied().unwrap_or(c))
                .collect()
        })
        .collect()
}

pub(super) async fn mapfile(ctx: &Ctx<'_>, sh: &mut Shell, name: &str, args: &[String]) -> Status {
    let Some((flags, operands)) = options(sh, name, &MAPFILE_OPTIONS, args).await? else {
        return Ok(2);
    };
    let args = flags.as_slice();
    let mut trim = false;
    let mut count: Option<usize> = None;
    let mut skip = 0usize;
    let mut origin: Option<i64> = None;
    let mut delimiter = b'\n';
    let mut fd = 0u32;
    let mut callback: Option<String> = None;
    let mut quantum = 5000usize;
    let mut target = "MAPFILE".to_owned();
    let mut index = 0;
    while let Some(arg) = args.get(index) {
        index = index.saturating_add(1);
        let mut value = || {
            let v = args.get(index).cloned().unwrap_or_default();
            index = index.saturating_add(1);
            v
        };
        match arg.as_str() {
            "-t" => trim = true,
            "-n" => {
                let text = value();
                match text.parse::<usize>() {
                    Ok(n) => count = Some(n).filter(|n| *n > 0),
                    Err(_) => {
                        err(sh, name, &format!("{text}: invalid line count")).await?;
                        return Ok(1);
                    }
                }
            }
            "-s" => skip = value().parse().unwrap_or(0),
            "-O" => origin = value().parse().ok(),
            "-d" => delimiter = value().bytes().next().unwrap_or(0),
            "-u" => fd = value().parse().unwrap_or(0),
            "-C" => callback = Some(value()),
            "-c" => quantum = value().parse().unwrap_or(5000).max(1),
            _ => {}
        }
    }
    if let Some(first) = operands.first() {
        target.clone_from(first);
    }
    if !is_name(&target) {
        err(sh, name, &format!("`{target}': not a valid identifier")).await?;
        return Ok(1);
    }
    if let Some(var) = sh.vars.get(&target) {
        if var.has(vars::READONLY) {
            let line = sh.lineno;
            sh.error_text(&format!("bash: line {line}: {target}: readonly variable\n"))
                .await?;
            return Ok(1);
        }
        if var.is_assoc() {
            err(sh, name, &format!("{target}: not an indexed array")).await?;
            return Ok(1);
        }
    }
    let mut map = match origin {
        Some(_) => match sh.vars.get(&target).and_then(|v| v.value.clone()) {
            Some(Value::Indexed(map)) => map,
            _ => BTreeMap::new(),
        },
        None => BTreeMap::new(),
    };
    let mut next = origin.unwrap_or(0);
    let mut read_lines = 0usize;
    let mut skipped = 0usize;
    loop {
        if count.is_some_and(|n| read_lines >= n) {
            break;
        }
        let record = match read_record(sh, fd, Some(delimiter), None).await? {
            Ok(Some(record)) => record,
            Ok(None) => {
                err(
                    sh,
                    name,
                    &format!("{fd}: invalid file descriptor: Bad file descriptor"),
                )
                .await?;
                return Ok(1);
            }
            Err(error) => {
                err(sh, name, &format!("read error: {fd}: {}", error.message())).await?;
                return Ok(1);
            }
        };
        if record.bytes.is_empty() && !record.delimited {
            break;
        }
        if skipped < skip {
            skipped = skipped.saturating_add(1);
            continue;
        }
        let mut line = String::from_utf8_lossy(&record.bytes).into_owned();
        if record.delimited && !trim {
            line.push(char::from(delimiter));
        }
        if let Some(callback) = &callback
            && read_lines.saturating_add(1).is_multiple_of(quantum)
        {
            let words = vec![callback.clone(), next.to_string(), line.clone()];
            let call: Vec<String> = callback
                .split_whitespace()
                .map(str::to_owned)
                .chain(words.into_iter().skip(1))
                .collect();
            if let Some(def) = sh
                .functions
                .get(call.first().map_or("", String::as_str))
                .cloned()
            {
                call_function(ctx, sh, &def, call).await?;
            }
        }
        map.insert(next, line);
        next = next.saturating_add(1);
        read_lines = read_lines.saturating_add(1);
        if !record.delimited {
            break;
        }
    }
    set_value(sh, &target, Value::Indexed(map))?;
    Ok(0)
}

// ---------------------------------------------------------------------------
// cd
// ---------------------------------------------------------------------------
