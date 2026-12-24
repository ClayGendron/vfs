"""Bodies aimed at the other assertion, a scanner's own ``size == length`` on reading its state back. ``deserialize.py PROBE``."""

from __future__ import annotations

import sys

from child import parse

AIMED = {
    "ruby heredoc word of 200": ("ruby", "x = <<{w}\nhi\n{w}\n".replace("{w}", "A" * 200)),
    "ruby heredoc word of 300": ("ruby", "x = <<{w}\nhi\n{w}\n".replace("{w}", "A" * 300)),
    "ruby heredoc word of 900": ("ruby", "x = <<{w}\nhi\n{w}\n".replace("{w}", "A" * 900)),
    "ruby 150 open heredocs": ("ruby", "f(" + "<<A, " * 150 + "1)\n" + "hi\nA\n" * 150),
    "ruby 300 open heredocs": ("ruby", "f(" + "<<A, " * 300 + "1)\n" + "hi\nA\n" * 300),
    "ruby 180 nested strings": ("ruby", "x = " + '"#{' * 180 + "1" + '}"' * 180 + "\n"),
    "ruby 300 nested strings": ("ruby", "x = " + '"#{' * 300 + "1" + '}"' * 300 + "\n"),
    "bash 120 heredocs": ("bash", "cat " + "<<A " * 120 + "\n" + "hi\nA\n" * 120),
    "bash 300 heredocs": ("bash", "cat " + "<<A " * 300 + "\n" + "hi\nA\n" * 300),
    "bash heredoc word of 900": ("bash", "cat <<{w}\nhi\n{w}\n".replace("{w}", "A" * 900)),
    "php 160 nested heredocs": ("php", "<?php $x = " + "<<<A\n{$a[" * 160 + "1" + "]}\nA\n" * 160 + ";"),
    "php heredoc word of 900": ("php", "<?php $x = <<<{w}\nhi\n{w};\n".replace("{w}", "A" * 900)),
    "csharp 200 nested strings": ("csharp", "var x = " + '$"{' * 200 + "1" + '}"' * 200 + ";\n"),
    "csharp 300 nested strings": ("csharp", "var x = " + '$"{' * 300 + "1" + '}"' * 300 + ";\n"),
    "hcl 200 nested templates": ("hcl", "a = " + '"${' * 200 + "1" + '}"' * 200 + "\n"),
    "hcl heredoc word of 120": ("hcl", "a = <<{w}\nhi\n{w}\n".replace("{w}", "A" * 120)),
    "elm 600 nested lets": ("elm", "x =\n" + "".join(" " * n + "let\n" for n in range(1, 600)) + " " * 600 + "a = 1\n"),
    "vim heredoc word of 31": ("vim", "let x =<< {w}\nhi\n{w}\n".replace("{w}", "A" * 31)),
    "vim heredoc word of 40": ("vim", "let x =<< {w}\nhi\n{w}\n".replace("{w}", "A" * 40)),
    "vim heredoc word not ascii": ("vim", "let x =<< {w}\nhi\n{w}\n".replace("{w}", "é" * 20)),
    "ocaml quoted id of 1023": ("ocaml", "let x = {{w}|hi|{w}}\n".replace("{w}", "a" * 1023)),
    "ocaml quoted id of 1024": ("ocaml", "let x = {{w}|hi|{w}}\n".replace("{w}", "a" * 1024)),
    "r 1100 brackets": ("r", "x <- " + "(" * 1100 + "1" + ")" * 1100 + "\n"),
    "rst 1100 indents": ("rst", "".join(" " * n + "* a\n\n" for n in range(1100))),
}

if __name__ == "__main__":
    for name, (grammar, text) in AIMED.items():
        body = text.encode() + b"# tail\n" * 400
        for options in (("raw",), ("shim",)):
            row = parse(sys.argv[1], grammar, body, *options)
            print(
                name,
                options[0],
                row["outcome"],
                row.get("signal", ""),
                row.get("said", "")[-90:],
                row.get("overflow", ""),
            )
