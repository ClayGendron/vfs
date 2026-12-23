"""The network model: time on a profile from counts, and the TCP slow-start ramp."""

from __future__ import annotations

import pytest

from ..network import INITIAL_WINDOW, PROFILES, Window, modelled_ms, ramp_round_trips

CROSS_ZONE = PROFILES["cross-zone"]


@pytest.mark.parametrize(
    ("flight", "extra"),
    [(0, 0), (14_600, 0), (14_601, 1), (43_800, 1), (43_801, 2), (133_800_000, 13)],
)
def test_ramp_on_a_cold_window(flight: int, extra: int) -> None:
    assert ramp_round_trips(flight, INITIAL_WINDOW) == extra


def test_the_window_grows_by_each_flight_and_resets() -> None:
    window = Window()
    assert window.send(20_000) == 1
    assert window.size == INITIAL_WINDOW + 20_000
    assert window.send(34_600) == 0
    window.reset()
    assert window.size == INITIAL_WINDOW


def test_time_on_a_profile_is_round_trips_and_transfer() -> None:
    counts = {
        "round_trips": 10,
        "ramp_round_trips": 1,
        "connections": 1,
        "bytes_sent": 400_000,
        "bytes_received": 600_000,
    }
    assert modelled_ms(CROSS_ZONE, counts) == pytest.approx(2 * (10 + 1 + 2) + 8.0)


def test_the_review_vector_page_costs_a_second_of_transfer_at_one_gigabit() -> None:
    counts = {"round_trips": 0, "ramp_round_trips": 0, "connections": 0, "bytes_sent": 133_800_000, "bytes_received": 0}
    assert modelled_ms(CROSS_ZONE, counts) == pytest.approx(1070.4)


def test_the_four_profiles() -> None:
    assert {name: (p.rtt_ms, p.megabits_per_second) for name, p in PROFILES.items()} == {
        "same-zone": (0.5, 10_000),
        "cross-zone": (2.0, 1_000),
        "cross-region": (40.0, 200),
        "internet": (80.0, 50),
    }
