//! The programs of the host's clock: `date` and `sleep`. Neither reads a
//! clock of its own: `date` reads the host's through the `time` value, and
//! `sleep` asks its host to wait, so the machine never holds its thread for
//! a wait and the line's deadline bounds every wait.
//!
//! `date` serves `+FORMAT`; `-u`, `--utc`, `--universal`; `-d STRING`,
//! `--date=STRING`; `-I[FMT]`, `--iso-8601[=FMT]` with `date`, `hours`,
//! `minutes`, `seconds` or `ns`; `-R`, `--rfc-email`. A format takes `%a %A
//! %b %B %c %C %d %D %e %F %h %H %I %j %k %l %m %M %n %N %p %R %s %S %t %T %u
//! %w %x %X %y %Y %z %:z %Z %%`. A date string is `@SECONDS`, `now`, `today`,
//! `yesterday`, `tomorrow`, `YYYY-MM-DD` with an optional `HH:MM[:SS]` after
//! a space or a `T` and an optional `Z`, or `[+-]N UNIT [ago]` with a unit of
//! seconds, minutes, hours, days or weeks. Every time is UTC: the line's `TZ`
//! is UTC. `-r FILE` and `-s` are not supported.
//!
//! `sleep NUMBER[SUFFIX]...` serves `s`, `m`, `h` and `d`, decimal numbers and
//! `inf`, summing its operands as GNU's does. Inside `timeout`, a wait ends
//! where the timeout's interval does.

use super::Prog;
use super::pure::usage;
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

pub async fn date(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let mut format: Option<String> = None;
    let mut given: Option<String> = None;
    let mut operands = Vec::new();
    let mut rest = args.iter();
    while let Some(arg) = rest.next() {
        let (name, inline) = match arg.split_once('=') {
            Some((name, value)) if arg.starts_with("--") => (name, Some(value.to_owned())),
            _ => (arg.as_str(), None),
        };
        match name {
            "-u" | "--utc" | "--universal" | "--uct" => {}
            "-R" | "--rfc-email" => format = Some("%a, %d %b %Y %H:%M:%S %z".to_owned()),
            "-d" | "--date" => {
                let Some(value) = inline.or_else(|| rest.next().cloned()) else {
                    return usage(prog, "option requires an argument -- 'd'", USAGE).await;
                };
                given = Some(value);
            }
            "--iso-8601" => match iso(inline.as_deref().unwrap_or("date")) {
                Some(spelled) => format = Some(spelled.to_owned()),
                None => return invalid_iso(prog, inline.as_deref().unwrap_or_default()).await,
            },
            "-r" | "--reference" | "-s" | "--set" | "-f" | "--file" => {
                prog.err(&format!("option '{name}' is not supported"))
                    .await?;
                return Ok(USAGE);
            }
            _ if arg.starts_with("-d") && arg.len() > 2 => {
                given = Some(arg.get(2..).unwrap_or_default().to_owned());
            }
            _ if arg.starts_with("-I") => {
                let wanted = arg.get(2..).filter(|w| !w.is_empty()).unwrap_or("date");
                match iso(wanted) {
                    Some(spelled) => format = Some(spelled.to_owned()),
                    None => return invalid_iso(prog, wanted).await,
                }
            }
            _ if arg.starts_with("-u") && arg.len() > 2 => {
                return usage(
                    prog,
                    &format!("invalid option -- '{}'", arg.chars().nth(2).unwrap_or('u')),
                    USAGE,
                )
                .await;
            }
            _ if arg.starts_with("--") && arg.len() > 2 => {
                return usage(prog, &format!("unrecognized option '{arg}'"), USAGE).await;
            }
            _ if arg.starts_with('-') && arg.len() > 1 => {
                let letter = arg.chars().nth(1).unwrap_or('-');
                return usage(prog, &format!("invalid option -- '{letter}'"), USAGE).await;
            }
            _ => operands.push(arg.clone()),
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
    let Some(now) = host_time(prog).await? else {
        prog.err("the clock is not available").await?;
        return Ok(USAGE);
    };
    let at = match given {
        None => now,
        Some(text) => match parse_date(&text, now) {
            Some(at) => at,
            None => {
                prog.err(&format!("invalid date ‘{text}’")).await?;
                return Ok(USAGE);
            }
        },
    };
    if !(-LARGEST..=LARGEST).contains(&at) {
        prog.err(&format!("time {at} is out of range")).await?;
        return Ok(USAGE);
    }
    let spelled = format.unwrap_or_else(|| "%a %b %e %H:%M:%S %Z %Y".to_owned());
    let mut text = strftime(&spelled, at);
    text.push('\n');
    prog.out(text.as_bytes()).await?;
    Ok(0)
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
            name: "time".to_owned(),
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

/// `at` printed by a `strftime` format, in UTC; `at` is within `LARGEST`.
// Calendar arithmetic on an instant within `LARGEST`: every intermediate fits an i64 by far.
#[allow(clippy::arithmetic_side_effects)]
pub fn strftime(format: &str, at: i64) -> String {
    let days = at.div_euclid(SECONDS_A_DAY);
    let second_of_day = at.rem_euclid(SECONDS_A_DAY);
    let (year, month, date) = civil_from_days(days);
    let hour = second_of_day / 3600;
    let minute = second_of_day % 3600 / 60;
    let second = second_of_day % 60;
    let weekday = usize::try_from((days + 4).rem_euclid(7)).unwrap_or(0);
    let yday = days - days_from_civil(year, 1, 1) + 1;
    let month_name = MONTHS
        .get(usize::try_from(month - 1).unwrap_or(0))
        .copied()
        .unwrap_or("January");
    let day_name = DAYS.get(weekday).copied().unwrap_or("Sunday");
    let hour12 = if hour % 12 == 0 { 12 } else { hour % 12 };
    let mut out = String::new();
    let mut chars = format.chars().peekable();
    while let Some(ch) = chars.next() {
        if ch != '%' {
            out.push(ch);
            continue;
        }
        let Some(spec) = chars.next() else {
            out.push('%');
            break;
        };
        let piece = match spec {
            'Y' => year.to_string(),
            'C' => format!("{:02}", year.div_euclid(100)),
            'y' => format!("{:02}", year.rem_euclid(100)),
            'm' => format!("{month:02}"),
            'd' => format!("{date:02}"),
            'e' => format!("{date:>2}"),
            'H' => format!("{hour:02}"),
            'k' => format!("{hour:>2}"),
            'I' => format!("{hour12:02}"),
            'l' => format!("{hour12:>2}"),
            'M' => format!("{minute:02}"),
            'S' => format!("{second:02}"),
            'N' => "000000000".to_owned(),
            'p' => if hour < 12 { "AM" } else { "PM" }.to_owned(),
            's' => at.to_string(),
            'j' => format!("{yday:03}"),
            'u' => (if weekday == 0 { 7 } else { weekday }).to_string(),
            'w' => weekday.to_string(),
            'a' => day_name.get(..3).unwrap_or(day_name).to_owned(),
            'A' => day_name.to_owned(),
            'b' | 'h' => month_name.get(..3).unwrap_or(month_name).to_owned(),
            'B' => month_name.to_owned(),
            'F' => format!("{year}-{month:02}-{date:02}"),
            'T' | 'X' => format!("{hour:02}:{minute:02}:{second:02}"),
            'R' => format!("{hour:02}:{minute:02}"),
            'D' | 'x' => format!("{month:02}/{date:02}/{:02}", year.rem_euclid(100)),
            'c' => strftime("%a %b %e %H:%M:%S %Y", at),
            'Z' => "UTC".to_owned(),
            'z' => "+0000".to_owned(),
            ':' if chars.peek() == Some(&'z') => {
                chars.next();
                "+00:00".to_owned()
            }
            'n' => "\n".to_owned(),
            't' => "\t".to_owned(),
            '%' => "%".to_owned(),
            other => format!("%{other}"),
        };
        out.push_str(&piece);
    }
    out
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

pub async fn sleep(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let mut millis = 0u64;
    let operands: Vec<&String> = args.iter().filter(|a| a.as_str() != "--").collect();
    if operands.is_empty() {
        return usage(prog, "missing operand", USAGE).await;
    }
    for operand in operands {
        let Some(each) = interval(operand) else {
            if operand.starts_with('-')
                && operand.len() > 1
                && interval(operand.get(1..).unwrap_or_default()).is_none()
            {
                let letter = operand.chars().nth(1).unwrap_or('-');
                return usage(prog, &format!("invalid option -- '{letter}'"), USAGE).await;
            }
            return usage(prog, &format!("invalid time interval ‘{operand}’"), USAGE).await;
        };
        millis = millis.saturating_add(each);
    }
    wait(prog, millis).await?;
    Ok(0)
}

/// Ask the host to wait `millis`, or what is left of the innermost `timeout`'s interval when
/// that is less; a wait cut short marks every timeout it reached.
pub async fn wait(prog: &mut Prog<'_>, millis: u64) -> Result<(), Flow> {
    let (waited, bound) = {
        let hub = prog.sh.hub.borrow();
        let bound = hub.bounds.iter().map(|(at, _)| *at).min();
        (hub.waited, bound)
    };
    let left = bound.map_or(u64::MAX, |at| at.saturating_sub(waited));
    let asked = millis.min(left);
    if asked > 0 {
        prog.request(Request::Wait { millis: asked }).await?;
    }
    let mut hub = prog.sh.hub.borrow_mut();
    hub.waited = waited.saturating_add(asked);
    if millis > left {
        let now = hub.waited;
        for (at, reached) in &mut hub.bounds {
            *reached |= *at <= now;
        }
    }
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
            "2000-02-29 00:00:00 060 2"
        );
        assert_eq!(parse_date("2024-02-30", 0), None);
        assert_eq!(parse_date("3 hours", 0), Some(10_800));
        assert_eq!(interval("1.5m"), Some(90_000));
        assert_eq!(interval("-1"), None);
        assert_eq!(interval("inf"), Some(u64::MAX));
    }
}
