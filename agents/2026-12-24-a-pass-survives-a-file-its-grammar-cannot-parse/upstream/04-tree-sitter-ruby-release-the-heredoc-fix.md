Not part of what is filed: everything above the line.

**File in:** `tree-sitter/tree-sitter-ruby`. It is a request for a release and not a new defect. Its bug form is the only one offered, since blank issues are off.

**The tracker could not be read: search it before filing.** Its `github.com` pages were refused (403) by the network the draft was made on. No issue asking for this release is known. The fix is commit `ad907a69da0c8a4f7a943a7fe012712208da6dee` of 2026-03-10; the issue or pull request it came from was not read.

**Write past a buffer:** yes, 1 byte, for the first input. The second is a failed assertion with no write out of bounds. Both are fixed on the default branch, so the fix is already public.

**Security policy.** None was found. `SECURITY.md`, `.github/SECURITY.md` and `docs/SECURITY.md` are absent from the repository's default branch, and from the organization's `.github` repository (each answered 404 at `https://raw.githubusercontent.com/tree-sitter/tree-sitter-ruby/HEAD/...` and `https://raw.githubusercontent.com/tree-sitter/.github/HEAD/...`, where other files answered 200). Whether the repository's Security tab accepts private reports could not be read.

**AI policy.** This repository has no policy of its own that was found. The tree-sitter project's forbids copy-pasted LLM output in issues and asks for disclosure, and may be held to apply here. This text is machine-written. See the [README](README.md).

**Reproduction:** run on 2026-12-24 on 64-bit Linux with gcc, exactly as printed and again with tree-sitter 0.26.13; same outcomes. The same inputs were run against the fixed commit, whose `src/scanner.c` is identical to the default branch's, and parsed. The AddressSanitizer line comes from a separate run in which a wrapper handed `serialize` a heap buffer of exactly 1,024 bytes.

---

# Please release the heredoc serialization fix: 0.23.1 aborts on long heredoc words

## What happens

In 0.23.1, the newest release on crates.io, a long heredoc word ends the process in two ways. Both are fixed on the default branch by `ad907a6`, which has not been released.

- A word of 1,019 letters makes the scanner serialize 1,025 bytes into a 1,024-byte buffer, and the parser's assertion aborts. Built with `NDEBUG`, it is a segmentation fault.
- A word of 300 letters fails an assertion in the scanner's own `deserialize`.

Found while parsing untrusted files.

## Reproduce

```c
// repro.c
#include <stdio.h>
#include <tree_sitter/api.h>

const TSLanguage *tree_sitter_ruby(void);

int main(void) {
  static char text[1 << 20];
  uint32_t size = fread(text, 1, sizeof text, stdin);
  TSParser *parser = ts_parser_new();
  ts_parser_set_language(parser, tree_sitter_ruby());
  TSTree *tree = ts_parser_parse_string(parser, NULL, text, size);
  printf("parsed %u bytes\n", size);
  ts_tree_delete(tree);
  ts_parser_delete(parser);
}
```

```sh
curl -sL https://static.crates.io/crates/tree-sitter/tree-sitter-0.27.3.crate | tar xz
curl -sL https://static.crates.io/crates/tree-sitter-ruby/tree-sitter-ruby-0.23.1.crate | tar xz
cc -g -Itree-sitter-0.27.3/include -Itree-sitter-0.27.3/src -o repro repro.c \
  tree-sitter-0.27.3/src/lib.c tree-sitter-ruby-0.23.1/src/parser.c tree-sitter-ruby-0.23.1/src/scanner.c
python3 -c 'w = "A" * 1019; print(f"x = <<{w}\nhello\n{w}")' > a.rb
python3 -c 'w = "A" * 300; print(f"x = <<{w}\nhello\n{w}")' > b.rb
./repro < a.rb
./repro < b.rb
```

Output, exit status 134 for each:

```text
repro: tree-sitter-0.27.3/src/./parser.c:420: ts_parser__external_scanner_serialize: Assertion `length <= 1024' failed.
repro: tree-sitter-ruby-0.23.1/src/scanner.c:160: deserialize: Assertion `size == length' failed.
```

Given a heap buffer of exactly 1,024 bytes, `serialize` is reported on `a.rb` by AddressSanitizer: `heap-buffer-overflow` in the `memcpy` at `src/scanner.c:117`. With the sources at `ad907a6`, both files parse.

## Expected

A released version that contains `ad907a6`.

## Versions

tree-sitter-ruby 0.23.1 with tree-sitter 0.27.3 and 0.26.13. Linux x86-64, gcc.

## Where

- `src/scanner.c:110`, in `serialize`: the check allows for 2 bytes besides the word, and 4 are written.
- `src/scanner.c:116` and `:152`: the word's length is stored in one byte, so 300 is read back as 44, and the assertion at line 160 fails.

## Possible fix

Publish a release from the default branch.
