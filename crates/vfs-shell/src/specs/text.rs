//! Option specifications and manual option docs for text-processing programs.

use super::{CommandSpec, doc, l, long, long_only, lv, optional, s, unserved};

pub const BASENAME: CommandSpec = CommandSpec {
    flags: "az",
    valued: "s",
    long: &[
        long("multiple", 'a', false),
        long("suffix", 's', true),
        long("zero", 'z', false),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(&[s('a'), l("multiple")], "read every operand as a NAME"),
        doc(
            &[s('s'), lv("suffix", "SUFFIX")],
            "remove SUFFIX from each NAME; implies -a",
        ),
        doc(
            &[s('z'), l("zero")],
            "end each line with a NUL byte, not a newline",
        ),
    ],
};

pub const CAT: CommandSpec = CommandSpec {
    flags: "AbeEnstTuv",
    valued: "",
    long: &[
        long("number-nonblank", 'b', false),
        long("number", 'n', false),
        long("squeeze-blank", 's', false),
        long("show-nonprinting", 'v', false),
        long("show-ends", 'E', false),
        long("show-tabs", 'T', false),
        long("show-all", 'A', false),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(&[s('A'), l("show-all")], "the same as -vET"),
        doc(
            &[s('b'), l("number-nonblank")],
            "number the lines that are not empty",
        ),
        doc(&[s('e')], "the same as -vE"),
        doc(&[s('E'), l("show-ends")], "print $ at the end of each line"),
        doc(&[s('n'), l("number")], "number every line"),
        doc(
            &[s('s'), l("squeeze-blank")],
            "print one empty line for a run of them",
        ),
        doc(&[s('t')], "the same as -vT"),
        doc(&[s('T'), l("show-tabs")], "print each tab as ^I"),
        doc(&[s('u')], "accepted and has no effect"),
        doc(
            &[s('v'), l("show-nonprinting")],
            "show control bytes as ^X and M-X, not tabs",
        ),
    ],
};

pub const CUT: CommandSpec = CommandSpec {
    flags: "sn",
    valued: "bcdf",
    long: &[
        long("bytes", 'b', true),
        long("characters", 'c', true),
        long("delimiter", 'd', true),
        long("fields", 'f', true),
        long("only-delimited", 's', false),
        long_only("output-delimiter", "output-delimiter", true),
        long_only("complement", "complement", false),
        unserved("zero-terminated"),
        unserved("whitespace-delimited"),
        unserved("no-partial"),
    ],
    unserved: "z",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(&[s('b'), lv("bytes", "LIST")], "select only these bytes"),
        doc(
            &[s('c'), lv("characters", "LIST")],
            "select only these characters",
        ),
        doc(
            &[s('d'), lv("delimiter", "DELIM")],
            "separate fields by DELIM, not by a tab",
        ),
        doc(&[s('f'), lv("fields", "LIST")], "select only these fields"),
        doc(&[s('n')], "accepted and has no effect"),
        doc(
            &[s('s'), l("only-delimited")],
            "skip lines with no delimiter, with -f",
        ),
        doc(&[l("complement")], "select what LIST does not name"),
        doc(
            &[lv("output-delimiter", "STRING")],
            "join the selected fields with STRING",
        ),
    ],
};

pub const DIRNAME: CommandSpec = CommandSpec {
    flags: "z",
    valued: "",
    long: &[long("zero", 'z', false)],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[doc(
        &[s('z'), l("zero")],
        "end each line with a NUL byte, not a newline",
    )],
};

pub const HEAD: CommandSpec = CommandSpec {
    flags: "qv",
    valued: "cn",
    long: &[
        long("bytes", 'c', true),
        long("lines", 'n', true),
        long("quiet", 'q', false),
        long("silent", 'q', false),
        long("verbose", 'v', false),
        unserved("zero-terminated"),
    ],
    unserved: "z",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('c'), lv("bytes", "[-]NUM")],
            "print the first NUM bytes; with -, all but the last",
        ),
        doc(
            &[s('n'), lv("lines", "[-]NUM")],
            "print the first NUM lines; with -, all but the last",
        ),
        doc(
            &[s('q'), l("quiet"), l("silent")],
            "never print the name headers",
        ),
        doc(&[s('v'), l("verbose")], "always print the name headers"),
    ],
};

pub const NL: CommandSpec = CommandSpec {
    flags: "p",
    valued: "bhfnwsvi",
    long: &[
        long("body-numbering", 'b', true),
        long("header-numbering", 'h', true),
        long("footer-numbering", 'f', true),
        long("starting-line-number", 'v', true),
        long("line-increment", 'i', true),
        long("no-renumber", 'p', false),
        unserved("join-blank-lines"),
        long("number-separator", 's', true),
        long("number-width", 'w', true),
        long("number-format", 'n', true),
        unserved("section-delimiter"),
    ],
    unserved: "dl",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('b'), lv("body-numbering", "STYLE")],
            "number body lines by STYLE",
        ),
        doc(
            &[s('h'), lv("header-numbering", "STYLE")],
            "number header lines by STYLE",
        ),
        doc(
            &[s('f'), lv("footer-numbering", "STYLE")],
            "number footer lines by STYLE",
        ),
        doc(
            &[s('n'), lv("number-format", "FORMAT")],
            "place each number by FORMAT; rn by default",
        ),
        doc(
            &[s('w'), lv("number-width", "N")],
            "make each number N columns wide; 6 by default",
        ),
        doc(
            &[s('s'), lv("number-separator", "STRING")],
            "put STRING after each number, not a tab",
        ),
        doc(&[s('v'), lv("starting-line-number", "N")], "number from N"),
        doc(
            &[s('i'), lv("line-increment", "N")],
            "add N to the number for each numbered line",
        ),
        doc(
            &[s('p'), l("no-renumber")],
            "go on numbering across sections",
        ),
    ],
};

pub const PRINTENV: CommandSpec = CommandSpec {
    flags: "",
    valued: "",
    long: &[unserved("null")],
    unserved: "0",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 2,
    docs: &[],
};

pub const SEQ: CommandSpec = CommandSpec {
    flags: "w",
    valued: "s",
    long: &[
        unserved("format"),
        long("separator", 's', true),
        long("equal-width", 'w', false),
    ],
    unserved: "f",
    numbers: true,
    stops: true,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('s'), lv("separator", "STRING")],
            "separate the numbers by STRING, not a newline",
        ),
        doc(
            &[s('w'), l("equal-width")],
            "pad the numbers with leading zeros to one width",
        ),
    ],
};

pub const SORT: CommandSpec = CommandSpec {
    flags: "nghrfbdVMuscCz",
    valued: "ktoST",
    long: &[
        long("ignore-leading-blanks", 'b', false),
        optional("check", 'c'),
        unserved("compress-program"),
        unserved("debug"),
        long("dictionary-order", 'd', false),
        long("ignore-case", 'f', false),
        unserved("files0-from"),
        long("general-numeric-sort", 'g', false),
        unserved("ignore-nonprinting"),
        long("key", 'k', true),
        unserved("merge"),
        long("month-sort", 'M', false),
        long("numeric-sort", 'n', false),
        long("human-numeric-sort", 'h', false),
        long("version-sort", 'V', false),
        unserved("random-sort"),
        unserved("random-source"),
        unserved("sort"),
        long("output", 'o', true),
        long("reverse", 'r', false),
        long("stable", 's', false),
        unserved("batch-size"),
        long("buffer-size", 'S', true),
        long("field-separator", 't', true),
        long("temporary-directory", 'T', true),
        long("unique", 'u', false),
        long("zero-terminated", 'z', false),
        unserved("parallel"),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 2,
    docs: &[
        doc(
            &[s('b'), l("ignore-leading-blanks")],
            "skip the blanks at the start of each key",
        ),
        doc(
            &[s('d'), l("dictionary-order")],
            "compare only blanks, letters and digits",
        ),
        doc(
            &[s('f'), l("ignore-case")],
            "compare letters without regard to case",
        ),
        doc(
            &[s('g'), l("general-numeric-sort")],
            "compare as general numbers",
        ),
        doc(
            &[s('h'), l("human-numeric-sort")],
            "compare human numbers, such as 2K and 1G",
        ),
        doc(
            &[s('M'), l("month-sort")],
            "compare month names, JAN to DEC",
        ),
        doc(&[s('n'), l("numeric-sort")], "compare as numbers"),
        doc(&[s('r'), l("reverse")], "reverse the order"),
        doc(&[s('V'), l("version-sort")], "compare as version numbers"),
        doc(&[s('c'), s('C')], "check that the input is sorted"),
        doc(&[lv("check", "WORD")], "-c, or -C with quiet or silent"),
        doc(
            &[s('k'), lv("key", "KEYDEF")],
            "sort by a key: F[.C][OPTS][,F[.C][OPTS]]",
        ),
        doc(
            &[s('o'), lv("output", "FILE")],
            "write to FILE, not to standard output",
        ),
        doc(
            &[s('s'), l("stable")],
            "keep lines with equal keys in their input order",
        ),
        doc(
            &[s('S'), lv("buffer-size", "SIZE")],
            "accepted and has no effect",
        ),
        doc(
            &[s('t'), lv("field-separator", "SEP")],
            "separate fields by SEP, not by blanks",
        ),
        doc(
            &[s('T'), lv("temporary-directory", "DIR")],
            "accepted and has no effect",
        ),
        doc(
            &[s('u'), l("unique")],
            "print one line of each run of equal lines",
        ),
        doc(
            &[s('z'), l("zero-terminated")],
            "end each line with a NUL byte, not a newline",
        ),
    ],
};

pub const TAIL: CommandSpec = CommandSpec {
    flags: "qvfF",
    valued: "cn",
    long: &[
        long("bytes", 'c', true),
        optional("follow", 'f'),
        long("lines", 'n', true),
        unserved("max-unchanged-stats"),
        unserved("pid"),
        long("quiet", 'q', false),
        unserved("retry"),
        long("silent", 'q', false),
        unserved("sleep-interval"),
        long("verbose", 'v', false),
        unserved("zero-terminated"),
        unserved("debug"),
    ],
    unserved: "z",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('c'), lv("bytes", "[+]NUM")],
            "print the last NUM bytes; with +, from byte NUM",
        ),
        doc(&[s('f'), s('F')], "accepted and has no effect"),
        doc(
            &[lv("follow", "HOW")],
            "accepted and has no effect; HOW is name or descriptor",
        ),
        doc(
            &[s('n'), lv("lines", "[+]NUM")],
            "print the last NUM lines; with +, from line NUM",
        ),
        doc(
            &[s('q'), l("quiet"), l("silent")],
            "never print the name headers",
        ),
        doc(&[s('v'), l("verbose")], "always print the name headers"),
    ],
};

pub const TEE: CommandSpec = CommandSpec {
    flags: "aip",
    valued: "",
    long: &[
        long("append", 'a', false),
        long("ignore-interrupts", 'i', false),
        optional("output-error", 'p'),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('a'), l("append")],
            "append to each FILE, do not replace it",
        ),
        doc(
            &[s('i'), l("ignore-interrupts")],
            "accepted and has no effect",
        ),
        doc(&[s('p')], "accepted and has no effect"),
        doc(
            &[lv("output-error", "MODE")],
            "accepted and has no effect; MODE is warn, warn-nopipe, exit or exit-nopipe",
        ),
    ],
};

pub const TR: CommandSpec = CommandSpec {
    flags: "cCdst",
    valued: "",
    long: &[
        long("complement", 'c', false),
        long("delete", 'd', false),
        long("squeeze-repeats", 's', false),
        long("truncate-set1", 't', false),
    ],
    unserved: "",
    numbers: false,
    stops: true,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('c'), s('C'), l("complement")],
            "use the bytes not in SET1",
        ),
        doc(&[s('d'), l("delete")], "delete the bytes of SET1"),
        doc(
            &[s('s'), l("squeeze-repeats")],
            "replace each run of one byte of the last SET by one",
        ),
        doc(
            &[s('t'), l("truncate-set1")],
            "cut SET1 to the length of SET2",
        ),
    ],
};

pub const UNIQ: CommandSpec = CommandSpec {
    flags: "cdDui",
    valued: "fsw",
    long: &[
        long("count", 'c', false),
        long("repeated", 'd', false),
        optional("all-repeated", 'D'),
        unserved("group"),
        long("ignore-case", 'i', false),
        long("unique", 'u', false),
        long("skip-fields", 'f', true),
        long("skip-chars", 's', true),
        long("check-chars", 'w', true),
        unserved("zero-terminated"),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(
            &[s('c'), l("count")],
            "print each line after the size of its run",
        ),
        doc(
            &[s('d'), l("repeated")],
            "print only lines that repeat, once each",
        ),
        doc(&[s('D')], "print every line that repeats"),
        doc(
            &[lv("all-repeated", "METHOD")],
            "-D; METHOD prepend or separate prints an empty line before or between runs; none is -D",
        ),
        doc(
            &[s('i'), l("ignore-case")],
            "compare letters without regard to case",
        ),
        doc(
            &[s('u'), l("unique")],
            "print only lines that do not repeat",
        ),
        doc(
            &[s('f'), lv("skip-fields", "N")],
            "skip the first N fields of each line",
        ),
        doc(
            &[s('s'), lv("skip-chars", "N")],
            "skip the first N characters of each line",
        ),
        doc(
            &[s('w'), lv("check-chars", "N")],
            "compare at most N characters",
        ),
    ],
};

pub const WC: CommandSpec = CommandSpec {
    flags: "lwcmL",
    valued: "",
    long: &[
        long("bytes", 'c', false),
        long("chars", 'm', false),
        long("lines", 'l', false),
        unserved("debug"),
        unserved("files0-from"),
        long("max-line-length", 'L', false),
        long("words", 'w', false),
        unserved("total"),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
    docs: &[
        doc(&[s('c'), l("bytes")], "print the count of bytes"),
        doc(&[s('m'), l("chars")], "print the count of characters"),
        doc(&[s('l'), l("lines")], "print the count of newlines"),
        doc(
            &[s('L'), l("max-line-length")],
            "print the length of the longest line",
        ),
        doc(&[s('w'), l("words")], "print the count of words"),
    ],
};
