//! Option specifications and manual option docs for system, clock, and shell-info programs.

use super::{CommandSpec, LongSpec, doc, l, long, long_only, lv, optional, s, sv, unserved};

const DATE_LONG: &[LongSpec] = &[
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

pub const DATE: CommandSpec = CommandSpec {
    flags: "Ru",
    valued: "dr",
    long: DATE_LONG,
    unserved: "fs",
    numbers: false,
    stops: false,
    attached: "I",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('d'), lv("date", "STRING")],
            "print the time STRING names, not now",
        ),
        doc(
            &[s('r'), lv("reference", "FILE")],
            "print the time FILE was last modified",
        ),
        doc(
            &[sv('I', "FMT"), lv("iso-8601", "FMT")],
            "print in ISO 8601; FMT is date, the default, hours, minutes, seconds or ns",
        ),
        doc(
            &[s('R'), l("rfc-email"), l("rfc-2822"), l("rfc-822")],
            "print as Tue, 14 Nov 2023 22:13:20 +0000",
        ),
        doc(
            &[s('u'), l("utc"), l("universal"), l("uct")],
            "accepted and has no effect",
        ),
    ],
};

pub const ENV: CommandSpec = CommandSpec {
    flags: "",
    valued: "",
    long: &[
        unserved("ignore-environment"),
        unserved("null"),
        unserved("unset"),
        unserved("chdir"),
        unserved("split-string"),
        unserved("debug"),
    ],
    unserved: "i0uCSv",
    numbers: false,
    stops: true,
    attached: "",
    unknown_as_unserved: false,
    status: 125,
    docs: &[],
};

pub const HOSTNAME: CommandSpec = CommandSpec {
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
    ],
    unserved: "adFiIAybVh",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('f'), l("fqdn"), l("long")],
            "accepted and has no effect",
        ),
        doc(&[s('s'), l("short")], "accepted and has no effect"),
    ],
};

pub const MAN: CommandSpec = CommandSpec {
    flags: "",
    valued: "",
    long: &[],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: true,
    status: 1,
    docs: &[],
};

pub const SLEEP: CommandSpec = CommandSpec {
    flags: "",
    valued: "",
    long: &[],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[],
};

pub const TIMEOUT: CommandSpec = CommandSpec {
    flags: "v",
    valued: "sk",
    long: &[
        long_only("preserve-status", "preserve-status", false),
        long("kill-after", 'k', true),
        long("signal", 's', true),
        long_only("foreground", "foreground", false),
        long("verbose", 'v', false),
    ],
    unserved: "",
    numbers: false,
    stops: true,
    attached: "",
    unknown_as_unserved: false,
    status: 125,
    docs: &[
        doc(
            &[l("preserve-status")],
            "exit 128 and SIGNAL's number when DURATION passes",
        ),
        doc(
            &[s('k'), lv("kill-after", "DURATION")],
            "accepted and has no effect",
        ),
        doc(
            &[s('s'), lv("signal", "SIGNAL")],
            "the signal -v names; KILL exits 137, not 124",
        ),
        doc(&[l("foreground")], "accepted and has no effect"),
        doc(&[s('v'), l("verbose")], "say when DURATION passes"),
    ],
};

pub const UNAME: CommandSpec = CommandSpec {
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
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(&[s('a'), l("all")], "print every field, but -p and -i"),
        doc(&[s('s'), l("kernel-name")], "print the system name"),
        doc(&[s('n'), l("nodename")], "print the host name"),
        doc(&[s('r'), l("kernel-release")], "print the shell's version"),
        doc(&[s('v'), l("kernel-version")], "print shell"),
        doc(&[s('m'), l("machine")], "print wasm32"),
        doc(&[s('p'), l("processor")], "print unknown"),
        doc(&[s('i'), l("hardware-platform")], "print unknown"),
        doc(&[s('o'), l("operating-system")], "print the system name"),
    ],
};

pub const WHICH: CommandSpec = CommandSpec {
    flags: "",
    valued: "",
    long: &[],
    unserved: "as",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 2,
    docs: &[],
};

pub const WHOAMI: CommandSpec = CommandSpec {
    flags: "",
    valued: "",
    long: &[],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[],
};
