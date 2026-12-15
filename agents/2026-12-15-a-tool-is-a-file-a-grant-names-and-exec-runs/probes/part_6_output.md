# The option a property gets and what a word becomes: the output

Run on 2026-12-15 at `58e448ad`, whose `src/` and `crates/` are those of `dev` at `c279eb26`, on Python 3.13 with Pydantic 2.14.0, by [the probe](part_6_the_option_a_property_gets_and_what_a_word_becomes.py). The first three sections are the output of a prototype of two rules and of Pydantic, and the last is `dev`.

## The option spelling of a property's name

- `text`: `--text`, usable as an option: True
- `max_count`: `--max-count`, usable as an option: True
- `maxCount`: `--max-count`, usable as an option: True
- `HTTPStatus`: `--http-status`, usable as an option: True
- `dryRun`: `--dry-run`, usable as an option: True
- `a1B2`: `--a1-b2`, usable as an option: True
- `x_y_z`: `--x-y-z`, usable as an option: True
- `URL`: `--url`, usable as an option: True
- `getURLFor`: `--get-url-for`, usable as an option: True
- `naïve`: `--naïve`, usable as an option: False

## Which options each property answers to, where two names would share one

- {'max_count': 'integer', 'text': 'string'}: {'max_count': ['--max_count', '--max-count'], 'text': ['--text']}
- {'max_count': 'integer', 'maxCount': 'integer'}: {'max_count': ['--max_count'], 'maxCount': ['--maxCount']}
- {'max-count': 'integer', 'maxCount': 'integer'}: {'max-count': ['--max-count'], 'maxCount': ['--maxCount']}
- {'cache': 'boolean', 'no_cache': 'boolean'}: {'cache': ['--cache'], 'no_cache': ['--no_cache']}
- {'dryRun': 'boolean', 'help': 'boolean', 'json': 'string'}: {'dryRun': ['--dryRun', '--dry-run'], 'help': [], 'json': []}

## What one word becomes

- `7`: as an integer 7; as a number 7
- `-7`: as an integer -7; as a number -7
- `9007199254740993`: as an integer 9007199254740993; as a number 9007199254740993
- `007`: as an integer refused; as a number refused
- `+7`: as an integer refused; as a number refused
- `7.0`: as an integer refused; as a number 7.0
- `1e2`: as an integer refused; as a number 100.0
- `0.5`: as an integer refused; as a number 0.5
- `-0`: as an integer 0; as a number 0
- `NaN`: as an integer refused; as a number refused
- `Infinity`: as an integer refused; as a number refused
- `1e309`: as an integer refused; as a number refused: not finite
- `.5`: as an integer refused; as a number refused
- `5.`: as an integer refused; as a number refused
- `0x10`: as an integer refused; as a number refused
- ``: as an integer refused; as a number refused

## The schema Pydantic gives each shape the binding table names

- `text`: {"type": "string"}
- `blob`: {"contentEncoding": "base64", "format": "binary", "type": "string"}
- `count`: {"type": "integer"}
- `ratio`: {"type": "number"}
- `dry_run`: {"type": "boolean"}
- `mode`: {"enum": ["fast", "slow"], "type": "string"}
- `level`: {"enum": [1, 2], "type": "integer"}
- `tags`: {"items": {"type": "string"}, "type": "array"}
- `targets`: {"items": {"$ref": "#/$defs/Target"}, "type": "array"}
- `target`: {"anyOf": [{"$ref": "#/$defs/Target"}, {"type": "null"}]}
- `either`: {"anyOf": [{"type": "integer"}, {"type": "string"}]}
- `labels`: {"additionalProperties": {"type": "string"}, "type": "object"}
- `$defs` holds: ['Target']
- `required`: ['text', 'blob']

## What a command inside a loop that reads standard input is handed on `dev`

- `printf 'a\nb\n' | while read f; do echo got $f; done`: exit_code=0, stdout='got a\ngot b\n'
- `printf 'a\nb\nc\n' | while read f; do echo got $f; cat; done`: exit_code=0, stdout='got a\nb\nc\n'
- `printf 'a\nb\n' | { read f; echo first $f; cat; }`: exit_code=0, stdout='first a\nb\n'

