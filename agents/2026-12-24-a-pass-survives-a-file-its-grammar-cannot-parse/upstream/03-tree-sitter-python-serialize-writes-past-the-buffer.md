Not part of what is filed: everything above the line.

**File in:** `tree-sitter/tree-sitter-python`. Its bug form asks for the sections below under its own names, and for a box ticked that existing issues were searched.

**The tracker could not be read: search it before filing.** Its `github.com` pages were refused (403) by the network the draft was made on. **Probably a duplicate.** An earlier search of GitHub recorded issue 350, open since 2026-09-15, as covering this function. Its title was not recorded and its text was not read. The reproduction below may serve better as a comment there than as a new issue.

**Write past a buffer:** yes, 1 byte.

**Security policy.** None was found. `SECURITY.md`, `.github/SECURITY.md` and `docs/SECURITY.md` are absent from the repository's default branch, and from the organization's `.github` repository (each answered 404 at `https://raw.githubusercontent.com/tree-sitter/tree-sitter-python/HEAD/...` and `https://raw.githubusercontent.com/tree-sitter/.github/HEAD/...`, where other files answered 200). Whether the repository's Security tab accepts private reports could not be read.

**AI policy.** This repository has no policy of its own that was found. The tree-sitter project's forbids copy-pasted LLM output in issues and asks for disclosure, and may be held to apply here. This text is machine-written. See the [README](README.md).

**Reproduction:** run on 2026-12-24 on 64-bit Linux with gcc, exactly as printed and again with tree-sitter 0.26.13; same outcomes. The AddressSanitizer line comes from a separate run in which a wrapper handed `serialize` a heap buffer of exactly 1,024 bytes. The fix named was tried on this one input only.

---

# Scanner `serialize` writes 1 byte past the buffer with 511 indents and an open string

## What happens

511 nested blocks with a string inside the innermost one make the external scanner serialize 1,025 bytes into a 1,024-byte buffer. The parser's assertion then aborts the process. Built with `NDEBUG`, it is a segmentation fault. Found while parsing untrusted files.

## Reproduce

```c
// repro.c
#include <stdio.h>
#include <tree_sitter/api.h>

const TSLanguage *tree_sitter_python(void);

int main(void) {
  static char text[1 << 20];
  uint32_t size = fread(text, 1, sizeof text, stdin);
  TSParser *parser = ts_parser_new();
  ts_parser_set_language(parser, tree_sitter_python());
  TSTree *tree = ts_parser_parse_string(parser, NULL, text, size);
  printf("parsed %u bytes\n", size);
  ts_tree_delete(tree);
  ts_parser_delete(parser);
}
```

```sh
curl -sL https://static.crates.io/crates/tree-sitter/tree-sitter-0.27.3.crate | tar xz
curl -sL https://static.crates.io/crates/tree-sitter-python/tree-sitter-python-0.25.0.crate | tar xz
cc -g -Itree-sitter-0.27.3/include -Itree-sitter-0.27.3/src -o repro repro.c \
  tree-sitter-0.27.3/src/lib.c tree-sitter-python-0.25.0/src/parser.c tree-sitter-python-0.25.0/src/scanner.c
python3 -c 'print("".join(" " * n + "if x:\n" for n in range(511)) + " " * 511 + "y = \"a\"")' > a.py
./repro < a.py
```

The input is 133,890 bytes. Output, exit status 134:

```text
repro: tree-sitter-0.27.3/src/./parser.c:420: ts_parser__external_scanner_serialize: Assertion `length <= 1024' failed.
```

Given a heap buffer of exactly 1,024 bytes, `serialize` is reported by AddressSanitizer: `heap-buffer-overflow`, `WRITE of size 1`, at `src/scanner.c:386`.

## Expected

Deep nesting parses, or yields an error tree, with at most 1,024 bytes written.

## Versions

tree-sitter-python 0.25.0, the newest on crates.io as of 2026-12-24, with tree-sitter 0.27.3 and 0.26.13. `src/scanner.c` is identical on the default branch at that date. Linux x86-64, gcc.

## Where

`src/scanner.c:383`, the indent loop in `tree_sitter_python_external_scanner_serialize`. It writes 2 bytes for each indent while `size` is below the limit. Two header bytes and one open delimiter make `size` odd, so it reaches 1,023, passes the condition, and ends at 1,025.

## Possible fix

Make the condition leave room for the 2 bytes an iteration writes. With that change the input above parses. Indents past the limit are still dropped from the saved state, as they are today.
