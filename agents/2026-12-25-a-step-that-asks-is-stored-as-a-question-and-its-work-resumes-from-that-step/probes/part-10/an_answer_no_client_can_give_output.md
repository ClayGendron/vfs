# An answer no client can give: output

Run on 2026-12-25 at `0b0dbfda`, MCP SDK 2.3.0.

```text
strict types, by the value a client sends
   a strict date: {'format': 'date', 'type': 'string'}; does not fit, Input should be a valid date
   a strict model with an Enum: {'$defs': {'Tone': {'enum': ['warm'], 'title': 'Tone', 'type': 'string'}}, 'properties': {'tone': {'$ref': '#/$defs/Tone'}}, 'required': ['tone'], 'title': 'StrictModel', 'type': 'object'}; does not fit, Input should be an instance of Tone
   a date: {'format': 'date', 'type': 'string'}; fits, datetime.date(2027, 1, 31)
None as an answer: bool does not fit, Input should be a valid boolean | text with a validator first fits, ''
choice lists as a connected server writes them
   string with oneOf: accepted, sent whole: True
   array with anyOf: accepted, sent whole: True
the verb an early refusal names
   a bare outcome: run_of gives (); refused('cli') gives ('cli',) status 0; run_of(refused('cli')) status 126 | is of the type: False
   a write's refusal: run_of gives ('write',); refused('cli') gives ('cli',) status 0; run_of(refused('cli')) status 126 | is of the type: False
the SDK's client and a question no answer fits
   cap None: 10 questions shown; the agent gets InputRequiredRoundsExceededError
   cap 3: 3 questions shown; the agent gets is_error=True, 'Not approved'
```
