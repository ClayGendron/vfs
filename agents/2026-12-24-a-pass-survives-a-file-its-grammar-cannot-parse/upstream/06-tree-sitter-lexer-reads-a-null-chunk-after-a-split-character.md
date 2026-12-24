Not part of what is filed: everything above the line.

**File in:** `tree-sitter/tree-sitter`. It is the least of the reports, since it needs a host whose `read` ends the document partway through a character it has begun.

**The tracker could not be read: search it before filing.** Its `github.com` pages were refused (403) by the network the draft was made on. A web search found no matching issue, which shows little.

**Write past a buffer:** no. It is a read through a null pointer.

**A fault of the core, and not of a patch:** it reproduces on the published sources of both versions. A `read` that always answers the same text for the same offset does not reach it, `ts_parser_parse_string` included. A host that cuts input short, for example to limit work, does.

**Security policy.** None was found. `SECURITY.md`, `.github/SECURITY.md` and `docs/SECURITY.md` are absent from the repository's default branch, and from the organization's `.github` repository (each answered 404 at `https://raw.githubusercontent.com/tree-sitter/tree-sitter/HEAD/...` and `https://raw.githubusercontent.com/tree-sitter/.github/HEAD/...`, where other files answered 200). Whether the repository's Security tab accepts private reports could not be read.

**AI policy.** `docs/src/6-contributing.md` says: "No copy-pasted LLM output in issues, PR descriptions or comments" and "All AI use must be disclosed". This text is machine-written, so it is source material and cannot be filed as it stands. See the [README](README.md).

**Reproduction:** run on 2026-12-24 on 64-bit Linux with gcc, exactly as printed and again with tree-sitter 0.26.13; same outcomes.

---

# Lexer dereferences a null chunk when `read` reports the end inside a multi-byte character

## What happens

When a chunk ends partway through a multi-byte character, the lexer calls `read` again at the same offset. If that call reports the end of the document by writing zero to `bytes_read`, the chunk pointer is set to `NULL`, and the decoder is still called on it with length 0. The UTF-8 decoder reads the first byte without checking the length, which is a segmentation fault.

It needs a `read` that ends the document at an offset where it has already returned a partial character, such as a host that cuts input short. Found while parsing untrusted files.

## Reproduce

```c
// repro.c
#include <stdio.h>
#include <tree_sitter/api.h>

const TSLanguage *tree_sitter_python(void);

// Returns the first byte of a two-byte character, then the end of the document.
static const char *read_input(void *payload, uint32_t byte, TSPoint point, uint32_t *length) {
  int *calls = payload;
  *length = (*calls)++ == 0 ? 1 : 0;
  return "\xc3";
}

int main(void) {
  int calls = 0;
  TSParser *parser = ts_parser_new();
  ts_parser_set_language(parser, tree_sitter_python());
  TSInput input = {&calls, read_input, TSInputEncodingUTF8, NULL};
  TSTree *tree = ts_parser_parse(parser, NULL, input);
  printf("parsed, %d reads\n", calls);
  ts_tree_delete(tree);
  ts_parser_delete(parser);
}
```

```sh
curl -sL https://static.crates.io/crates/tree-sitter/tree-sitter-0.27.3.crate | tar xz
curl -sL https://static.crates.io/crates/tree-sitter-python/tree-sitter-python-0.25.0.crate | tar xz
cc -g -Itree-sitter-0.27.3/include -Itree-sitter-0.27.3/src -o repro repro.c \
  tree-sitter-0.27.3/src/lib.c tree-sitter-python-0.25.0/src/parser.c tree-sitter-python-0.25.0/src/scanner.c
./repro
```

No output, exit status 139 (SIGSEGV). On 0.26.13, AddressSanitizer reports a read at address 0 in `ts_decode_utf8`, called from `ts_lexer__get_lookahead`.

## Expected

The document ends there and the parse returns a tree.

## Versions

tree-sitter 0.27.3 and 0.26.13. The code is unchanged on the default branch as of 2026-12-24. Any grammar will do; tree-sitter-python 0.25.0 is used above. Linux x86-64, gcc.

## Where

`lib/src/lexer.c`, `ts_lexer__get_lookahead`: the second `decode` call, after `ts_lexer__get_chunk` (line 137 in 0.27.3, 130 in 0.26.13).

## Possible fix

After fetching the fresh chunk, treat a size of zero as the end of input, the way the start of the same function already does. With that change on 0.26.13 a longer input that had crashed no longer did.
