//! The programs that name who and where: `whoami`, `hostname` and `uname`.
//! None reads the server it runs on: each name is a value the host gives,
//! `user` for `whoami`, `hostname` for `hostname` and `uname -n`, and `system`
//! for `uname -s` and `-o`, so no line learns the server's user, name or
//! kernel. The rest of `uname` is constant: the shell's release and `wasm32`.
//!
//! `whoami` takes no option and no operand. `hostname` serves `-s`,
//! `--short`, `-f`, `--fqdn`, `--long`; an operand, which would set the name,
//! is refused as GNU's is for a caller who is not root. With no host name it
//! prints `localhost`. `uname` serves `-s`, `-n`, `-r`, `-v`, `-m`, `-p`,
//! `-i`, `-o`, `-a` and their long names `--kernel-name`, `--nodename`,
//! `--kernel-release`, `--kernel-version`, `--machine`, `--processor`,
//! `--hardware-platform`, `--operating-system`, `--all`; a name the host
//! does not give prints `unknown`.

use super::Prog;
use super::{Forms, getopt, long, misuse, unserved, usage};
use crate::machine::{Flow, Reply, Request};

const USAGE: i32 = 1;
/// What `hostname` prints when the host gives no name.
const NO_HOST_NAME: &str = "localhost";
/// What `uname` prints for a name the host does not give.
const UNKNOWN: &str = "unknown";
/// `uname -r`: the release of the shell.
pub const KERNEL_RELEASE: &str = env!("CARGO_PKG_VERSION");
/// `uname -v`.
pub const KERNEL_VERSION: &str = "shell";
/// `uname -m`: the machine the shell runs in, a WebAssembly module.
pub const MACHINE: &str = "wasm32";
/// The user ID GNU's `whoami` names when it finds no name.
const USER_ID: u32 = 1000;

const WHOAMI: Forms = Forms {
    flags: "",
    valued: "",
    long: &[unserved("help"), unserved("version")],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    status: USAGE,
};

pub async fn whoami(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let operands = match getopt(args, &WHOAMI) {
        Ok((_, operands)) => operands,
        Err(error) => return misuse(prog, &WHOAMI, error).await,
    };
    if let Some(extra) = operands.first() {
        return usage(prog, &format!("extra operand ‘{extra}’"), USAGE).await;
    }
    match host_value(prog, "user").await? {
        Some(name) => {
            prog.out(format!("{name}\n").as_bytes()).await?;
            Ok(0)
        }
        _ => {
            prog.err(&format!("cannot find name for user ID {USER_ID}"))
                .await?;
            Ok(USAGE)
        }
    }
}

const HOSTNAME: Forms = Forms {
    flags: "sf",
    valued: "",
    long: &[
        long("short", 's', false),
        long("fqdn", 'f', false),
        long("long", 'f', false),
        unserved("alias"),
        unserved("domain"),
        unserved("file"),
        unserved("ip-address"),
        unserved("all-ip-addresses"),
        unserved("all-fqdns"),
        unserved("nis"),
        unserved("boot"),
        unserved("help"),
        unserved("version"),
    ],
    unserved: "adFiIAybVh",
    numbers: false,
    stops: false,
    attached: "",
    status: USAGE,
};

pub async fn hostname(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let operands = match getopt(args, &HOSTNAME) {
        Ok((_, operands)) => operands,
        Err(error) => return misuse(prog, &HOSTNAME, error).await,
    };
    if !operands.is_empty() {
        prog.err("you must be root to change the host name").await?;
        return Ok(USAGE);
    }
    let name = host_value(prog, "hostname").await?;
    let name = name.as_deref().unwrap_or(NO_HOST_NAME);
    prog.out(format!("{name}\n").as_bytes()).await?;
    Ok(0)
}

/// A value the host gives by `name`, or `None` when it gives none.
async fn host_value(prog: &mut Prog<'_>, name: &str) -> Result<Option<String>, Flow> {
    let reply = prog
        .request(Request::Value {
            name: name.to_owned(),
        })
        .await?;
    Ok(match reply {
        Reply::Text(text) if !text.is_empty() => Some(text),
        _ => None,
    })
}

const UNAME: Forms = Forms {
    flags: "snrvmpioa",
    valued: "",
    long: &[
        long("all", 'a', false),
        long("kernel-name", 's', false),
        long("nodename", 'n', false),
        long("kernel-release", 'r', false),
        long("kernel-version", 'v', false),
        long("machine", 'm', false),
        long("processor", 'p', false),
        long("hardware-platform", 'i', false),
        long("operating-system", 'o', false),
        unserved("help"),
        unserved("version"),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    status: USAGE,
};

pub async fn uname(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &UNAME) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &UNAME, error).await,
    };
    if let Some(extra) = operands.first() {
        return usage(prog, &format!("extra operand ‘{extra}’"), USAGE).await;
    }
    let letters: Vec<char> = options.iter().map(|(letter, _)| *letter).collect();
    let all = letters.contains(&'a');
    let wanted = |letter: char| all || letters.contains(&letter);
    let asks = |letter: char| wanted(letter) || (letters.is_empty() && letter == 's');
    let system = if asks('s') || wanted('o') {
        host_value(prog, "system").await?
    } else {
        None
    };
    let host = if wanted('n') {
        host_value(prog, "hostname").await?
    } else {
        None
    };
    let system = system.as_deref().unwrap_or(UNKNOWN);
    let host = host.as_deref().unwrap_or(UNKNOWN);
    // GNU's order; an unknown processor or platform is left out of `-a`.
    let fields = [
        ('s', system),
        ('n', host),
        ('r', KERNEL_RELEASE),
        ('v', KERNEL_VERSION),
        ('m', MACHINE),
        ('p', UNKNOWN),
        ('i', UNKNOWN),
        ('o', system),
    ];
    let mut printed: Vec<&str> = fields
        .iter()
        .filter(|(letter, _)| {
            if all && matches!(letter, 'p' | 'i') {
                letters.contains(letter)
            } else {
                wanted(*letter)
            }
        })
        .map(|(_, value)| *value)
        .collect();
    if printed.is_empty() {
        printed.push(system);
    }
    prog.out(format!("{}\n", printed.join(" ")).as_bytes())
        .await?;
    Ok(0)
}
