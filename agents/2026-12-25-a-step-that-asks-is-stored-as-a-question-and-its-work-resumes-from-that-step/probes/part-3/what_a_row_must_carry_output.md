authorities that come back equal from their JSON: 4 of 4
characters of 64 subjects at the longest name: 18844
a write of a lone surrogate is taken: False
and read back as: 'ERROR /a.txt: Not found \u2014 Check the path with ls or glob, or create the entry first. (retry: never)'
pydantic writes that text as JSON: PydanticSerializationError
pydantic checks a value that holds it: Line(text='x\ud800\x00y')
canonical JSON and back is equal: True
a year past the calendar: OverflowError
the latest time a row may lapse:
  sqlite: 9999-01-01T00:00:00+00:00 comes back equal: True
  sqlite: 9999-12-31T23:59:59.999999+00:00 comes back equal: True
  postgres: 9999-01-01T00:00:00+00:00 comes back equal: True
  postgres: 9999-12-31T23:59:59.999999+00:00 comes back equal: True
