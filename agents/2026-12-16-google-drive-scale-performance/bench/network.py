"""Network profiles, and the arithmetic that turns a call's wire counts into time on each.

The time of a call on a profile is computed from the counted pass, never measured::

    rtt_ms * (round_trips + ramp_round_trips + tls_round_trips * connections)
        + 8 * (bytes_sent + bytes_received) / megabits_per_second / 1000

The profile figures are an assumption, typical of public clouds; no deployment was measured.
The ramp models TCP slow start from a cold window and ignores loss and the receiver's window.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

INITIAL_WINDOW = 14_600
"""Ten segments of 1,460 bytes, the initial congestion window of RFC 6928."""


@dataclass(frozen=True)
class Profile:
    """One network between a vfs host and its database server."""

    name: str
    rtt_ms: float
    megabits_per_second: float
    tls_round_trips: int = 2


PROFILES: dict[str, Profile] = {
    p.name: p
    for p in (
        Profile("same-zone", 0.5, 10_000),
        Profile("cross-zone", 2.0, 1_000),
        Profile("cross-region", 40.0, 200),
        Profile("internet", 80.0, 50),
    )
}


# ---------------------------------------------------------------------------
# Time on a profile
# ---------------------------------------------------------------------------


def modelled_ms(profile: Profile, counts: Mapping[str, int]) -> float:
    """The time one call's counts cost on *profile*, in milliseconds."""
    waits = counts["round_trips"] + counts["ramp_round_trips"] + profile.tls_round_trips * counts["connections"]
    transfer = 8 * (counts["bytes_sent"] + counts["bytes_received"]) / profile.megabits_per_second / 1000
    return profile.rtt_ms * waits + transfer


# ---------------------------------------------------------------------------
# Slow start
# ---------------------------------------------------------------------------


def ramp_round_trips(flight: int, window: int) -> int:
    """Extra round trips a flight of *flight* bytes costs on a window of *window* bytes.

    ``max(0, ceil(log2(flight / window + 1)) - 1)``, in integers: the window doubles each round trip,
    so *k* round trips carry ``window * (2**k - 1)`` bytes.
    """
    trips, carried = 0, 0
    while carried < flight:
        carried += window << trips
        trips += 1
    return max(0, trips - 1)


class Window:
    """One direction of one connection: its congestion window, grown by each flight it carries."""

    def __init__(self) -> None:
        self.size = INITIAL_WINDOW

    def send(self, flight: int) -> int:
        """Carry one flight; return the extra round trips it cost, and grow the window by it."""
        extra = ramp_round_trips(flight, self.size)
        self.size += flight
        return extra

    def reset(self) -> None:
        """Start cold again, as an idle connection does after one retransmission timeout."""
        self.size = INITIAL_WINDOW
