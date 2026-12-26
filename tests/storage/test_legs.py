"""Which tests the thinned legs ask, and that a contract test which one connection may answer differently says so."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.storage import test_conformance as conformance
from tests.support.legs import (
    Leg,
    asked_again_on,
    contract_tests,
    left_to_the_file,
    reason_asked,
    silent_on_one_connection,
    thinned,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

CONTRACTS = conformance.POSTGRES_CONTRACTS


def _asks(leg: type) -> set[str]:
    """The names pytest collects from *leg*: a name set to ``None`` hides the inherited test."""
    return {name for name in dir(leg) if name.startswith("test_") and callable(getattr(leg, name))}


def _names(contracts: Iterable[type], leg: Leg | None = None) -> set[str]:
    """Every test the *contracts* define, or those marked for *leg*."""
    found = contract_tests(*contracts)
    return {name for name, contract in found if leg is None or reason_asked(vars(contract)[name], leg) is not None}


def test_the_whole_legs_ask_every_contract_test() -> None:
    """Guards: a contract left out of the leg that proves an engine."""
    assert _asks(conformance.TestSqliteConformance) >= _names(CONTRACTS)
    assert _asks(conformance.TestPostgresConformance) >= _names(CONTRACTS)


def test_the_in_memory_leg_asks_the_marked_tests_and_no_other() -> None:
    marked = _names(CONTRACTS, Leg.ONE_CONNECTION)
    assert marked
    assert _asks(conformance.TestMemoryConformance) == marked


def test_the_psycopg_leg_asks_six_contracts_whole_and_the_marked_tests_of_the_rest() -> None:
    """Guards: a contract added to the Postgres legs of which the second driver asks nothing."""
    whole = _names(conformance.PSYCOPG_WHOLE)
    marked = _names(CONTRACTS, Leg.SECOND_DRIVER)
    assert marked and not marked & whole
    assert _asks(conformance.TestPostgresPsycopgConformance) == whole | marked


@pytest.mark.parametrize("contract", CONTRACTS, ids=lambda contract: contract.__name__)
def test_a_test_one_connection_may_answer_differently_says_whether_it_is_asked_in_memory(contract: type) -> None:
    """Guards: a new contract test that races, closes or stages a seam and silently never meets one connection."""
    silent = silent_on_one_connection(contract)
    assert silent == [], f"mark each asked_again_on(Leg.ONE_CONNECTION, why) or left_to_the_file(why): {silent}"


# ---------------------------------------------------------------------------
# The marks themselves
# ---------------------------------------------------------------------------


async def _closes(storage) -> None:
    await storage.close()


class _Contract:
    async def test_plain(self, storage) -> None:
        await storage.read()

    async def test_races(self, storage) -> None:
        await storage.gather()

    async def test_closes_through_a_helper(self, storage) -> None:
        await _closes(storage)

    @asked_again_on(Leg.ONE_CONNECTION, "it closes")
    async def test_asked(self, storage) -> None:
        await storage.close()

    @left_to_the_file("nothing follows the close")
    async def test_left(self, storage) -> None:
        await storage.close()

    @asked_again_on(Leg.SECOND_DRIVER, "it counts rows")
    async def test_marked_for_another_leg(self, storage) -> None:
        await storage.close()


class _Whole:
    def test_of_a_whole_contract(self) -> None: ...


def test_a_test_that_races_or_closes_and_says_nothing_is_named() -> None:
    assert silent_on_one_connection(_Contract) == [
        "test_races",
        "test_closes_through_a_helper",
        "test_marked_for_another_leg",
    ]


def test_a_thinned_class_hides_what_its_leg_is_not_asked() -> None:
    @thinned(Leg.ONE_CONNECTION, whole=(_Whole,))
    class Thinned(_Contract, _Whole): ...

    assert _asks(Thinned) == {"test_asked", "test_of_a_whole_contract"}
    assert _asks(_Contract) > {"test_plain", "test_asked"}, "the contract itself is untouched"
    assert reason_asked(_Contract.test_asked, Leg.ONE_CONNECTION) == "it closes"
