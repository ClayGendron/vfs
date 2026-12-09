//! The programs of the host's clock: `date` and `sleep`. Neither reads a
//! clock of its own: `date` reads the host's through the `time` value, and
//! `sleep` asks its host to wait, so the machine never holds its thread for
//! a wait and the line's deadline bounds every wait.
//!
//! `date` serves `+FORMAT`; `-u`, `--utc`, `--universal`; `-d STRING`,
//! `--date=STRING`; `-I[FMT]`, `--iso-8601[=FMT]` with `date`, `hours`,
//! `minutes`, `seconds` or `ns`; `-R`, `--rfc-email`. A format takes `%a %A
//! %b %B %c %C %d %D %e %F %h %H %I %j %k %l %m %M %n %N %p %P %q %r %R %s %S
//! %t %T %u %w %x %X %y %Y %z %:z %Z %%`; a number or a word takes the flags
//! `-`, `_`, `0` and `^` and a width, a composite only `^`, and any other flag,
//! modifier or conversion GNU knows is refused in words. A date string is `@SECONDS`, `now`, `today`,
//! `yesterday`, `tomorrow`, `YYYY-MM-DD` with an optional `HH:MM[:SS]` after
//! a space or a `T` and an optional `Z`, or `[+-]N UNIT [ago]` with a unit of
//! seconds, minutes, hours, days or weeks. Every time is UTC: the line's `TZ`
//! is UTC. `-r FILE`, `--reference=FILE` prints the file's modified time, and
//! refuses a file whose host keeps none. `-s` is not supported.
//!
//! `sleep NUMBER[SUFFIX]...` serves `s`, `m`, `h` and `d`, decimal numbers and
//! `inf`, summing its operands as GNU's does; it takes no option. Inside `timeout`, a wait ends
//! where the timeout's interval does.

use super::{Forms, Long, Prog, getopt, long, misuse, optional, unserved, usage};
use crate::machine::{Flow, Reply, Request};

/// GNU's status for a misuse of either.
const USAGE: i32 = 1;
const SECONDS_A_DAY: i64 = 86_400;
/// The furthest instant `date` prints, about 31 million years from 1970: its calendar arithmetic
/// then fits an `i64` at every step.
const LARGEST: i64 = 1_000_000_000_000_000;
/// The furthest year a date string may name, for the same reason.
const LARGEST_YEAR: i64 = 1_000_000_000;
const DAYS: [&str; 7] = [
    "Sunday",
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
];
const MONTHS: [&str; 12] = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
];

// ---------------------------------------------------------------------------
// date
// ---------------------------------------------------------------------------

/// `date`'s options, GNU's long names in GNU's order; `-s` and `-f` are not served.
pub(super) const DATE: Forms = Forms {
    flags: "Ru",
    valued: "dr",
    long: DATE_LONG,
    unserved: "fs",
    numbers: false,
    stops: false,
    attached: "I",
    status: USAGE,
};
const DATE_LONG: &[Long] = &[
    long("date", 'd', true),
    unserved("debug"),
    unserved("file"),
    optional("iso-8601", 'I'),
    long("reference", 'r', true),
    unserved("resolution"),
    long("rfc-email", 'R', false),
    long("rfc-822", 'R', false),
    long("rfc-2822", 'R', false),
    unserved("rfc-3339"),
    unserved("set"),
    long("uct", 'u', false),
    long("utc", 'u', false),
    long("universal", 'u', false),
];

pub async fn date(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &DATE) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &DATE, error).await,
    };
    let mut format: Option<String> = None;
    let mut given: Option<String> = None;
    let mut reference: Option<String> = None;
    for (letter, value) in options {
        match letter {
            'd' => given = Some(value),
            'r' => reference = Some(value),
            'R' => format = Some("%a, %d %b %Y %H:%M:%S %z".to_owned()),
            'I' => {
                let wanted = if value.is_empty() { "date" } else { &value };
                match iso(wanted) {
                    Some(spelled) => format = Some(spelled.to_owned()),
                    None => return invalid_iso(prog, wanted).await,
                }
            }
            _ => {}
        }
    }
    for operand in operands {
        match operand.strip_prefix('+') {
            Some(spelled) if format.is_none() => format = Some(spelled.to_owned()),
            _ => {
                return usage(prog, &format!("extra operand ‘{operand}’"), USAGE).await;
            }
        }
    }
    if given.is_some() && reference.is_some() {
        let message = "the options to specify dates for printing are mutually exclusive";
        return usage(prog, message, USAGE).await;
    }
    let mut nanos = 0;
    let at = if let Some(file) = reference {
        let Some(entry) = prog.stat_entry(&file).await? else {
            prog.err(&format!("{file}: No such file or directory"))
                .await?;
            return Ok(USAGE);
        };
        let Some(micros) = entry.modified else {
            prog.err(&format!("the host keeps no modified time for {file}"))
                .await?;
            return Ok(USAGE);
        };
        let (seconds, fraction) = split_micros(micros);
        nanos = fraction;
        seconds
    } else {
        let Some(now) = host_time(prog).await? else {
            prog.err("the clock is not available").await?;
            return Ok(USAGE);
        };
        match given {
            None => now,
            Some(text) => match parse_date(&text, now) {
                Some(at) => at,
                None => {
                    prog.err(&format!("invalid date ‘{text}’")).await?;
                    return Ok(USAGE);
                }
            },
        }
    };
    if !(-LARGEST..=LARGEST).contains(&at) {
        prog.err(&format!("time {at} is out of range")).await?;
        return Ok(USAGE);
    }
    let spelled = format.unwrap_or_else(|| "%a %b %e %H:%M:%S %Z %Y".to_owned());
    let mut text = match strftime_nanos(&spelled, at, nanos) {
        Ok(text) => text,
        Err(message) => {
            prog.err(&message).await?;
            return Ok(USAGE);
        }
    };
    text.push('\n');
    prog.out(text.as_bytes()).await?;
    Ok(0)
}

/// A modified time in microseconds as whole seconds and the nanoseconds past them.
pub fn split_micros(micros: i64) -> (i64, u32) {
    let fraction = micros.rem_euclid(1_000_000).saturating_mul(1_000);
    (
        micros.div_euclid(1_000_000),
        u32::try_from(fraction).unwrap_or(0),
    )
}

/// A modified time as GNU's `stat` prints `%y`: the date, the time to the nanosecond, the zone.
pub fn file_time(micros: i64) -> String {
    let (seconds, nanos) = split_micros(micros);
    strftime_nanos("%Y-%m-%d %H:%M:%S.%N %z", seconds, nanos).unwrap_or_default()
}

async fn invalid_iso(prog: &mut Prog<'_>, wanted: &str) -> Result<i32, Flow> {
    prog.err(&format!("invalid argument ‘{wanted}’ for ‘--iso-8601’"))
        .await?;
    let text =
        "Valid arguments are:\n  - ‘hours’\n  - ‘minutes’\n  - ‘date’\n  - ‘seconds’\n  - ‘ns’\n";
    prog.sh.error_text(text).await?;
    let hint = format!("Try '{} --help' for more information.\n", prog.name);
    prog.sh.error_text(&hint).await?;
    Ok(USAGE)
}

/// The format `-I` names by its precision, as GNU spells each.
fn iso(wanted: &str) -> Option<&'static str> {
    Some(match wanted {
        "date" => "%Y-%m-%d",
        "hours" => "%Y-%m-%dT%H%:z",
        "minutes" => "%Y-%m-%dT%H:%M%:z",
        "seconds" => "%Y-%m-%dT%H:%M:%S%:z",
        "ns" => "%Y-%m-%dT%H:%M:%S,%N%:z",
        _ => return None,
    })
}

/// The host's clock in seconds since the epoch, or `None` when it gives none.
async fn host_time(prog: &mut Prog<'_>) -> Result<Option<i64>, Flow> {
    let reply = prog
        .request(Request::Value {
            kind: crate::machine::ValueKind::Time,
        })
        .await?;
    Ok(match reply {
        Reply::Text(text) => text.trim().parse().ok(),
        _ => None,
    })
}

/// The instant a `-d` string names, `now` being the host's clock.
pub fn parse_date(text: &str, now: i64) -> Option<i64> {
    let text = text.trim();
    let lower = text.to_ascii_lowercase();
    if let Some(seconds) = text.strip_prefix('@') {
        return seconds.trim().parse().ok();
    }
    let midnight = now.div_euclid(SECONDS_A_DAY).saturating_mul(SECONDS_A_DAY);
    match lower.as_str() {
        "" | "now" => return Some(now),
        "today" => return Some(now),
        "yesterday" => return Some(now.saturating_sub(SECONDS_A_DAY)),
        "tomorrow" => return Some(now.saturating_add(SECONDS_A_DAY)),
        "midnight" => return Some(midnight),
        _ => {}
    }
    if let Some(at) = calendar(text) {
        return Some(at);
    }
    relative(&lower, now)
}

/// `YYYY-MM-DD`, then perhaps `HH:MM[:SS]` after a space or a `T`, then perhaps `Z`.
// Every field is bounded before it is used: the year by `LARGEST_YEAR`, the rest by the calendar.
#[allow(clippy::arithmetic_side_effects)]
fn calendar(text: &str) -> Option<i64> {
    let text = text.strip_suffix('Z').unwrap_or(text);
    let (day, time) = match text.split_once(['T', ' ']) {
        Some((day, time)) => (day, Some(time.trim())),
        None => (text, None),
    };
    let mut parts = day.split('-');
    let year: i64 = parts.next()?.parse().ok()?;
    let month: i64 = parts.next()?.parse().ok()?;
    let date: i64 = parts.next()?.parse().ok()?;
    if parts.next().is_some()
        || !(1..=12).contains(&month)
        || date < 1
        || !(-LARGEST_YEAR..=LARGEST_YEAR).contains(&year)
    {
        return None;
    }
    if date > days_in_month(year, month) {
        return None;
    }
    let mut seconds = 0i64;
    if let Some(time) = time {
        let mut fields = time.split(':');
        let hour: i64 = fields.next()?.parse().ok()?;
        let minute: i64 = fields.next()?.parse().ok()?;
        let second: i64 = match fields.next() {
            Some(second) => second.parse().ok()?,
            None => 0,
        };
        if fields.next().is_some() || hour > 23 || minute > 59 || second > 60 {
            return None;
        }
        seconds = hour * 3600 + minute * 60 + second;
    }
    Some(days_from_civil(year, month, date) * SECONDS_A_DAY + seconds)
}

/// `[+-]N UNIT [ago]`, any number of times, from `now`.
fn relative(lower: &str, now: i64) -> Option<i64> {
    let words: Vec<&str> = lower.split_whitespace().collect();
    let mut at = now;
    let mut index = 0usize;
    let mut any = false;
    while index < words.len() {
        let (count, unit_at) = match words.get(index)?.parse::<i64>() {
            Ok(count) => (count, index.saturating_add(1)),
            Err(_) => (1, index),
        };
        let unit = words.get(unit_at)?;
        let size = match unit.trim_end_matches('s') {
            "sec" | "second" => 1,
            "min" | "minute" => 60,
            "hour" => 3600,
            "day" => SECONDS_A_DAY,
            "week" => 7 * SECONDS_A_DAY,
            _ => return None,
        };
        index = unit_at.saturating_add(1);
        let mut delta = count.checked_mul(size)?;
        if words.get(index) == Some(&"ago") {
            delta = delta.checked_neg()?;
            index = index.saturating_add(1);
        }
        at = at.checked_add(delta)?;
        any = true;
    }
    any.then_some(at)
}

/// `at` printed by a `strftime` format, in UTC; `at` is within `LARGEST`. A conversion takes
/// GNU's flags `-`, `_`, `0` and `^` and a width; a flag or modifier it does not serve is the
/// error, as the directive was written. A letter GNU does not know prints as it stands.
pub fn strftime(format: &str, at: i64) -> Result<String, String> {
    strftime_nanos(format, at, 0)
}

/// [`strftime`] of an instant with a fraction of a second, which `%N` prints.
// Calendar arithmetic on an instant within `LARGEST`: every intermediate fits an i64 by far.
#[allow(clippy::arithmetic_side_effects)]
pub fn strftime_nanos(format: &str, at: i64, nanos: u32) -> Result<String, String> {
    let days = at.div_euclid(SECONDS_A_DAY);
    let second_of_day = at.rem_euclid(SECONDS_A_DAY);
    let (year, month, date) = civil_from_days(days);
    let hour = second_of_day / 3600;
    let minute = second_of_day % 3600 / 60;
    let second = second_of_day % 60;
    let weekday = (days + 4).rem_euclid(7);
    let yday = days - days_from_civil(year, 1, 1) + 1;
    let month_name = MONTHS
        .get(usize::try_from(month - 1).unwrap_or(0))
        .copied()
        .unwrap_or("January");
    let day_name = DAYS
        .get(usize::try_from(weekday).unwrap_or(0))
        .copied()
        .unwrap_or("Sunday");
    let hour12 = if hour % 12 == 0 { 12 } else { hour % 12 };
    let noon = if hour < 12 { "AM" } else { "PM" };
    let mut out = String::new();
    let mut rest = format;
    while let Some(at_percent) = rest.find('%') {
        out.push_str(rest.get(..at_percent).unwrap_or_default());
        let directive = Directive::read(rest.get(at_percent..).unwrap_or_default());
        rest = rest
            .get(at_percent.saturating_add(directive.text.len())..)
            .unwrap_or_default();
        let piece = match directive.letter {
            Some('Y') => Piece::Number(year, 4, '0'),
            Some('C') => Piece::Number(year.div_euclid(100), 2, '0'),
            Some('y') => Piece::Number(year.rem_euclid(100), 2, '0'),
            Some('m') => Piece::Number(month, 2, '0'),
            Some('d') => Piece::Number(date, 2, '0'),
            Some('e') => Piece::Number(date, 2, ' '),
            Some('H') => Piece::Number(hour, 2, '0'),
            Some('k') => Piece::Number(hour, 2, ' '),
            Some('I') => Piece::Number(hour12, 2, '0'),
            Some('l') => Piece::Number(hour12, 2, ' '),
            Some('M') => Piece::Number(minute, 2, '0'),
            Some('S') => Piece::Number(second, 2, '0'),
            Some('s') => Piece::Number(at, 1, '0'),
            Some('j') => Piece::Number(yday, 3, '0'),
            Some('q') => Piece::Number((month + 2) / 3, 1, '0'),
            Some('u') => Piece::Number(if weekday == 0 { 7 } else { weekday }, 1, '0'),
            Some('w') => Piece::Number(weekday, 1, '0'),
            Some('N') => Piece::Fraction(nanos),
            Some('p') => Piece::Text(noon.to_owned()),
            Some('P') => Piece::Text(noon.to_ascii_lowercase()),
            Some('a') => Piece::Text(day_name.get(..3).unwrap_or(day_name).to_owned()),
            Some('A') => Piece::Text(day_name.to_owned()),
            Some('b' | 'h') => Piece::Text(month_name.get(..3).unwrap_or(month_name).to_owned()),
            Some('B') => Piece::Text(month_name.to_owned()),
            Some('Z') => Piece::Text("UTC".to_owned()),
            Some('F') => Piece::Whole(format!("{year}-{month:02}-{date:02}")),
            Some('T' | 'X') => Piece::Whole(format!("{hour:02}:{minute:02}:{second:02}")),
            Some('R') => Piece::Whole(format!("{hour:02}:{minute:02}")),
            Some('r') => Piece::Whole(format!("{hour12:02}:{minute:02}:{second:02} {noon}")),
            Some('D' | 'x') => {
                Piece::Whole(format!("{month:02}/{date:02}/{:02}", year.rem_euclid(100)))
            }
            Some('c') => Piece::Whole(strftime("%a %b %e %H:%M:%S %Y", at)?),
            Some('z') if directive.colons == 1 => Piece::Whole("+00:00".to_owned()),
            Some('z') => Piece::Whole("+0000".to_owned()),
            Some('n') => Piece::Whole("\n".to_owned()),
            Some('t') => Piece::Whole("\t".to_owned()),
            Some('%') => Piece::Whole("%".to_owned()),
            Some('g' | 'G' | 'U' | 'V' | 'W' | '+') => return Err(directive.unserved()),
            _ => Piece::Literal,
        };
        out.push_str(&directive.apply(piece)?);
    }
    out.push_str(rest);
    Ok(out)
}

/// The widest a conversion is padded: a wider one is refused rather than held in memory.
const WIDEST: usize = 4096;

/// One `%` directive of a format as written: its flags, width, modifiers and letter.
struct Directive<'f> {
    text: &'f str,
    /// The last of `-`, `_` and `0`: how a number is padded.
    pad: Option<char>,
    upper: bool,
    width: Option<usize>,
    colons: usize,
    /// `E`, `O` or `#`, which this `date` does not serve.
    modified: bool,
    letter: Option<char>,
}

/// What a conversion prints: a number with its natural width and padding, a word, a whole
/// composite that takes no padding, `%N`'s digits, or the directive as it stands.
enum Piece {
    Number(i64, usize, char),
    Text(String),
    Whole(String),
    Fraction(u32),
    Literal,
}

impl<'f> Directive<'f> {
    /// The directive at the start of `text`, which starts with `%`.
    fn read(text: &'f str) -> Directive<'f> {
        let mut directive = Directive {
            text,
            pad: None,
            upper: false,
            width: None,
            colons: 0,
            modified: false,
            letter: None,
        };
        let mut end = text.len();
        for (at, ch) in text.char_indices().skip(1) {
            match ch {
                '-' | '_' | '0' if directive.width.is_none() => directive.pad = Some(ch),
                '^' if directive.width.is_none() => directive.upper = true,
                '#' if directive.width.is_none() => directive.modified = true,
                '0'..='9' => {
                    let digit = usize::from(u8::try_from(ch).unwrap_or(b'0').saturating_sub(b'0'));
                    let width = directive.width.unwrap_or(0);
                    directive.width = Some(width.saturating_mul(10).saturating_add(digit));
                }
                'E' | 'O' => directive.modified = true,
                ':' => directive.colons = directive.colons.saturating_add(1),
                letter => {
                    directive.letter = Some(letter);
                    end = at.saturating_add(letter.len_utf8());
                    break;
                }
            }
        }
        directive.text = text.get(..end).unwrap_or(text);
        directive
    }

    fn flagged(&self) -> bool {
        self.pad.is_some() || self.width.is_some() || self.upper || self.modified
    }

    fn unserved(&self) -> String {
        format!("the format ‘{}’ is not supported", self.text)
    }

    /// The piece as this directive's flags and width print it.
    fn apply(&self, piece: Piece) -> Result<String, String> {
        if self.modified
            || (self.colons > 0 && (self.colons > 1 || self.letter != Some('z') || self.flagged()))
            || self.width.is_some_and(|width| width > WIDEST)
        {
            return Err(self.unserved());
        }
        let padded = |text: String, fill: char| match (self.pad, self.width) {
            (Some('-'), _) | (_, None) => text,
            (_, Some(width)) => {
                let short = width.saturating_sub(text.chars().count());
                std::iter::repeat_n(fill, short)
                    .chain(text.chars())
                    .collect()
            }
        };
        Ok(match piece {
            Piece::Literal => {
                if self.letter.is_some() && self.flagged() {
                    return Err(self.unserved());
                }
                self.text.to_owned()
            }
            Piece::Whole(text) => {
                if self.pad.is_some() || self.width.is_some() {
                    return Err(self.unserved());
                }
                if self.upper {
                    text.to_uppercase()
                } else {
                    text
                }
            }
            Piece::Fraction(nanos) => {
                if self.pad.is_some() || self.upper {
                    return Err(self.unserved());
                }
                // A width under nine keeps the leading digits, as GNU's `%3N` prints milliseconds.
                let width = self.width.unwrap_or(9);
                let mut digits: String = format!("{nanos:09}").chars().take(width).collect();
                digits.push_str(&"0".repeat(width.saturating_sub(digits.len())));
                digits
            }
            Piece::Text(text) => {
                let text = if self.upper {
                    text.to_uppercase()
                } else {
                    text
                };
                padded(text, if self.pad == Some('0') { '0' } else { ' ' })
            }
            Piece::Number(value, natural, fill) => {
                let fill = match self.pad {
                    Some('_') => ' ',
                    Some('0') => '0',
                    _ => fill,
                };
                let digits = value.unsigned_abs().to_string();
                let sign = if value < 0 { "-" } else { "" };
                let width = self.width.unwrap_or(natural);
                if self.pad == Some('-') {
                    format!("{sign}{digits}")
                } else if fill == '0' {
                    let short = width.saturating_sub(digits.len().saturating_add(sign.len()));
                    format!("{sign}{}{digits}", "0".repeat(short))
                } else {
                    let text = format!("{sign}{digits}");
                    let short = width.saturating_sub(text.len());
                    format!("{}{text}", " ".repeat(short))
                }
            }
        })
    }
}

/// Days since 1970-01-01 of a date of the proleptic Gregorian calendar, its year within
/// `LARGEST_YEAR`.
#[allow(clippy::arithmetic_side_effects)]
fn days_from_civil(year: i64, month: i64, date: i64) -> i64 {
    let year = if month <= 2 { year - 1 } else { year };
    let era = year.div_euclid(400);
    let year_of_era = year - era * 400;
    let shifted = if month > 2 { month - 3 } else { month + 9 };
    let day_of_year = (153 * shifted + 2) / 5 + date - 1;
    let day_of_era = year_of_era * 365 + year_of_era / 4 - year_of_era / 100 + day_of_year;
    era * 146_097 + day_of_era - 719_468
}

/// The date of a count of days since 1970-01-01, within `LARGEST` seconds of it.
#[allow(clippy::arithmetic_side_effects)]
fn civil_from_days(days: i64) -> (i64, i64, i64) {
    let shifted = days + 719_468;
    let era = shifted.div_euclid(146_097);
    let day_of_era = shifted - era * 146_097;
    let year_of_era =
        (day_of_era - day_of_era / 1460 + day_of_era / 36_524 - day_of_era / 146_096) / 365;
    let day_of_year = day_of_era - (365 * year_of_era + year_of_era / 4 - year_of_era / 100);
    let month_index = (5 * day_of_year + 2) / 153;
    let date = day_of_year - (153 * month_index + 2) / 5 + 1;
    let month = if month_index < 10 {
        month_index + 3
    } else {
        month_index - 9
    };
    let year = year_of_era + era * 400 + i64::from(month <= 2);
    (year, month, date)
}

fn days_in_month(year: i64, month: i64) -> i64 {
    match month {
        2 if (year % 4 == 0 && year % 100 != 0) || year % 400 == 0 => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        _ => 31,
    }
}

// ---------------------------------------------------------------------------
// sleep
// ---------------------------------------------------------------------------

/// `sleep` takes no option; GNU's reads one after an operand too, so `-1` is no interval.
pub(super) const SLEEP: Forms = Forms {
    flags: "",
    valued: "",
    long: &[],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    status: USAGE,
};

pub async fn sleep(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (_, operands) = match getopt(args, &SLEEP) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &SLEEP, error).await,
    };
    if operands.is_empty() {
        return usage(prog, "missing operand", USAGE).await;
    }
    let mut millis = 0u64;
    for operand in operands {
        let Some(each) = interval(&operand) else {
            return usage(prog, &format!("invalid time interval ‘{operand}’"), USAGE).await;
        };
        millis = millis.saturating_add(each);
    }
    wait(prog, millis).await?;
    Ok(0)
}

/// Ask the host to wait `millis`, or what the `timeout`s this shell runs under still allow
/// when that is less; a wait cut short marks each bound it ended at.
pub async fn wait(prog: &mut Prog<'_>, millis: u64) -> Result<(), Flow> {
    let asked = prog.sh.bounds.allowed(millis);
    if asked > 0 {
        prog.request(Request::Wait { millis: asked }).await?;
    }
    prog.sh.bounds.spend(asked, millis);
    Ok(())
}

/// The milliseconds a `sleep` or `timeout` interval names: a decimal number and a unit.
pub fn interval(text: &str) -> Option<u64> {
    let (number, unit) = match text.char_indices().last() {
        Some((at, unit @ ('s' | 'm' | 'h' | 'd'))) => (text.get(..at)?, unit),
        _ => (text, 's'),
    };
    let scale: f64 = match unit {
        'm' => 60_000.0,
        'h' => 3_600_000.0,
        'd' => 86_400_000.0,
        _ => 1_000.0,
    };
    let lower = number.to_ascii_lowercase();
    if lower == "inf" || lower == "infinity" {
        return Some(u64::MAX);
    }
    if number.is_empty()
        || !number
            .chars()
            .all(|c| c.is_ascii_digit() || c == '.' || c == '+')
    {
        return None;
    }
    let value: f64 = number.parse().ok()?;
    if !value.is_finite() || value < 0.0 {
        return None;
    }
    let millis = (value * scale).ceil();
    Some(if millis >= u64::MAX as f64 {
        u64::MAX
    } else {
        millis as u64
    })
}

#[cfg(test)]
mod tests {
    use super::{civil_from_days, days_from_civil, interval, parse_date, strftime};

    #[test]
    fn calendar_arithmetic_at_its_edges() {
        assert_eq!(days_from_civil(1970, 1, 1), 0);
        assert_eq!(civil_from_days(0), (1970, 1, 1));
        assert_eq!(civil_from_days(-1), (1969, 12, 31));
        assert_eq!(civil_from_days(days_from_civil(2000, 2, 29)), (2000, 2, 29));
        assert_eq!(
            strftime("%F %T %j %u", 951_782_400),
            Ok("2000-02-29 00:00:00 060 2".to_owned())
        );
        assert_eq!(parse_date("2024-02-30", 0), None);
        assert_eq!(parse_date("3 hours", 0), Some(10_800));
        assert_eq!(interval("1.5m"), Some(90_000));
        assert_eq!(interval("-1"), None);
        assert_eq!(interval("inf"), Some(u64::MAX));
    }
}
