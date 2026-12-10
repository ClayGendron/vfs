//! The shell's glob matcher costs time linear in the text: each law runs one
//! pattern over a text and the same text doubled, and holds the counted steps
//! of the second to at most twice the first plus a constant. Its answers are
//! pinned to the memoized walk on every small pattern and text, and to cases
//! written from the rules of the bash manual.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]
#![allow(clippy::arithmetic_side_effects)]

use shell::host::MemoryHost;
use shell::machine::pattern::{MatchOptions, Pattern};

fn pattern(source: &str) -> Pattern {
    let chars: Vec<(char, bool)> = source.chars().map(|c| (c, false)).collect();
    Pattern::compile(&chars, false)
}

fn a_run(n: usize) -> Vec<char> {
    std::iter::repeat_n('a', n).collect()
}

/// Steps on the doubled text are at most twice the steps on the text, plus slack.
fn assert_linear(name: &str, small: u64, large: u64) {
    assert!(small > 0, "{name}: no steps counted");
    assert!(
        large <= 2 * small + 1_000,
        "{name}: {small} steps, then {large} on twice the text"
    );
}

// ---------------------------------------------------------------------------
// Counted laws
// ---------------------------------------------------------------------------

#[test]
fn a_pattern_of_many_stars_costs_steps_linear_in_the_text() {
    let compiled = pattern("*a*a*a*a*a*a*a*a*b");
    let mut counts = Vec::new();
    for n in [2_000, 4_000] {
        let mut steps = 0;
        let found = compiled.matches_counted(&a_run(n), MatchOptions::default(), &mut steps);
        assert!(!found);
        counts.push(steps);
    }
    assert_linear("[[ == ]]", counts[0], counts[1]);
}

#[test]
fn replacing_every_match_costs_steps_linear_in_the_text() {
    let compiled = pattern("a*b");
    let mut counts = Vec::new();
    for n in [400, 800] {
        let text = a_run(n);
        let mut steps = 0;
        assert_eq!(compiled.find(&text, 0, false, &mut steps), None);
        counts.push(steps);
    }
    assert_linear("${x//a*b/}", counts[0], counts[1]);
}

#[test]
fn cutting_an_affix_costs_steps_linear_in_the_text() {
    let compiled = pattern("a*b*a");
    for (prefix, longest) in [(true, true), (true, false), (false, true), (false, false)] {
        let mut counts = Vec::new();
        for n in [400, 800] {
            let mut steps = 0;
            let cut = compiled.cut(&a_run(n), prefix, longest, false, &mut steps);
            assert_eq!(cut, None);
            counts.push(steps);
        }
        assert_linear("${x#} and ${x%}", counts[0], counts[1]);
    }
}

#[test]
fn a_thousand_stars_answer_without_a_frame_limit() {
    let source = "*a".repeat(3_000);
    let text = a_run(3_000);
    assert!(pattern(&source).matches_chars(&text, MatchOptions::default()));
    assert!(!pattern(&format!("{source}b")).matches_chars(&text, MatchOptions::default()));
}

// ---------------------------------------------------------------------------
// Answers against the memoized walk
// ---------------------------------------------------------------------------

/// Every string over `alphabet` of length at most `max`.
fn strings(alphabet: &[&str], max: usize) -> Vec<String> {
    let mut all = vec![String::new()];
    let mut last = vec![String::new()];
    for _ in 0..max {
        let mut next = Vec::new();
        for prefix in &last {
            for piece in alphabet {
                next.push(format!("{prefix}{piece}"));
            }
        }
        all.extend(next.iter().cloned());
        last = next;
    }
    all
}

#[test]
fn every_small_pattern_answers_as_the_walk_does() {
    let patterns = strings(&["a", "b", "*", "?", "[ab]", "[!a]"], 4);
    let texts = strings(&["a", "b", "c"], 5);
    for source in &patterns {
        let compiled = pattern(source);
        for text in &texts {
            let chars: Vec<char> = text.chars().collect();
            for options in [
                MatchOptions::default(),
                MatchOptions {
                    nocase: true,
                    ..MatchOptions::default()
                },
            ] {
                assert_eq!(
                    compiled.matches_chars(&chars, options),
                    compiled.matches_by_walk(&chars, options),
                    "{source} over {text}"
                );
            }
            for (prefix, longest) in [(true, true), (true, false), (false, true), (false, false)] {
                assert_eq!(
                    compiled.cut(&chars, prefix, longest, false, &mut 0),
                    compiled.cut_by_walk(&chars, prefix, longest, MatchOptions::default(), &mut 0),
                    "cut {source} from {text}, prefix {prefix}, longest {longest}"
                );
            }
            for from in 0..=chars.len() {
                assert_eq!(
                    compiled.find(&chars, from, false, &mut 0),
                    compiled.find_by_walk(&chars, from, MatchOptions::default(), &mut 0),
                    "find {source} in {text} from {from}"
                );
            }
        }
    }
}

#[test]
fn a_path_pattern_answers_as_the_walk_does() {
    let patterns = strings(&["a", ".", "/", "*", "?", "[.a]"], 3);
    let texts = strings(&["a", ".", "/"], 4);
    for dotglob in [false, true] {
        let options = MatchOptions {
            path: true,
            dotglob,
            ..MatchOptions::default()
        };
        for source in &patterns {
            let compiled = pattern(source);
            for text in &texts {
                let chars: Vec<char> = text.chars().collect();
                assert_eq!(
                    compiled.matches_chars(&chars, options),
                    compiled.matches_by_walk(&chars, options),
                    "{source} over {text}, dotglob {dotglob}"
                );
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Answers from the bash manual's rules, through a line
// ---------------------------------------------------------------------------

fn line(source: &str) -> String {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    let outcome = host.run(source, config);
    String::from_utf8(outcome.stdout).unwrap()
}

#[test]
fn the_four_constructs_answer_as_the_manual_says() {
    let cases = [
        // `*` matches any string, `?` one character, `[...]` one of a set.
        ("[[ abc == a*c ]] && echo y || echo n", "y\n"),
        ("[[ abc == a?c ]] && echo y || echo n", "y\n"),
        ("[[ abc == a[!b]c ]] && echo y || echo n", "n\n"),
        ("case xay in *a*) echo y;; *) echo n;; esac", "y\n"),
        // `#` cuts the shortest prefix, `##` the longest; `%` and `%%` likewise a suffix.
        (
            "x=a.b.c; echo ${x#*.} ${x##*.} ${x%.*} ${x%%.*}",
            "b.c c a.b a\n",
        ),
        // `//` replaces every longest match; `/` the first; `/#` and `/%` anchor.
        (
            "x=aXbXc; echo ${x//X/-} ${x/X/-} ${x/#a/-} ${x/%c/-}",
            "a-b-c a-bXc -XbXc aXbX-\n",
        ),
        ("x=abcabc; echo ${x//b*/-} ${x//?/.}", "a- ......\n"),
        ("x=abc; echo \"${x//x*/-}\" \"${x/#/-}\"", "abc -abc\n"),
        // `nocasematch` folds case for the four `/` forms only, never for `#` or `%`.
        (
            "shopt -s nocasematch; x=ABC; echo ${x#a} ${x%c} ${x/b/-} ${x//[b]/-} ${x/#a/-} \
             ${x/%c/-} ${x##a*} ${x%%b*}",
            "ABC ABC A-C A-C -BC AB- ABC ABC\n",
        ),
    ];
    for (source, expected) in cases {
        assert_eq!(line(source), expected, "{source}");
    }
}

#[test]
fn the_slow_lines_answer() {
    let x = "a".repeat(20_000);
    let source = format!(
        "x={x}; [[ $x == *a*a*a*a*a*a*a*a*b ]] && echo y || echo n; y=${{x//a*b/}}; echo ${{#y}}; \
         echo ${{#x}} ${{x##*a*b}} ${{x%%a*b}} | wc -c"
    );
    assert_eq!(line(&source), "n\n20000\n40008\n");
}

#[test]
fn a_long_literal_before_a_star_costs_steps_by_the_text_not_the_pattern() {
    let n = 20_000;
    let text = a_run(n);
    for m in [2_000, 4_000] {
        let mut chars: Vec<(char, bool)> = std::iter::repeat_n(('a', true), m).collect();
        chars.push(('*', false));
        let compiled = Pattern::compile(&chars, false);
        let mut steps = 0;
        assert!(compiled.matches_counted(&text, MatchOptions::default(), &mut steps));
        // A few steps per live position per character, whatever the literal's length.
        let bound = 8 * (n + m) as u64;
        assert!(
            steps <= bound,
            "a literal of {m} then *: {steps} steps, bound {bound}"
        );
    }
}
