//! Option specifications and manual option docs for file and directory programs.

use super::{CommandSpec, doc, l, long, long_only, lv, optional, optional_long, s, sv, unserved};

pub const CHMOD: CommandSpec = CommandSpec {
    flags: "f",
    valued: "",
    long: &[
        unserved("changes"),
        unserved("dereference"),
        unserved("recursive"),
        unserved("no-dereference"),
        unserved("no-preserve-root"),
        unserved("preserve-root"),
        long("quiet", 'f', false),
        unserved("reference"),
        long("silent", 'f', false),
        unserved("verbose"),
    ],
    unserved: "Rcvh",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[doc(
        &[s('f'), l("quiet"), l("silent")],
        "print no message for a FILE that cannot be changed",
    )],
};

pub const CP: CommandSpec = CommandSpec {
    flags: "rRanvfipPLdu",
    valued: "t",
    long: &[
        long("archive", 'a', false),
        unserved("attributes-only"),
        unserved("backup"),
        unserved("copy-contents"),
        unserved("debug"),
        long("dereference", 'L', false),
        long("force", 'f', false),
        long("interactive", 'i', false),
        unserved("link"),
        long("no-clobber", 'n', false),
        long("no-dereference", 'P', false),
        unserved("no-preserve"),
        unserved("no-target-directory"),
        unserved("one-file-system"),
        unserved("parents"),
        unserved("keep-directory-symlink"),
        optional("preserve", 'p'),
        long("recursive", 'r', false),
        unserved("remove-destination"),
        unserved("sparse"),
        unserved("reflink"),
        unserved("strip-trailing-slashes"),
        unserved("suffix"),
        unserved("symbolic-link"),
        long("target-directory", 't', true),
        optional("update", 'u'),
        long("verbose", 'v', false),
        unserved("context"),
    ],
    unserved: "Tl",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(&[s('a'), l("archive")], "the same as -r"),
        doc(
            &[s('r'), s('R'), l("recursive")],
            "copy each directory and all it holds",
        ),
        doc(
            &[s('n'), l("no-clobber")],
            "do not replace a file that exists",
        ),
        doc(
            &[s('t'), lv("target-directory", "DIRECTORY")],
            "copy each SOURCE into DIRECTORY",
        ),
        doc(
            &[lv("update", "WHEN")],
            "none is -n; none-fail refuses a DEST that exists and exits 1; all and older have no effect",
        ),
        doc(&[s('v'), l("verbose")], "print a line for each file copied"),
        doc(
            &[s('i'), l("interactive")],
            "prompt before replacing a file that exists",
        ),
        doc(&[s('f'), l("force")], "accepted and has no effect"),
        doc(&[s('d'), s('p'), s('u')], "accepted and has no effect"),
        doc(&[s('L'), l("dereference")], "accepted and has no effect"),
        doc(&[s('P'), l("no-dereference")], "accepted and has no effect"),
        doc(&[lv("preserve", "ATTR_LIST")], "accepted and has no effect"),
    ],
};

pub const FILE: CommandSpec = CommandSpec {
    flags: "b",
    valued: "",
    long: &[
        long("brief", 'b', false),
        long_only("mime-type", "mime-type", false),
        unserved("mime"),
        unserved("mime-encoding"),
        unserved("files-from"),
        unserved("separator"),
    ],
    unserved: "ifFzZLhkr0NnpsCcmeEdlPS",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('b'), l("brief")],
            "print the kind alone, with no name before it",
        ),
        doc(
            &[l("mime-type")],
            "print inode/directory, inode/x-empty, text/plain or application/octet-stream",
        ),
    ],
};

pub const LS: CommandSpec = CommandSpec {
    flags: "aARdrFpl1CxhNUf",
    valued: "",
    long: &[
        long("all", 'a', false),
        unserved("escape"),
        long("directory", 'd', false),
        unserved("dired"),
        unserved("full-time"),
        unserved("group-directories-first"),
        long("human-readable", 'h', false),
        unserved("inode"),
        unserved("kibibytes"),
        unserved("numeric-uid-gid"),
        unserved("no-group"),
        unserved("hide-control-chars"),
        long("reverse", 'r', false),
        unserved("size"),
        unserved("width"),
        long("almost-all", 'A', false),
        unserved("ignore-backups"),
        optional("classify", 'F'),
        unserved("file-type"),
        unserved("si"),
        unserved("dereference-command-line"),
        unserved("dereference-command-line-symlink-to-dir"),
        unserved("hide"),
        unserved("ignore"),
        unserved("indicator-style"),
        unserved("dereference"),
        long("literal", 'N', false),
        unserved("quote-name"),
        unserved("quoting-style"),
        long("recursive", 'R', false),
        unserved("format"),
        unserved("show-control-chars"),
        unserved("sort"),
        unserved("tabsize"),
        unserved("time"),
        unserved("time-style"),
        unserved("zero"),
        optional_long("color", "color"),
        unserved("hyperlink"),
        unserved("block-size"),
        unserved("context"),
        unserved("author"),
    ],
    unserved: "St",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 2,
    docs: &[
        doc(
            &[s('a'), l("all")],
            "list names that begin with ., and . and ..",
        ),
        doc(
            &[s('A'), l("almost-all")],
            "list names that begin with ., but not . and ..",
        ),
        doc(
            &[s('d'), l("directory")],
            "list a directory itself, not its entries",
        ),
        doc(
            &[s('F')],
            "mark directories with / and executable files with *",
        ),
        doc(
            &[lv("classify", "WHEN")],
            "-F when WHEN is always; never and auto mark none",
        ),
        doc(&[s('l')], "print the mode and the kind before each name"),
        doc(&[s('p')], "mark directories with /"),
        doc(&[s('r'), l("reverse")], "reverse the order"),
        doc(&[s('R'), l("recursive")], "list each directory below, too"),
        doc(
            &[s('1'), s('C'), s('f'), s('U'), s('x')],
            "accepted and has no effect",
        ),
        doc(&[s('h'), l("human-readable")], "accepted and has no effect"),
        doc(&[s('N'), l("literal")], "accepted and has no effect"),
        doc(&[lv("color", "WHEN")], "accepted and has no effect"),
    ],
};

pub const MKDIR: CommandSpec = CommandSpec {
    flags: "pv",
    valued: "m",
    long: &[
        long("mode", 'm', true),
        long("parents", 'p', false),
        long("verbose", 'v', false),
        unserved("context"),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('m'), lv("mode", "MODE")],
            "refuse a MODE chmod would refuse; MODE is not applied",
        ),
        doc(
            &[s('p'), l("parents")],
            "create missing parents; a DIRECTORY that exists is no error",
        ),
        doc(
            &[s('v'), l("verbose")],
            "print a line for each directory created",
        ),
    ],
};

pub const MV: CommandSpec = CommandSpec {
    flags: "fnuvi",
    valued: "t",
    long: &[
        unserved("backup"),
        unserved("context"),
        unserved("debug"),
        unserved("exchange"),
        long("force", 'f', false),
        long("interactive", 'i', false),
        long("no-clobber", 'n', false),
        unserved("no-copy"),
        unserved("no-target-directory"),
        unserved("strip-trailing-slashes"),
        unserved("suffix"),
        long("target-directory", 't', true),
        optional("update", 'u'),
        long("verbose", 'v', false),
    ],
    unserved: "T",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('n'), l("no-clobber")],
            "do not replace a file that exists",
        ),
        doc(
            &[s('i'), l("interactive")],
            "prompt before replacing a file that exists",
        ),
        doc(&[s('f'), l("force")], "do not prompt; overrides -i and -n"),
        doc(
            &[s('t'), lv("target-directory", "DIRECTORY")],
            "move each SOURCE into DIRECTORY",
        ),
        doc(
            &[lv("update", "WHEN")],
            "none is -n; none-fail refuses a DEST that exists and exits 1; all and older have no effect",
        ),
        doc(&[s('v'), l("verbose")], "print a line for each file moved"),
        doc(&[s('u')], "accepted and has no effect"),
    ],
};

pub const RM: CommandSpec = CommandSpec {
    flags: "dfirvIR",
    valued: "",
    long: &[
        long("dir", 'd', false),
        long("force", 'f', false),
        optional_long("interactive", "interactive"),
        unserved("one-file-system"),
        unserved("no-preserve-root"),
        unserved("preserve-root"),
        long("recursive", 'r', false),
        long("verbose", 'v', false),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(&[s('d'), l("dir")], "remove an empty directory"),
        doc(
            &[s('f'), l("force")],
            "ignore a FILE that does not exist; never ask",
        ),
        doc(&[s('i')], "ask before each removal"),
        doc(&[s('I')], "ask once, before more than three FILEs or -r"),
        doc(
            &[lv("interactive", "WHEN")],
            "WHEN never, once (-I) or always (-i, the default)",
        ),
        doc(
            &[s('r'), s('R'), l("recursive")],
            "remove each directory and all it holds",
        ),
        doc(
            &[s('v'), l("verbose")],
            "print a line for each file removed",
        ),
    ],
};

pub const RMDIR: CommandSpec = CommandSpec {
    flags: "pv",
    valued: "",
    long: &[
        long_only(
            "ignore-fail-on-non-empty",
            "ignore-fail-on-non-empty",
            false,
        ),
        long("parents", 'p', false),
        long("verbose", 'v', false),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[l("ignore-fail-on-non-empty")],
            "say nothing of a DIRECTORY that is not empty",
        ),
        doc(
            &[s('p'), l("parents")],
            "remove each parent DIRECTORY names, in turn",
        ),
        doc(
            &[s('v'), l("verbose")],
            "print a line for each directory removed",
        ),
    ],
};

pub const STAT: CommandSpec = CommandSpec {
    flags: "L",
    valued: "c",
    long: &[
        long("format", 'c', true),
        long_only("printf", "printf", true),
        long("dereference", 'L', false),
        unserved("file-system"),
        unserved("terse"),
        unserved("cached"),
    ],
    unserved: "ft",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('c'), lv("format", "FORMAT")],
            "print FORMAT and a newline for each FILE",
        ),
        doc(
            &[lv("printf", "FORMAT")],
            r"print FORMAT for each FILE, reading \n, \t and \\",
        ),
        doc(&[s('L'), l("dereference")], "accepted and has no effect"),
    ],
};

pub const TOUCH: CommandSpec = CommandSpec {
    flags: "acfhm",
    valued: "",
    long: &[
        unserved("time"),
        long("no-create", 'c', false),
        unserved("date"),
        unserved("reference"),
        long("no-dereference", 'h', false),
    ],
    unserved: "drt",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('c'), l("no-create")],
            "create no FILE; set the time of those that exist",
        ),
        doc(&[s('a'), s('f'), s('m')], "accepted and has no effect"),
        doc(&[s('h'), l("no-dereference")], "accepted and has no effect"),
    ],
};

pub const TREE: CommandSpec = CommandSpec {
    flags: "ad",
    valued: "LIP",
    long: &[
        long_only("noreport", "noreport", false),
        unserved("dirsfirst"),
        unserved("filelimit"),
        unserved("du"),
    ],
    unserved: "lfxRiqNQpugshDFvtcUrSnCAXJHTo",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(&[s('a')], "draw the names that begin with ., too"),
        doc(&[s('d')], "draw directories only"),
        doc(
            &[sv('I', "PATTERN")],
            "leave out each name that matches PATTERN",
        ),
        doc(
            &[sv('L', "LEVEL")],
            "draw at most LEVEL levels below each DIRECTORY",
        ),
        doc(
            &[sv('P', "PATTERN")],
            "draw only the files that match PATTERN, and directories",
        ),
        doc(&[l("noreport")], "leave out the last line"),
    ],
};
