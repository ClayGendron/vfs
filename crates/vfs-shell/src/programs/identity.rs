//! The programs that name who and where: `whoami`, `hostname` and `uname`.
//! None reads the server it runs on: `whoami` prints the principal the host
//! says the line runs as, through the `user` value, and `hostname` and
//! `uname` print constants naming vfs, so no line learns the server's user,
//! name or kernel.
//!
//! `whoami` takes no option and no operand. `hostname` prints `vfs`, and
//! serves `-s`, `--short`, `-f`, `--fqdn`, `--long`; an operand, which would
//! set the name, is refused as GNU's is for a caller who is not root. `uname`
//! serves `-s`, `-n`, `-r`, `-v`, `-m`, `-p`, `-i`, `-o`, `-a` and their long
//! names `--kernel-name`, `--nodename`, `--kernel-release`, `--kernel-version`,
//! `--machine`, `--processor`, `--hardware-platform`, `--operating-system`,
//! `--all`.

use super::Prog;
use super::pure::{Forms, getopt, long, misuse, unserved, usage};
use crate::machine::{Flow, Reply, Request};

const USAGE: i32 = 1;
/// The name `hostname` and `uname -n` print.
pub const HOST_NAME: &str = "vfs";
/// `uname -s`: never `Linux`, since no kernel runs the line.
pub const KERNEL_NAME: &str = "vfs";
/// `uname -r`: the release of the shell.
pub const KERNEL_RELEASE: &str = env!("CARGO_PKG_VERSION");
/// `uname -v`.
pub const KERNEL_VERSION: &str = "vfs-shell";
/// `uname -m`: the machine the shell runs in, a WebAssembly module.
pub const MACHINE: &str = "wasm32";
/// `uname -o`.
pub const OPERATING_SYSTEM: &str = "vfs";
/// The user ID GNU's `whoami` names when it finds no name.
const USER_ID: u32 = 1000;

const WHOAMI: Forms = Forms {
    flags: "",
    valued: "",
    long: &[unserved("help"), unserved("version")],
    unserved: "",
    numbers: false,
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
    let reply = prog
        .request(Request::Value {
            name: "user".to_owned(),
        })
        .await?;
    match reply {
        Reply::Text(name) if !name.is_empty() => {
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
    prog.out(format!("{HOST_NAME}\n").as_bytes()).await?;
    Ok(0)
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
    // GNU's order; an unknown processor or platform is left out of `-a`.
    let fields = [
        ('s', KERNEL_NAME),
        ('n', HOST_NAME),
        ('r', KERNEL_RELEASE),
        ('v', KERNEL_VERSION),
        ('m', MACHINE),
        ('p', "unknown"),
        ('i', "unknown"),
        ('o', OPERATING_SYSTEM),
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
        printed.push(KERNEL_NAME);
    }
    prog.out(format!("{}\n", printed.join(" ")).as_bytes())
        .await?;
    Ok(0)
}
