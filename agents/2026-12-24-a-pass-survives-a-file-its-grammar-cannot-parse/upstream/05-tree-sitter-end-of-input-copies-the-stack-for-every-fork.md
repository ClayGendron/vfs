Not part of what is filed: everything above the line.

**File in:** `tree-sitter/tree-sitter`. The three grammars share the cause, which is in the core.

**The tracker could not be read: search it before filing.** Its `github.com` pages were refused (403) by the network the draft was made on. A web search found no matching issue, which shows little.

**Write past a buffer:** no. It is a use of memory out of proportion to the input.

**Security policy.** None was found. `SECURITY.md`, `.github/SECURITY.md` and `docs/SECURITY.md` are absent from the repository's default branch, and from the organization's `.github` repository (each answered 404 at `https://raw.githubusercontent.com/tree-sitter/tree-sitter/HEAD/...` and `https://raw.githubusercontent.com/tree-sitter/.github/HEAD/...`, where other files answered 200). Whether the repository's Security tab accepts private reports could not be read.

**AI policy.** `docs/src/6-contributing.md` says: "No copy-pasted LLM output in issues, PR descriptions or comments" and "All AI use must be disclosed". This text is machine-written, so it is source material and cannot be filed as it stands. See the [README](README.md).

**Reproduction:** run on 2026-12-24 on 64-bit Linux with gcc, exactly as printed and again with tree-sitter 0.26.13. The table was measured with the core built at `-O1`. C# was run with 0.23.5 and with 0.25.1, the newest. Run it with a memory limit, such as `ulimit -v 6000000`: 64 KB exhausts 6 GB.

---

# Memory grows faster than the input at end of input: 32 KB of `a<` takes 2.3 GB with the Java, C# and Groovy grammars

## What happens

Input made of a repeated `a<` leaves a parse stack with many forks. Accepting the end of input then walks the whole stack and copies the list of subtrees at every fork, up to 64 iterators at a time. Doubling the input multiplies the peak by about three.

| Input | Java 0.23.5 | C# 0.25.1 | Groovy 0.1.2 |
|---|---|---|---|
| 8 KB | 252 MB | 222 MB | 253 MB |
| 16 KB | 687 MB | 663 MB | 689 MB |
| 32 KB | 2,298 MB | 2,282 MB | 2,299 MB |

It happens within one step, so the progress callback of `ts_parser_parse_with_options` does not run during it and cannot stop it. Found while parsing untrusted files.

## Reproduce

```c
// repro.c
#include <stdio.h>
#include <sys/resource.h>
#include <tree_sitter/api.h>

const TSLanguage *tree_sitter_java(void);

int main(void) {
  static char text[1 << 20];
  uint32_t size = fread(text, 1, sizeof text, stdin);
  TSParser *parser = ts_parser_new();
  ts_parser_set_language(parser, tree_sitter_java());
  TSTree *tree = ts_parser_parse_string(parser, NULL, text, size);
  struct rusage usage;
  getrusage(RUSAGE_SELF, &usage);
  printf("parsed %u bytes, peak %ld MB\n", size, usage.ru_maxrss / 1024);
  ts_tree_delete(tree);
  ts_parser_delete(parser);
}
```

```sh
curl -sL https://static.crates.io/crates/tree-sitter/tree-sitter-0.27.3.crate | tar xz
curl -sL https://static.crates.io/crates/tree-sitter-java/tree-sitter-java-0.23.5.crate | tar xz
cc -g -Itree-sitter-0.27.3/include -Itree-sitter-0.27.3/src -o repro repro.c \
  tree-sitter-0.27.3/src/lib.c tree-sitter-java-0.23.5/src/parser.c
python3 -c 'print("a<" * 16384, end="")' > a.java
./repro < a.java
```

It prints `parsed 32768 bytes, peak 2298 MB`. A 64 KB input under a 6 GB limit ends with `tree-sitter failed to allocate 655360 bytes` and an abort.

## Expected

Memory roughly in proportion to the input, or a point at which the host can stop the parse.

## Versions

tree-sitter 0.27.3 and 0.26.13 with tree-sitter-java 0.23.5, tree-sitter-c-sharp 0.25.1 and 0.23.5, and tree-sitter-groovy 0.1.2. The code named below is unchanged on the default branch as of 2026-12-24. Linux x86-64, gcc.

## Where

- `lib/src/stack.c`, `stack__iter`: the `ts_subtree_array_copy` for each extra link (line 420 in 0.27.3, 394 in 0.26.13). `MAX_ITERATOR_COUNT` bounds the iterators alive at once and not the subtrees copied.
- `lib/src/parser.c`, `ts_parser__accept`: the call to `ts_stack_pop_all`, which walks to the bottom of the stack.

## Possible fix

Bound the subtrees one walk may copy, and follow a single path once past it, as the iterator limit already does. In an experiment on 0.26.13 with a bound of 1,048,576, the Java input peaked at 46 MB. Sharing the common tail between iterators would avoid the copies altogether; that was not tried.
