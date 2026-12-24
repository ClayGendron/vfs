"""Pure unit tests for :mod:`vfs.binding` — schema-driven word binding without a file system."""

from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Any, Literal

import pytest
from pydantic import BaseModel, ConfigDict, create_model

from vfs.binding import (
    BindingTable,
    BindJson,
    BindRefusal,
    BoundWords,
    FileReadRequest,
    alias_of,
    bind_words,
    words_take_stdin,
)
from vfs.tools import _ToolJsonSchema


class _Color(Enum):
    RED = "red"
    BLUE = "blue"


class _Target(BaseModel):
    name: str
    port: int = 80


def _schema_from_fields(**fields: Any) -> dict[str, Any]:
    config = ConfigDict(extra="forbid", val_json_bytes="base64", ser_json_bytes="base64", allow_inf_nan=False)
    model = create_model("TestArgs", __config__=config, **fields)
    schema = model.model_json_schema(schema_generator=_ToolJsonSchema)
    schema.pop("title", None)
    return schema


def test_every_row_binds_or_refuses() -> None:
    """Mutant: misclassify a schema row, coerce JSON types loosely, or break enum/base64/union/array binding."""
    schema = _schema_from_fields(
        text=(str, ""),
        blob=(bytes, b""),
        count=(int, 0),
        ratio=(float, 0.0),
        flag=(bool, False),
        mode=(Literal["fast", "slow"], "fast"),
        level=(Literal[1, 2], 1),
        always_true=(Literal[True], True),
        mixed_lit=(Literal["1", 1, "true", True], "1"),
        maybe_color=(_Color | None, None),
        colors=(list[_Color], []),
        maybe_colors=(list[_Color | None], []),
        tags=(list[str], []),
        nums=(list[int], []),
        blobs=(list[bytes], []),
        flags=(list[bool], []),
        targets=(list[_Target], []),
        target=(_Target | None, None),
        labels=(dict[str, str], {}),
        either=(int | str, 0),
        int_or_bool=(int | bool, 0),
        any_val=(Any, None),
    )
    table = BindingTable.from_schema("probe", schema)

    # String row: exact text, empty string via --text=, @path / @@text.
    r = bind_words(table, ["--text", "hello, world"], stdin_connected=False)
    assert isinstance(r, BoundWords) and r.values == {"text": "hello, world"} and r.file_reads == ()

    r_empty = bind_words(table, ["--text="], stdin_connected=False)
    assert isinstance(r_empty, BoundWords) and r_empty.values == {"text": ""}

    r_at = bind_words(table, ["--text", "@draft.md"], stdin_connected=False)
    assert isinstance(r_at, BoundWords) and r_at.values == {}
    assert r_at.file_reads == (FileReadRequest("text", "--text", "draft.md", False),)

    r_escaped = bind_words(table, ["--text", "@@literal"], stdin_connected=False)
    assert isinstance(r_escaped, BoundWords) and r_escaped.values == {"text": "@literal"} and r_escaped.file_reads == ()

    r_empty_at = bind_words(table, ["--text", "@"], stdin_connected=False)
    assert isinstance(r_empty_at, BindRefusal)

    # Base64 string row: standard, URL-safe, unpadded, empty, @path; refuses invalid base64, newlines, bad padding.
    for valid_b64 in ("", "aGk=", "aGk", "a-b_", "a+b/", "abc=", "abc", "abcd"):
        rb = bind_words(table, ["--blob", valid_b64], stdin_connected=False)
        assert isinstance(rb, BoundWords) and rb.values == {"blob": valid_b64}, valid_b64
    rb_at = bind_words(table, ["--blob", "@img.png"], stdin_connected=False)
    assert isinstance(rb_at, BoundWords) and rb_at.file_reads == (FileReadRequest("blob", "--blob", "img.png", True),)
    for bad_b64 in ("a+b_", "aGk\n", "aGk ", "a", "====", "a===", "ab==", "ab", "aGk==", "@@not-b64"):
        rb_bad = bind_words(table, ["--blob", bad_b64], stdin_connected=False)
        assert isinstance(rb_bad, BindRefusal), bad_b64

    # Integer row: JSON decimal integer grammar, exact arbitrary precision; refuses leading zero, +, float, hex, NaN.
    for word, expected in (("7", 7), ("-7", -7), ("0", 0), ("-0", 0), ("9007199254740993", 9007199254740993)):
        ri = bind_words(table, ["--count", word], stdin_connected=False)
        assert isinstance(ri, BoundWords) and ri.values["count"] == expected and type(ri.values["count"]) is int
    for bad_int in ("007", "+7", "7.0", "1e2", "0.5", "NaN", "Infinity", "1e309", ".5", "5.", "0x10", ""):
        ri_bad = bind_words(table, ["--count", bad_int], stdin_connected=False)
        assert isinstance(ri_bad, BindRefusal), bad_int

    # Number row: whole spelling stays exact int; fraction/exponent is float; NaN/Infinity/overflow refused.
    for word, expected, expected_type in (
        ("7", 7, int),
        ("-7", -7, int),
        ("-0", 0, int),
        ("9007199254740993", 9007199254740993, int),
        ("7.0", 7.0, float),
        ("1e2", 100.0, float),
        ("0.5", 0.5, float),
    ):
        rn = bind_words(table, ["--ratio", word], stdin_connected=False)
        assert isinstance(rn, BoundWords)
        assert rn.values["ratio"] == expected and type(rn.values["ratio"]) is expected_type
    for bad_num in ("007", "+7", "NaN", "Infinity", "-Infinity", "1e309", "-1e309", ".5", "5.", "0x10", ""):
        rn_bad = bind_words(table, ["--ratio", bad_num], stdin_connected=False)
        assert isinstance(rn_bad, BindRefusal), bad_num

    # Boolean row: --flag, --no-flag, --flag=true, --flag=false; bad =value refused.
    assert isinstance(rf1 := bind_words(table, ["--flag"], stdin_connected=False), BoundWords)
    assert rf1.values["flag"] is True
    assert isinstance(rf2 := bind_words(table, ["--no-flag"], stdin_connected=False), BoundWords)
    assert rf2.values["flag"] is False
    assert isinstance(rf3 := bind_words(table, ["--flag=true"], stdin_connected=False), BoundWords)
    assert rf3.values["flag"] is True
    assert isinstance(rf4 := bind_words(table, ["--flag=false"], stdin_connected=False), BoundWords)
    assert rf4.values["flag"] is False
    assert isinstance(bind_words(table, ["--flag=yes"], stdin_connected=False), BindRefusal)
    assert isinstance(bind_words(table, ["--flag=1"], stdin_connected=False), BindRefusal)

    # Enum / const row: string, integer, const bool, string-wins-on-tie, optional Enum, list[Enum].
    assert isinstance(rm := bind_words(table, ["--mode", "fast"], stdin_connected=False), BoundWords)
    assert rm.values["mode"] == "fast"
    assert isinstance(bind_words(table, ["--mode", "turbo"], stdin_connected=False), BindRefusal)

    assert isinstance(rl := bind_words(table, ["--level", "2"], stdin_connected=False), BoundWords)
    assert rl.values["level"] == 2 and type(rl.values["level"]) is int
    assert isinstance(bind_words(table, ["--level", "3"], stdin_connected=False), BindRefusal)

    # Literal[True] is a const (takes a word "true", refuses "false" and "1").
    assert isinstance(rt := bind_words(table, ["--always-true", "true"], stdin_connected=False), BoundWords)
    assert rt.values["always_true"] is True
    assert isinstance(bind_words(table, ["--always-true", "false"], stdin_connected=False), BindRefusal)
    assert isinstance(bind_words(table, ["--always-true", "1"], stdin_connected=False), BindRefusal)

    # String member wins when two members share a spelling (Literal["1", 1, "true", True]).
    assert isinstance(rm1 := bind_words(table, ["--mixed-lit", "1"], stdin_connected=False), BoundWords)
    assert rm1.values["mixed_lit"] == "1" and type(rm1.values["mixed_lit"]) is str
    assert isinstance(rm2 := bind_words(table, ["--mixed-lit", "true"], stdin_connected=False), BoundWords)
    assert rm2.values["mixed_lit"] == "true" and type(rm2.values["mixed_lit"]) is str

    # Optional Enum and list[Enum] / list[Enum | None].
    assert isinstance(rc := bind_words(table, ["--maybe-color", "red"], stdin_connected=False), BoundWords)
    assert rc.values["maybe_color"] == "red"
    assert isinstance(bind_words(table, ["--maybe-color", "green"], stdin_connected=False), BindRefusal)
    assert isinstance(
        rcs := bind_words(table, ["--colors", "red", "--colors", "blue"], stdin_connected=False), BoundWords
    )
    assert rcs.values["colors"] == ["red", "blue"]
    assert isinstance(
        rmcs := bind_words(table, ["--maybe-colors", "blue", "--maybe-colors", "red"], stdin_connected=False),
        BoundWords,
    )
    assert rmcs.values["maybe_colors"] == ["blue", "red"]

    # Array of scalars: repeats in order, comma kept as data, @ kept as literal text in array items.
    assert isinstance(
        rtags := bind_words(table, ["--tags", "a,b", "--tags", "@file", "--tags", "c"], stdin_connected=False),
        BoundWords,
    )
    assert rtags.values["tags"] == ["a,b", "@file", "c"] and rtags.file_reads == ()

    assert isinstance(rnums := bind_words(table, ["--nums", "1", "--nums", "2"], stdin_connected=False), BoundWords)
    assert rnums.values["nums"] == [1, 2]
    assert isinstance(bind_words(table, ["--nums", "1,2"], stdin_connected=False), BindRefusal)

    assert isinstance(
        rblobs := bind_words(table, ["--blobs", "aGk=", "--blobs", "abcd"], stdin_connected=False), BoundWords
    )
    assert rblobs.values["blobs"] == ["aGk=", "abcd"] and rblobs.file_reads == ()
    assert isinstance(bind_words(table, ["--blobs", "@not_a_read"], stdin_connected=False), BindRefusal)

    assert isinstance(
        rflags := bind_words(table, ["--flags", "true", "--flags", "false"], stdin_connected=False), BoundWords
    )
    assert rflags.values["flags"] == [True, False]
    assert isinstance(bind_words(table, ["--flags", "maybe"], stdin_connected=False), BindRefusal)

    # Array of models: each repeat is one JSON object.
    assert isinstance(
        rtgs := bind_words(
            table, ["--targets", '{"name":"a"}', "--targets", '{"name":"b","port":443}'], stdin_connected=False
        ),
        BoundWords,
    )
    assert rtgs.values["targets"] == [{"name": "a"}, {"name": "b", "port": 443}]
    assert isinstance(bind_words(table, ["--targets", "not-json"], stdin_connected=False), BindRefusal)

    # Object / optional model / untyped JSON rows.
    assert isinstance(rtg := bind_words(table, ["--target", '{"name":"prod"}'], stdin_connected=False), BoundWords)
    assert rtg.values["target"] == {"name": "prod"}
    assert isinstance(rtg_null := bind_words(table, ["--target", "null"], stdin_connected=False), BoundWords)
    assert rtg_null.values["target"] is None
    assert isinstance(bind_words(table, ["--target", "123"], stdin_connected=False), BindRefusal)

    assert isinstance(rlab := bind_words(table, ["--labels", '{"env":"prod"}'], stdin_connected=False), BoundWords)
    assert rlab.values["labels"] == {"env": "prod"}
    assert isinstance(bind_words(table, ["--labels", "env=prod"], stdin_connected=False), BindRefusal)
    assert isinstance(bind_words(table, ["--labels", '{"x": NaN}'], stdin_connected=False), BindRefusal)

    assert isinstance(rany := bind_words(table, ["--any-val", "[1,2]"], stdin_connected=False), BoundWords)
    assert rany.values["any_val"] == [1, 2]
    assert isinstance(bind_words(table, ["--any-val", "NaN"], stdin_connected=False), BindRefusal)

    # Union with string arm (int | str): matching JSON type uses JSON, non-matching JSON falls back to raw word.
    assert isinstance(re1 := bind_words(table, ["--either", "7"], stdin_connected=False), BoundWords)
    assert re1.values["either"] == 7 and type(re1.values["either"]) is int
    for raw_word in ("seven", "true", "null", "1.5", "[1]", "@draft.md"):
        re_str = bind_words(table, ["--either", raw_word], stdin_connected=False)
        assert isinstance(re_str, BoundWords)
        assert re_str.values["either"] == raw_word and type(re_str.values["either"]) is str
        assert re_str.file_reads == ()

    # Union without string arm (int | bool): accepts int and bool JSON, refuses float/string/null.
    assert isinstance(rib1 := bind_words(table, ["--int-or-bool", "7"], stdin_connected=False), BoundWords)
    assert rib1.values["int_or_bool"] == 7 and type(rib1.values["int_or_bool"]) is int
    assert isinstance(rib2 := bind_words(table, ["--int-or-bool", "true"], stdin_connected=False), BoundWords)
    assert rib2.values["int_or_bool"] is True
    for bad_ib in ("1.5", "hello", "null", "[1]"):
        assert isinstance(bind_words(table, ["--int-or-bool", bad_ib], stdin_connected=False), BindRefusal)


def test_a_property_answers_to_its_name_and_one_alias() -> None:
    """Mutant: diverge from alias boundary regexes, allow reserved aliases, or mis-resolve spelling collisions."""
    expected_aliases = {
        "text": "text",
        "max_count": "max-count",
        "maxCount": "max-count",
        "HTTPStatus": "http-status",
        "dryRun": "dry-run",
        "a1B2": "a1-b2",
        "x_y_z": "x-y-z",
        "URL": "url",
        "getURLFor": "get-url-for",
    }
    for name, expected in expected_aliases.items():
        assert alias_of(name) == expected

    # JSON and Help drop reserved aliases ("json" / "help") and keep exact names alone.
    t_res = BindingTable.from_schema(
        "t",
        {
            "type": "object",
            "properties": {
                "JSON": {"type": "string"},
                "Help": {"type": "string"},
                "help": {"type": "boolean"},
                "json": {"type": "string"},
                "naïve": {"type": "string"},
            },
        },
    )
    assert t_res.properties["JSON"].exact_option == "--JSON" and t_res.properties["JSON"].alias_option is None
    assert t_res.properties["Help"].exact_option == "--Help" and t_res.properties["Help"].alias_option is None
    assert t_res.properties["help"].exact_option is None and t_res.properties["help"].negations == ()
    assert t_res.properties["json"].exact_option is None
    assert t_res.properties["naïve"].exact_option is None
    assert "--json" not in t_res.option_map and "--help" not in t_res.option_map

    # no_json keeps --no-json where no boolean json claims it (and gets both negations).
    t_nojson = BindingTable.from_schema("t", {"type": "object", "properties": {"no_json": {"type": "boolean"}}})
    p_nj = t_nojson.properties["no_json"]
    assert p_nj.exact_option == "--no_json" and p_nj.alias_option == "--no-json"
    assert p_nj.negations == ("--no-no_json", "--no-no-json")

    # A boolean gets --no- before each of its spellings.
    t_bool = BindingTable.from_schema("t", {"type": "object", "properties": {"dryRun": {"type": "boolean"}}})
    p_dr = t_bool.properties["dryRun"]
    assert p_dr.exact_option == "--dryRun" and p_dr.alias_option == "--dry-run"
    assert p_dr.negations == ("--no-dryRun", "--no-dry-run")

    # Two names sharing an alias keep their exact names alone.
    t_share = BindingTable.from_schema(
        "t",
        {"type": "object", "properties": {"max_count": {"type": "integer"}, "maxCount": {"type": "integer"}}},
    )
    assert t_share.properties["max_count"].exact_option == "--max_count"
    assert t_share.properties["max_count"].alias_option is None
    assert t_share.properties["maxCount"].exact_option == "--maxCount"
    assert t_share.properties["maxCount"].alias_option is None
    assert "--max-count" not in t_share.option_map

    # Exact name wins over another property's alias.
    t_exact = BindingTable.from_schema(
        "t",
        {"type": "object", "properties": {"max-count": {"type": "integer"}, "maxCount": {"type": "integer"}}},
    )
    assert t_exact.properties["max-count"].exact_option == "--max-count"
    assert t_exact.properties["maxCount"].exact_option == "--maxCount"
    assert t_exact.properties["maxCount"].alias_option is None
    assert t_exact.option_map["--max-count"] == ("max-count", False)

    # Boolean cache + property no_cache: shared --no-cache belongs to neither (no exact owner).
    t_neg = BindingTable.from_schema(
        "t",
        {"type": "object", "properties": {"cache": {"type": "boolean"}, "no_cache": {"type": "boolean"}}},
    )
    assert t_neg.properties["cache"].negations == ()
    assert t_neg.properties["no_cache"].exact_option == "--no_cache"
    assert t_neg.properties["no_cache"].alias_option is None
    assert "--no-cache" not in t_neg.option_map

    # Boolean cache + exact property no-cache: exact name wins --no-cache.
    t_neg_exact = BindingTable.from_schema(
        "t",
        {"type": "object", "properties": {"cache": {"type": "boolean"}, "no-cache": {"type": "string"}}},
    )
    assert t_neg_exact.properties["cache"].negations == ()
    assert t_neg_exact.option_map["--no-cache"] == ("no-cache", False)


def test_operands_fill_required_in_order() -> None:
    """Mutant: bind operands to booleans/objects/non-last arrays, drop trailing array, or mishandle -- / -."""
    # Required: target (str), force (bool - skipped), meta (object - skipped), count (int), files (last array).
    schema = {
        "type": "object",
        "properties": {
            "target": {"type": "string"},
            "force": {"type": "boolean"},
            "meta": {"type": "object"},
            "count": {"type": "integer"},
            "files": {"type": "array", "items": {"type": "string"}},
            "note": {"type": "string"},
        },
        "required": ["target", "force", "meta", "count", "files"],
    }
    table = BindingTable.from_schema("deploy", schema)
    assert table.usage_line == "Usage: deploy <target> <count> <files>... [options]"

    # Operands skip required bool and object, fill target and count, and trailing array takes the rest.
    r = bind_words(table, ["staging", "3", "a.md", "b.md"], stdin_connected=False)
    assert isinstance(r, BoundWords)
    assert r.values == {"target": "staging", "count": 3, "files": ["a.md", "b.md"]}

    # No operand left for trailing array leaves it unset (omitted).
    r_none = bind_words(table, ["staging", "3"], stdin_connected=False)
    assert isinstance(r_none, BoundWords)
    assert r_none.values == {"target": "staging", "count": 3}
    assert "files" not in r_none.values

    # An operand is never read as @path.
    r_at_op = bind_words(table, ["@literal.md", "1", "@also.md"], stdin_connected=False)
    assert isinstance(r_at_op, BoundWords)
    assert r_at_op.values == {"target": "@literal.md", "count": 1, "files": ["@also.md"]}
    assert r_at_op.file_reads == ()

    # Hyphen-first operand refused without --, accepted after --; lone - accepted without --.
    assert isinstance(bind_words(table, ["-dash", "1"], stdin_connected=False), BindRefusal)
    r_dash_after = bind_words(table, ["--", "-dash", "1", "--weird"], stdin_connected=False)
    assert isinstance(r_dash_after, BoundWords)
    assert r_dash_after.values == {"target": "-dash", "count": 1, "files": ["--weird"]}

    r_lone_dash = bind_words(table, ["-", "2"], stdin_connected=False)
    assert isinstance(r_lone_dash, BoundWords)
    assert r_lone_dash.values == {"target": "-", "count": 2}

    # An array that is NOT the last name of required takes NO operands; surplus operand is refused.
    schema_mid_arr = {
        "type": "object",
        "properties": {
            "files": {"type": "array", "items": {"type": "string"}},
            "target": {"type": "string"},
        },
        "required": ["files", "target"],
    }
    t_mid = BindingTable.from_schema("copy_to", schema_mid_arr)
    assert t_mid.usage_line == "Usage: copy_to <target> [options]"
    r_mid = bind_words(t_mid, ["dest"], stdin_connected=False)
    assert isinstance(r_mid, BoundWords) and r_mid.values == {"target": "dest"}
    assert isinstance(bind_words(t_mid, ["dest", "extra"], stdin_connected=False), BindRefusal)


def test_each_refusal_names_the_option_and_never_the_value() -> None:
    """Mutant: leak a refused secret value in stderr, omit Usage/--help, or allow --force false."""
    secret = "HUNTER2_SECRET_999"
    schema = {
        "type": "object",
        "properties": {
            "target": {"type": "string"},
            "count": {"type": "integer"},
            "force": {"type": "boolean"},
            "files": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["target", "files"],
    }
    table = BindingTable.from_schema("publish", schema)

    cases: list[tuple[list[str], str]] = [
        # Unknown option with =value: names --pasword, hides secret after =.
        ([f"--pasword={secret}"], "--pasword"),
        # Hyphen-first word outside grammar: named by its place, hides secret.
        ([f"--bad!{secret}"], "argument 1"),
        ([f"-!{secret}"], "argument 1"),
        # Option with no value.
        (["--target"], "--target"),
        # Non-array option given twice.
        (["--target", secret, "--target", secret], "--target"),
        # --x with --no-x.
        (["--force", "--no-force"], "--no-force"),
        # true / false directly after boolean option without =.
        (["--force", "false"], "--force=false"),
        (["--force", "true"], "--no-force"),
        (["--no-force", "false"], "--force=false"),
        # Surplus operand (when no trailing array — tested below too).
        # Wrong type for option (never prints secret).
        (["--count", secret], "--count"),
        # Option and operands mixed for the last required array.
        (["--files", "a.md", "staging", secret], "--files"),
        # --json combined with other words.
        (["--json", "{}", "--target", secret], "--json"),
        (["--target", secret, "--json", "{}"], "--json"),
    ]
    for words, expected_fragment in cases:
        ref = bind_words(table, words, stdin_connected=False)
        assert isinstance(ref, BindRefusal), words
        assert expected_fragment in ref.stderr, (words, ref.stderr)
        assert table.usage_line in ref.stderr, (words, ref.stderr)
        assert "publish --help" in ref.stderr, (words, ref.stderr)
        assert secret not in ref.stderr, (words, ref.stderr)

    # Surplus operand refusal on a tool without a trailing array.
    t_no_arr = BindingTable.from_schema(
        "one", {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}
    )
    ref_surplus = bind_words(t_no_arr, ["ok", secret], stdin_connected=False)
    assert isinstance(ref_surplus, BindRefusal)
    assert "position 2" in ref_surplus.stderr
    assert t_no_arr.usage_line in ref_surplus.stderr
    assert secret not in ref_surplus.stderr

    # An unknown option is echoed up to a length, and named by its place past it, so no word is echoed whole.
    longest = "x" * 200
    ref_named = bind_words(table, ["ok", f"--{longest}"], stdin_connected=False)
    assert isinstance(ref_named, BindRefusal) and ref_named.reason == f"unknown option --{longest}"
    ref_long = bind_words(table, ["ok", f"--{longest}x"], stdin_connected=False)
    assert isinstance(ref_long, BindRefusal) and ref_long.reason == "unknown option at argument 2"

    # --force -- false binds false as an operand (after --).
    r_after = bind_words(table, ["--force", "--", "false", "a.md"], stdin_connected=False)
    assert isinstance(r_after, BoundWords)
    assert r_after.values == {"force": True, "target": "false", "files": ["a.md"]}


def test_the_forms_of_an_option() -> None:
    """Mutant: mishandle = splitting, hyphen values, option order, or --json=/--no-x=/--help=."""
    schema = {
        "type": "object",
        "properties": {
            "target": {"type": "string"},
            "file": {"type": "string"},
            "dry_run": {"type": "boolean"},
        },
        "required": ["target", "file"],
    }
    table = BindingTable.from_schema("publish", schema)

    # --name=value and value containing '=' (split at first '=').
    r_eq = bind_words(table, ["--target=a=b=c", "report.md"], stdin_connected=False)
    assert isinstance(r_eq, BoundWords)
    assert r_eq.values == {"target": "a=b=c", "file": "report.md"}

    # Hyphen-first value after a value-taking option.
    r_hyp = bind_words(table, ["--target", "-staging", "--file", "--json"], stdin_connected=False)
    assert isinstance(r_hyp, BoundWords)
    assert r_hyp.values == {"target": "-staging", "file": "--json"}

    # Option after an operand fills options first, then operands fill remaining required slots.
    r_order = bind_words(table, ["report.md", "--target", "staging", "--dry-run"], stdin_connected=False)
    assert isinstance(r_order, BoundWords)
    assert r_order.values == {"target": "staging", "file": "report.md", "dry_run": True}

    # --json=<object>, --no-x=<value>, and --help=<value> are unknown options (never printing value).
    for bad in ('--json={"a":1}', "--no-dry-run=true", "--help=SECRET"):
        ref = bind_words(table, [bad], stdin_connected=False)
        assert isinstance(ref, BindRefusal), bad
        assert "unknown option" in ref.stderr
        assert "SECRET" not in ref.stderr

    # --json - and words_take_stdin.
    assert isinstance(rj := bind_words(table, ["--json", "-"], stdin_connected=True), BindJson)
    assert rj.from_stdin is True
    assert isinstance(bind_words(table, ["--json", "-"], stdin_connected=False), BindRefusal)
    assert words_take_stdin(table, ["--json", "-"]) is True
    assert words_take_stdin(table, ["--json", "{}"]) is False
    assert words_take_stdin(table, ["--target", "staging"]) is True
    assert words_take_stdin(table, ["--target", "staging", "report.md"]) is False
    assert words_take_stdin(table, ["--help"]) is False


def test_a_schema_with_no_properties_takes_no_word() -> None:
    """Mutant: crash or accept options/operands on a schema without top-level properties."""
    table = BindingTable.from_schema("raw", {"type": "object"})
    assert table.properties == {}
    assert table.usage_line == "Usage: raw [options]"

    r_empty = bind_words(table, (), stdin_connected=False)
    assert isinstance(r_empty, BoundWords) and r_empty.values == {}

    r_json = bind_words(table, ["--json", '{"k":1}'], stdin_connected=False)
    assert isinstance(r_json, BindJson) and not r_json.from_stdin and r_json.text == '{"k":1}'

    r_json_in = bind_words(table, ["--json", "-"], stdin_connected=True)
    assert isinstance(r_json_in, BindJson) and r_json_in.from_stdin

    assert isinstance(bind_words(table, ["--x", "1"], stdin_connected=False), BindRefusal)
    assert isinstance(bind_words(table, ["arg"], stdin_connected=False), BindRefusal)
    assert isinstance(bind_words(table, (), stdin_connected=True), BindRefusal)


def test_an_unset_property_is_left_out() -> None:
    """Mutant: inject default values into the bound object or omit an explicit --x=false."""
    schema = {
        "type": "object",
        "properties": {
            "x": {"type": "boolean", "default": True},
            "count": {"type": "integer", "default": 5},
            "tags": {"type": "array", "items": {"type": "string"}, "default": ["a"]},
        },
    }
    table = BindingTable.from_schema("opts", schema)

    r_empty = bind_words(table, (), stdin_connected=False)
    assert isinstance(r_empty, BoundWords) and r_empty.values == {}

    r_false = bind_words(table, ["--x=false"], stdin_connected=False)
    assert isinstance(r_false, BoundWords) and r_false.values == {"x": False}
    assert "count" not in r_false.values and "tags" not in r_false.values


def test_schema_variants_overflows_enums_and_operand_errors() -> None:
    """Mutant: break Draft-7 type lists, nested arrays, non-scalar enums, union arm types, or >4300-digit ints."""
    schema: dict[str, Any] = {
        "type": "object",
        "definitions": {"Named": {"type": "string"}},
        "properties": {
            "d7_opt": {"type": ["string", "null"]},
            "d7_union": {"type": ["integer", "string"]},
            "only_null": {"type": "null"},
            "dangling_ref": {"$ref": "#/$defs/Missing"},
            "def_ref": {"$ref": "#/definitions/Named"},
            "nested_arr": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}},
            "mixed_enum": {"enum": [1.5, None, [1, True], {"k": [False, 2]}]},
            "union_arms": {
                "anyOf": [
                    {"enum": ["alpha", 2]},
                    {"const": True},
                    {"type": ["number", "null"]},
                    {"properties": {"a": {"type": "integer"}}},
                    {"items": {"type": "integer"}},
                ]
            },
            "wild_union": {"oneOf": [{}, {"type": "integer"}]},
            "num": {"type": "number"},
            "cnt": {"type": "integer"},
            "arr_ints": {"type": "array", "items": {"type": "integer"}},
        },
        "required": ["cnt", "arr_ints"],
    }
    table = BindingTable.from_schema("edge", schema)

    # Draft-7 nullable type list, definitions ref, and multi-type list.
    assert isinstance(r := bind_words(table, ["--d7-opt", "hi", "--def-ref", "ok"], stdin_connected=False), BoundWords)
    assert r.values == {"d7_opt": "hi", "def_ref": "ok"}
    assert isinstance(ru := bind_words(table, ["--d7-union", "5"], stdin_connected=False), BoundWords)
    assert ru.values == {"d7_union": 5}
    assert isinstance(rus := bind_words(table, ["--d7-union", "true"], stdin_connected=False), BoundWords)
    assert rus.values == {"d7_union": "true"}

    # type: null and dangling $ref (falls through to JSON row).
    assert isinstance(rn := bind_words(table, ["--only-null", "null"], stdin_connected=False), BoundWords)
    assert rn.values == {"only_null": None}
    assert isinstance(bind_words(table, ["--only-null", "1"], stdin_connected=False), BindRefusal)
    assert isinstance(rd := bind_words(table, ["--dangling-ref", '{"a":1}'], stdin_connected=False), BoundWords)
    assert rd.values == {"dangling_ref": {"a": 1}}

    # Nested array items (array of arrays) take JSON arrays.
    assert isinstance(rna := bind_words(table, ["--nested-arr", "[1,2]"], stdin_connected=False), BoundWords)
    assert rna.values == {"nested_arr": [[1, 2]]}
    assert isinstance(bind_words(table, ["--nested-arr", '{"not":"arr"}'], stdin_connected=False), BindRefusal)

    # Non-scalar enum members (float, null, list, dict) with strict bool-vs-int equality.
    assert isinstance(re_f := bind_words(table, ["--mixed-enum", "1.5"], stdin_connected=False), BoundWords)
    assert re_f.values == {"mixed_enum": 1.5}
    assert isinstance(re_n := bind_words(table, ["--mixed-enum", "null"], stdin_connected=False), BoundWords)
    assert re_n.values == {"mixed_enum": None}
    assert isinstance(re_l := bind_words(table, ["--mixed-enum", "[1,true]"], stdin_connected=False), BoundWords)
    assert re_l.values == {"mixed_enum": [1, True]}
    assert isinstance(bind_words(table, ["--mixed-enum", "[1,1]"], stdin_connected=False), BindRefusal)
    assert isinstance(re_d := bind_words(table, ["--mixed-enum", '{"k":[false,2]}'], stdin_connected=False), BoundWords)
    assert re_d.values == {"mixed_enum": {"k": [False, 2]}}
    assert isinstance(bind_words(table, ["--mixed-enum", '{"k":[0,2]}'], stdin_connected=False), BindRefusal)
    assert isinstance(bind_words(table, ["--mixed-enum", "9" * 5000], stdin_connected=False), BindRefusal)

    # Union arm collectors (enum, const, type list, properties, items, wildcard) + JSON float overflow.
    assert isinstance(rua := bind_words(table, ["--union-arms", '{"a":1}'], stdin_connected=False), BoundWords)
    assert rua.values == {"union_arms": {"a": 1}}
    assert isinstance(ruw := bind_words(table, ["--wild-union", "1.25"], stdin_connected=False), BoundWords)
    assert ruw.values == {"wild_union": 1.25}
    assert isinstance(bind_words(table, ["--wild-union", "1e309"], stdin_connected=False), BindRefusal)

    # >4300-digit integer words in integer, number, and int enum rows refused cleanly (no uncaught ValueError).
    huge_digits = "9" * 5000
    assert isinstance(bind_words(table, ["--cnt", huge_digits], stdin_connected=False), BindRefusal)
    assert isinstance(bind_words(table, ["--num", huge_digits], stdin_connected=False), BindRefusal)
    t_int_enum = BindingTable.from_schema("ie", {"type": "object", "properties": {"e": {"enum": [1]}}})
    assert isinstance(bind_words(t_int_enum, ["--e", huge_digits], stdin_connected=False), BindRefusal)

    # --json with no following value; scalar operand type error; trailing-array operand type error.
    assert isinstance(rj_miss := bind_words(table, ["--json"], stdin_connected=False), BindRefusal)
    assert "--json" in rj_miss.stderr
    assert isinstance(rop_bad := bind_words(table, ["not-an-int"], stdin_connected=False), BindRefusal)
    assert "argument 1 (--cnt)" in rop_bad.stderr
    assert isinstance(rarr_bad := bind_words(table, ["1", "bad-item"], stdin_connected=False), BindRefusal)
    assert "argument 2 (--arr-ints)" in rarr_bad.stderr


def test_a_refusal_of_connected_input_names_the_word_that_took_its_place() -> None:
    """Mutant: say only that the input was not read, or name an argument the input was not meant for."""
    schema = _schema_from_fields(text=(str, ...), pattern=(str, ...), limit=(int, 0))
    pinned = BindingTable.from_schema("find", schema, stdin_property="text")

    def reason(table: BindingTable, *words: str) -> str:
        refused = bind_words(table, words, stdin_connected=True)
        assert isinstance(refused, BindRefusal), words
        assert refused.stderr.startswith(f"find: {refused.reason}\n"), words
        return refused.reason

    unread = "standard input was not read"
    assert reason(pinned, "foo") == f"{unread}: argument 1 was bound to --text, which takes it"
    assert reason(pinned, "--limit", "3", "foo", "bar") == f"{unread}: argument 3 was bound to --text, which takes it"
    # An option that names the argument is the caller's own choice, and says nothing the caller did not write.
    assert reason(pinned, "--text", "foo", "--pattern", "bar") == unread
    # Where the host named no parameter for the input, no one argument was meant for it.
    assert reason(BindingTable.from_schema("find", schema), "foo", "bar") == unread
    # An array takes every operand that is left, and the first of them is named.
    many = BindingTable.from_schema("find", _schema_from_fields(files=(list[str], ...)), stdin_property="files")
    assert reason(many, "a", "b") == f"{unread}: argument 1 was bound to --files, which takes it"
    # With the pinned argument left alone the input is bound, by the same rule as before.
    bound = bind_words(pinned, ["--pattern", "foo"], stdin_connected=True)
    assert isinstance(bound, BoundWords) and bound.stdin_target is pinned.properties["text"]


def test_a_pinned_input_with_no_option_is_named_by_its_parameter() -> None:
    """Mutant: print ``None`` where the parameter has no option spelling."""
    schema = {"type": "object", "properties": {"größe": {"type": "string"}}, "required": ["größe"]}
    refused = bind_words(BindingTable.from_schema("t", schema, stdin_property="größe"), ["x"], stdin_connected=True)
    assert isinstance(refused, BindRefusal)
    assert refused.reason == "standard input was not read: argument 1 was bound to größe, which takes it"


def test_a_number_a_float_cannot_hold_stays_a_word_where_a_string_is_taken() -> None:
    """Mutant: round a Decimal's digits through a float, or hand every number of a union over as text."""
    schema = _schema_from_fields(
        price=(Decimal, Decimal(0)), prices=(list[Decimal], []), loose=(float | str, 0.0), wild=(Any, None)
    )
    table = BindingTable.from_schema("pay", schema)

    def value(*words: str) -> Any:
        bound = bind_words(table, words, stdin_connected=False)
        assert isinstance(bound, BoundWords), words
        [only] = bound.values.values()
        return only

    # A digit a float would lose, a magnitude it would flush to zero, and an exponent past Decimal's own limits.
    for word in ("100000000000000000.01", "0.1234567890123456789012", "-1e-400", f"1e-{10**19}"):
        assert value("--price", word) == word and value("--loose", word) == word
        assert value("--prices", word) == [word]
    # A number a float holds is a number still, and a whole one is exact at any size.
    for word, number in (("19.90", 19.9), ("1e5", 100_000.0), ("-0.0", -0.0), ("0.1", 0.1)):
        for option in ("--price", "--loose"):
            got = value(option, word)
            assert type(got) is float and got == number, (option, word)
    assert value("--price", "9" * 40) == 10**40 - 1
    # With no type named there is no string to fall back on, so the JSON value is taken.
    assert value("--wild", "0.1234567890123456789012") == 0.12345678901234568


def test_part6_review_regressions() -> None:
    """Mutant: skip stdin_property checks, fabricate dropped --no-x, drop nullable $ref unions, or poison aliases."""
    # S-M3: BindingTable.from_schema rejects missing or non-stdinable stdin_property with TypeError.
    with pytest.raises(TypeError, match="missing"):
        BindingTable.from_schema(
            "t", {"type": "object", "properties": {"a": {"type": "string"}}}, stdin_property="missing"
        )
    with pytest.raises(TypeError, match="count"):
        BindingTable.from_schema(
            "t", {"type": "object", "properties": {"count": {"type": "integer"}}}, stdin_property="count"
        )

    # S-M4/C-M1: boolean value refusal never suggests a dropped/colliding --no-<x> flag.
    for colliding_schema in (
        {"type": "object", "properties": {"cache": {"type": "boolean"}, "no_cache": {"type": "boolean"}}},
        {"type": "object", "properties": {"cache": {"type": "boolean"}, "no-cache": {"type": "string"}}},
    ):
        t_col = BindingTable.from_schema("col", colliding_schema)
        assert t_col.properties["cache"].display_negation is None
        ref = bind_words(t_col, ["--cache", "false"], stdin_connected=False)
        assert isinstance(ref, BindRefusal)
        assert "--cache=false" in ref.stderr
        assert "--no-cache" not in ref.stderr

    # C-L1: 3-way {cache, no_cache, no_no_cache} preserves --no-no-cache alias on no_no_cache.
    t_three = BindingTable.from_schema(
        "three",
        {
            "type": "object",
            "properties": {
                "cache": {"type": "boolean"},
                "no_cache": {"type": "boolean"},
                "no_no_cache": {"type": "boolean"},
            },
        },
    )
    assert t_three.properties["cache"].display_negation is None
    assert t_three.properties["no_cache"].display_option == "--no_cache"
    assert t_three.properties["no_cache"].display_negation == "--no-no_cache"
    assert t_three.properties["no_no_cache"].display_option == "--no-no-cache"
    assert t_three.properties["no_no_cache"].display_negation == "--no-no-no-cache"
    r_three = bind_words(t_three, ["--no-no-cache"], stdin_connected=False)
    assert isinstance(r_three, BoundWords) and r_three.values == {"no_no_cache": True}

    # Alias negation vs another property's alias: --no-dry-run is dropped from both dry_run and no_dry_run.
    t_alias_neg = BindingTable.from_schema(
        "aneg",
        {"type": "object", "properties": {"dry_run": {"type": "boolean"}, "no_dry_run": {"type": "boolean"}}},
    )
    assert t_alias_neg.properties["dry_run"].display_option == "--dry-run"
    assert t_alias_neg.properties["dry_run"].display_negation == "--no-dry_run"
    assert t_alias_neg.properties["no_dry_run"].display_option == "--no_dry_run"
    assert isinstance(bind_words(t_alias_neg, ["--no-dry-run"], stdin_connected=False), BindRefusal)

    # C-M2: nullable $ref to a union accepts null -> None (and non-null arms still bind).
    t_null_ref = BindingTable.from_schema(
        "nref",
        {
            "$defs": {
                "IntOrBool": {"anyOf": [{"type": "integer"}, {"type": "boolean"}]},
                "IntOrStr": {"anyOf": [{"type": "integer"}, {"type": "string"}]},
            },
            "type": "object",
            "properties": {
                "ib": {"anyOf": [{"$ref": "#/$defs/IntOrBool"}, {"type": "null"}]},
                "is_": {"anyOf": [{"$ref": "#/$defs/IntOrStr"}, {"type": "null"}]},
            },
        },
    )
    r_nr = bind_words(t_null_ref, ["--ib", "null", "--is-", "null"], stdin_connected=False)
    assert isinstance(r_nr, BoundWords) and r_nr.values == {"ib": None, "is_": None}
    r_nr2 = bind_words(t_null_ref, ["--ib", "true", "--is-", "plain"], stdin_connected=False)
    assert isinstance(r_nr2, BoundWords) and r_nr2.values == {"ib": True, "is_": "plain"}

    # C-L2: 1-element Draft-7 type lists normalize cleanly.
    t_one = BindingTable.from_schema(
        "one",
        {
            "type": "object",
            "properties": {
                "s": {"type": ["string"]},
                "n": {"type": ["null"]},
            },
        },
    )
    assert t_one.properties["s"].spec.kind == "string"
    assert t_one.properties["n"].spec.null_only is True
    r_one = bind_words(t_one, ["--s", "hello", "--n", "null"], stdin_connected=False)
    assert isinstance(r_one, BoundWords) and r_one.values == {"s": "hello", "n": None}

    # Base64 edge cases: empty, URL-safe, unpadded/padded canonical, bad pad, mixed, non-zero tail, non-ASCII.
    t_b64 = BindingTable.from_schema(
        "b64",
        {"type": "object", "properties": {"d": {"type": "string", "contentEncoding": "base64"}}},
    )
    for good in ("", "aGk=", "aGk", "YWJj", "a-b_", "a+b/", "YQ==", "YQ"):
        ok = bind_words(t_b64, ["--d", good], stdin_connected=False)
        assert isinstance(ok, BoundWords) and ok.values == {"d": good}, good
    for bad in ("=", "====", "a", "aGk==", "aGl=", "aGl", "a-b+", "aGk\n", "aGké", "ab=c"):
        ref_b = bind_words(t_b64, ["--d", bad], stdin_connected=False)
        assert isinstance(ref_b, BindRefusal), bad


def test_each_word_that_opens_an_object_or_an_array_is_handed_over_once_before_it_is_parsed() -> None:
    """Mutant: hand over a scalar, a text or a word no type admits, or one word once for each member of an enum."""
    schema = {
        "properties": {
            "text": {"type": "string"},
            "whole": {"type": "object"},
            "scalar": {"type": ["string", "integer"]},
            "either": {"type": ["string", "array"]},
            "pick": {"enum": ["[]", {"a": 1}, {"a": 2}, [3]]},
            "rows": {"type": "array", "items": {"type": "array"}},
        },
    }
    table = BindingTable.from_schema("t", schema)
    seen: list[str] = []
    words = ["--text=[1]", '--whole= {"k":1}', "--scalar=[2]", "--either=[5]", "--pick=[3]", "--rows=[4]", "--rows=[]"]
    bound = bind_words(table, words, stdin_connected=False, before_parse=seen.append)
    assert isinstance(bound, BoundWords)
    assert bound.values == {
        "text": "[1]",
        "whole": {"k": 1},
        "scalar": "[2]",
        "either": [5],
        "pick": [3],
        "rows": [[4], []],
    }
    assert seen == [' {"k":1}', "[5]", "[3]", "[4]", "[]"]

    seen.clear()
    for word in ("7", "null", "not json"):
        bind_words(table, ["--whole", word], stdin_connected=False, before_parse=seen.append)
    assert isinstance(bind_words(table, ["--pick", "[]"], stdin_connected=False, before_parse=seen.append), BoundWords)
    assert seen == []
