# Races between a test's assertions and the product's background work

Plugins for pytest that move background work or plant a fault, each in process and without a change to the tree. Put this directory on `PYTHONPATH` and name one with `-p`.

- **`flushbeside.py`** holds the call log's flush until a claim is committed, and then keeps its write transaction open. It fails the claim's test as CI did. `TELL=1` prints which rows each flush carries.
- **`openclaim.py`** plants the fault that test guards: a claim still in its transaction when the call is handed on.
- **`raceoff.py`** switches the levers c, e and f off by the letters in `OFF`, and runs the three racing tests `REPEAT` times each. `RACELOG` names a file that records whether the statistics pass had ended before and after the count.
- **`delays.py`** starts the background work named in `LATE` (`stats`, `tools`, `embed`, `pool`, `flush`) `MS` milliseconds late. `EARLY=stats` holds each write until its statistics pass has ended, an order the product does not give.
- **`gate.py`** holds each statistics pass until the test's own code opens a connection on the engine or listens to it (`RELEASE`), and then lets it run beside that. The file `test_statistics.py` drives its own passes and is left out.
- **`flushgate.py`** holds each flush of the write-behind task until the test listens to an engine, something waits for the flush, or `HOLD` seconds pass.
