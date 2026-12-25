== sqlite
  a job of 10 seconds is claimed: True in 2 statements; a rival: False in 1
  at 305 seconds the same call answers running ; ann is shown 1
  20 second claims: {True: 1, False: 19} ; the holder's finish: True ; ann is shown 1
  a chunk of 4 removes 4 rows of people and leaves 4 jobs; finishes stored: 4 ; finished jobs with no row of people: 0
  180 finishes made after the lapse against 6 chunks: {'lost': 108, 'stored': 72} ; tries of a chunk 6 ; tries of a finish 180
  what the chunks gave, an int where they committed: {'int': 6}
  finished jobs with no row of people: 0 ; rows of people with no job: 0
== postgres
  a job of 10 seconds is claimed: True in 2 statements; a rival: False in 1
  at 305 seconds the same call answers running ; ann is shown 1
  20 second claims: {True: 1, False: 19} ; the holder's finish: True ; ann is shown 1
  a chunk of 4 removes 4 rows of people and leaves 4 jobs; finishes stored: 4 ; finished jobs with no row of people: 0
  180 finishes made after the lapse against 6 chunks: {'stored': 180} ; tries of a chunk 16 ; tries of a finish 182
  what the chunks gave, an int where they committed: {'int': 6}
  finished jobs with no row of people: 0 ; rows of people with no job: 0
  while a stop holds the session's row, the hold of a rewind, FOR UPDATE: waits
  while a stop holds the session's row, the close, which sets removed_at: does not wait
  while a stop holds the session's row, the freeing of the name, which sets id to null: waits
