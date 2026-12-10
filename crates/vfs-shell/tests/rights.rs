//! `test -r`, `test -w` and `ls -l`'s mode column over the reference host: the letters follow
//! what the host says the caller may read and write, `x` follows the stored bit, and `ls -l`
//! asks no request per row.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use shell::host::{MemoryHost, Outcome};

/// `/work` holds one file at each pair of rights, an executable one and two directories.
fn host() -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/work/open");
    host.add_dir("/work/shut");
    host.set_access("/work/shut", true, false);
    host.add_file("/work/both", b"both\n");
    host.add_file("/work/read", b"read\n");
    host.set_access("/work/read", true, false);
    host.add_file("/work/named", b"named\n");
    host.set_access("/work/named", false, false);
    host.add_file("/work/write", b"write\n");
    host.set_access("/work/write", false, true);
    host.add_executable("/work/run", b"echo run\n");
    host.set_access("/work/run", true, false);
    host
}

fn run_on(host: &mut MemoryHost, source: &str) -> Outcome {
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    host.run(source, config)
}

fn stdout(source: &str) -> String {
    String::from_utf8(run_on(&mut host(), source).stdout).unwrap()
}

/// The requests of `outcome`, without their keys.
fn requests(outcome: &Outcome) -> Vec<String> {
    outcome
        .requests
        .iter()
        .filter_map(|r| r.split_once(' ').map(|(_, request)| request.to_owned()))
        .collect()
}

// ---------------------------------------------------------------------------
// test -r and test -w
// ---------------------------------------------------------------------------

#[test]
fn test_r_and_w_answer_what_the_host_says_the_caller_may_do() {
    // (name, -r, -w)
    let table = [
        ("both", true, true),
        ("read", true, false),
        ("named", false, false),
        ("write", false, true),
        ("open", true, true),
        ("shut", true, false),
        ("absent", false, false),
    ];
    for (name, readable, writable) in table {
        for form in [
            format!("test -r {name}; echo $?; test -w {name}; echo $?"),
            format!("[ -r {name} ]; echo $?; [ -w {name} ]; echo $?"),
            format!("[[ -r {name} ]]; echo $?; [[ -w {name} ]]; echo $?"),
        ] {
            let expected = format!("{}\n{}\n", u8::from(!readable), u8::from(!writable));
            assert_eq!(stdout(&form), expected, "{form}");
        }
    }
}

#[test]
fn test_o_and_g_still_answer_whether_the_name_exists() {
    assert_eq!(
        stdout("test -O named; echo $?; [ -G named ]; echo $?"),
        "0\n0\n"
    );
    assert_eq!(stdout("test -O absent; echo $?"), "1\n");
}

#[test]
fn test_r_asks_one_stat_and_reads_nothing() {
    let outcome = run_on(&mut host(), "test -r both");
    assert_eq!(requests(&outcome), ["Stat { path: \"/work/both\" }"]);
}

// ---------------------------------------------------------------------------
// ls -l
// ---------------------------------------------------------------------------

#[test]
fn ls_long_prints_the_mode_column_first() {
    assert_eq!(
        stdout("ls -l"),
        concat!(
            "-rw-rw-rw- file      both\n",
            "---------- file      named\n",
            "drwxrwxrwx directory open\n",
            "-r--r--r-- file      read\n",
            "-r-xr-xr-x file      run\n",
            "dr-xr-xr-x directory shut\n",
            "--w--w--w- file      write\n",
        )
    );
}

#[test]
fn ls_long_of_operands_takes_each_operands_stat() {
    assert_eq!(
        stdout("ls -l read run"),
        "-r--r--r-- file      read\n-r-xr-xr-x file      run\n"
    );
    assert_eq!(stdout("ls -ld shut"), "dr-xr-xr-x directory shut\n");
    assert_eq!(stdout("ls -lF run"), "-r-xr-xr-x file      run*\n");
}

#[test]
fn ls_long_shows_a_subdirectorys_mode_from_its_entry() {
    let mut host = host();
    host.add_file("/work/shut/inner", b"x\n");
    host.set_access("/work/shut/inner", true, false);
    let out = String::from_utf8(run_on(&mut host, "ls -lR shut").stdout).unwrap();
    assert_eq!(out, "shut:\n-r--r--r-- file      inner\n");
}

#[test]
fn ls_long_all_shows_dot_as_the_listed_directory_and_dotdot_as_its_parent() {
    let mut first = host();
    first.set_access("/work", true, false);
    let out = String::from_utf8(run_on(&mut first, "ls -la shut").stdout).unwrap();
    assert_eq!(
        out, "dr-xr-xr-x directory .\ndr-xr-xr-x directory ..\n",
        "`.` is shut's mode and `..` is /work's"
    );
    let mut second = host();
    second.set_access("/work/shut", true, true);
    second.set_access("/work", true, false);
    let out = String::from_utf8(run_on(&mut second, "ls -la shut").stdout).unwrap();
    assert_eq!(out, "drwxrwxrwx directory .\ndr-xr-xr-x directory ..\n");
}

#[test]
fn ls_long_all_at_the_root_shows_dotdot_as_the_root_and_asks_no_more() {
    let mut host = host();
    host.set_access("/", true, false);
    let outcome = run_on(&mut host, "ls -la /");
    let out = String::from_utf8(outcome.stdout.clone()).unwrap();
    assert!(
        out.starts_with("dr-xr-xr-x directory .\ndr-xr-xr-x directory ..\n"),
        "{out}"
    );
    let stats = requests(&outcome)
        .into_iter()
        .filter(|r| r.starts_with("Stat"))
        .count();
    assert_eq!(stats, 1);
}

#[test]
fn ls_long_asks_what_plain_ls_asks_and_one_stat_of_the_parent_under_all() {
    assert_eq!(
        requests(&run_on(&mut host(), "ls -l")),
        requests(&run_on(&mut host(), "ls"))
    );
    let plain = requests(&run_on(&mut host(), "ls -a shut"));
    let long = requests(&run_on(&mut host(), "ls -la shut"));
    assert_eq!(long.len(), plain.len() + 1, "{long:?}");
    assert!(
        long.contains(&"Stat { path: \"/work\" }".to_owned()),
        "{long:?}"
    );
}

// ---------------------------------------------------------------------------
// stat -c %A and %a
// ---------------------------------------------------------------------------

#[test]
fn stat_prints_the_mode_ls_long_prints_and_its_octal_digits() {
    assert_eq!(
        stdout("stat -c '%A %a %n' both read named write run open shut"),
        concat!(
            "-rw-rw-rw- 666 both\n",
            "-r--r--r-- 444 read\n",
            "---------- 0 named\n",
            "--w--w--w- 222 write\n",
            "-r-xr-xr-x 555 run\n",
            "drwxrwxrwx 777 open\n",
            "dr-xr-xr-x 555 shut\n",
        )
    );
}

#[test]
fn stat_still_refuses_an_owner_or_a_time() {
    let outcome = run_on(&mut host(), "stat -c %U both");
    assert_eq!(outcome.status, 1);
    let stderr = String::from_utf8(outcome.stderr).unwrap();
    assert!(stderr.contains("%U is not supported"), "{stderr}");
}
