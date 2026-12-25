Not part of what is filed: everything above the line.

**File in:** `tree-sitter-grammars/tree-sitter-yaml`.

**The tracker could not be read: search it before filing.** Its `github.com` pages were refused (403) by the network the draft was made on. **Probably a duplicate.** An earlier search of GitHub recorded issue 48 and pull request 47, both open since 2026-08-11, as covering this function. Their titles were not recorded and their text was not read. The reproduction and the exact threshold below may serve better as a comment there than as a new issue.

**Write past a buffer:** yes, 2 bytes.

**Security policy.** None was found. `SECURITY.md`, `.github/SECURITY.md` and `docs/SECURITY.md` are absent from the repository's default branch, and from the organization's `.github` repository (each answered 404 at `https://raw.githubusercontent.com/tree-sitter-grammars/tree-sitter-yaml/HEAD/...` and `https://raw.githubusercontent.com/tree-sitter-grammars/.github/HEAD/...`, where other files answered 200). Whether the repository's Security tab accepts private reports could not be read.

**AI policy.** This repository has no policy of its own that was found. The tree-sitter project's forbids copy-pasted LLM output in issues and asks for disclosure, and may be held to apply here. This text is machine-written. See the [README](README.md).

**Reproduction:** run on 2026-12-24 on 64-bit Linux with gcc, exactly as printed and again with tree-sitter 0.26.13; same outcomes. The AddressSanitizer line comes from a separate run in which a wrapper handed `serialize` a heap buffer of exactly 1,024 bytes.

---

# Scanner `serialize` writes 2 bytes past the buffer at 254 levels of nesting

## What happens

A document with 254 or more nested block levels makes the external scanner serialize 1,026 bytes into a 1,024-byte buffer. The parser's assertion then aborts the process. Built with `NDEBUG`, it is a segmentation fault. A 508-byte file is enough. Found while parsing untrusted files.

## Reproduce

```c
// repro.c
#include <stdio.h>
#include <tree_sitter/api.h>

const TSLanguage *tree_sitter_yaml(void);

int main(void) {
  static char text[1 << 20];
  uint32_t size = fread(text, 1, sizeof text, stdin);
  TSParser *parser = ts_parser_new();
  ts_parser_set_language(parser, tree_sitter_yaml());
  TSTree *tree = ts_parser_parse_string(parser, NULL, text, size);
  printf("parsed %u bytes\n", size);
  ts_tree_delete(tree);
  ts_parser_delete(parser);
}
```

```sh
curl -sL https://static.crates.io/crates/tree-sitter/tree-sitter-0.27.3.crate | tar xz
curl -sL https://static.crates.io/crates/tree-sitter-yaml/tree-sitter-yaml-0.7.2.crate | tar xz
cc -g -Itree-sitter-0.27.3/include -Itree-sitter-0.27.3/src -o repro repro.c \
  tree-sitter-0.27.3/src/lib.c tree-sitter-yaml-0.7.2/src/parser.c tree-sitter-yaml-0.7.2/src/scanner.c
python3 -c 'print("- " * 254, end="")' > a.yaml
./repro < a.yaml
```

Output, exit status 134:

```text
repro: tree-sitter-0.27.3/src/./parser.c:420: ts_parser__external_scanner_serialize: Assertion `length <= 1024' failed.
```

With 253 levels it prints `parsed 506 bytes`. Given a heap buffer of exactly 1,024 bytes, `serialize` is reported by AddressSanitizer: `heap-buffer-overflow`, `WRITE of size 2`, at `src/scanner.c:183`.

## Expected

Deep nesting parses, or yields an error tree, with at most 1,024 bytes written.

## Versions

tree-sitter-yaml 0.7.2, the newest on crates.io as of 2026-12-24, with tree-sitter 0.27.3 and 0.26.13. `serialize` is unchanged on the default branch at that date. Linux x86-64, gcc.

## Where

`src/scanner.c:180`, the loop in `serialize`. It writes 10 bytes first and then 4 for each level while `size` is below the limit. At 253 levels written, `size` is 1,022, the condition still holds, and the next 4 bytes end at 1,026.

## Possible fix

Make the condition leave room for the 4 bytes an iteration writes. With that one change, inputs of 253 to 128,000 levels parsed. Levels past the limit are still dropped from the saved state, as they are today.
