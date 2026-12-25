Not part of what is filed: everything above the line.

**File in:** `tree-sitter/tree-sitter`.

**The tracker could not be read: search it before filing.** Its `github.com` pages were refused (403) by the network the draft was made on. One related item is known: pull request 3318, "Improve handling of serialization buffer overflows", found through a web search and not opened. By the search's summary it was prompted by the Julia grammar and gave native builds a clearer place to crash, while a WebAssembly parse fails without a crash. Its state was not read. The assertion therefore looks deliberate, and the report asks for more than was chosen there. No other issue was found.

**Write past a buffer:** yes. The grammar's scanner makes the write; the core supplies the buffer and checks late.

**Security policy.** None was found. `SECURITY.md`, `.github/SECURITY.md` and `docs/SECURITY.md` are absent from the repository's default branch, and from the organization's `.github` repository (each answered 404 at `https://raw.githubusercontent.com/tree-sitter/tree-sitter/HEAD/...` and `https://raw.githubusercontent.com/tree-sitter/.github/HEAD/...`, where other files answered 200). Whether the repository's Security tab accepts private reports could not be read.

**AI policy.** `docs/src/6-contributing.md` says: "No copy-pasted LLM output in issues, PR descriptions or comments" and "All AI use must be disclosed". This text is machine-written, so it is source material and cannot be filed as it stands. See the [README](README.md).

**Reproduction:** run on 2026-12-24 on 64-bit Linux with gcc, exactly as printed and again with tree-sitter 0.26.13; same outcomes.

---

# External scanner state longer than the buffer is detected only after it has overwritten parser memory

## What happens

After an external token, the parser calls the scanner's `serialize` with `lexer.debug_buffer`, which holds `TREE_SITTER_SERIALIZATION_BUFFER_SIZE` (1,024) bytes. It checks the returned length with `ts_assert` afterwards. If a scanner writes more, the bytes past the end have already landed on the next member of `TSParser`, the `stack` pointer.

With assertions on, the process aborts. With `NDEBUG` defined there is no check, and the same input is a segmentation fault. Staying within the buffer is the scanner's duty, but the grammars for YAML 0.7.2, Python 0.25.0 and Ruby 0.23.1 can each exceed it on small or moderate input. A program that parses untrusted files is then ended by one file. Found while parsing untrusted files.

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
python3 -c 'print("- " * 1100, end="")' > a.yaml
./repro < a.yaml
```

Output, exit status 134:

```text
repro: tree-sitter-0.27.3/src/./parser.c:420: ts_parser__external_scanner_serialize: Assertion `length <= 1024' failed.
```

Adding `-DNDEBUG` to the `cc` line gives no output and exit status 139 (SIGSEGV).

## Expected

The parse fails and the process survives, whether or not `NDEBUG` is defined. The WebAssembly path already does this.

## Versions

tree-sitter 0.27.3 and 0.26.13, with tree-sitter-yaml 0.7.2. The assertion is also on the default branch as of 2026-12-24. Linux x86-64, gcc.

## Where

- `lib/src/parser.c`, `ts_parser__external_scanner_serialize`: the assertion after the call (line 420 in 0.27.3, 409 in 0.26.13).
- `lib/src/lexer.h:37`: `debug_buffer`, the last member of `Lexer`, which is the first member of `TSParser`.
- `lib/src/wasm_store.c`, `ts_wasm_store_call_scanner_serialize`: a length over the limit sets the error flag and returns 0.

## Possible fix

Replace the assertion with a check that sets `has_scanner_error` and returns 0, and have `ts_parser__lex` return before it uses the state. That alone does not undo the write, so `debug_buffer` would also need slack beyond the documented limit. With both changes and a 4,096-byte buffer on 0.26.13, inputs for all three grammars ended with no tree and no crash. Slack does not contain a scanner that ignores the limit altogether.
