"""When a run that ended before tomorrow's prices hands over to a later attempt."""

from datetime import UTC, datetime

import pytest

from power_market_lens.flows import handover, tasks
from power_market_lens.flows.handover import next_attempt


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def test_nothing_to_do_once_tomorrows_prices_are_built():
    assert next_attempt(utc("2026-12-13 05:00"), built=True) is None


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # Winter, Brussels = UTC+1: a run at 04:50 UTC (05:50 local), the hour
        # GitHub actually started the scheduled runs of 11–13 Dec 2026.
        ("2026-12-13 04:50", "2026-12-13 12:15"),
        # Summer, Brussels = UTC+2.
        ("2026-07-01 06:00", "2026-07-01 11:15"),
        # Just after local midnight: still the same calendar day in Brussels.
        ("2026-12-12 23:30", "2026-12-13 12:15"),
    ],
)
def test_an_early_run_hands_over_to_just_after_the_auction(now, expected):
    assert next_attempt(utc(now), built=False) == utc(expected)


def test_a_late_auction_is_retried_every_45_minutes():
    assert next_attempt(utc("2026-12-13 12:30"), built=False) == utc("2026-12-13 13:15")


def test_no_retry_after_eight_in_the_evening():
    # 19:30 UTC is 20:30 in Brussels: the scheduled slots and the freshness
    # check take it from there.
    assert next_attempt(utc("2026-12-13 19:30"), built=False) is None


def test_the_last_retry_comes_just_before_eight():
    assert next_attempt(utc("2026-12-13 18:59"), built=False) == utc("2026-12-13 19:44")


def test_the_cli_prints_the_utc_time_or_nothing(monkeypatch, capsys):
    monkeypatch.setattr(tasks, "tomorrows_prices_built", lambda zones, now: True)
    handover.main()
    assert capsys.readouterr().out == ""

    monkeypatch.setattr(tasks, "tomorrows_prices_built", lambda zones, now: False)
    monkeypatch.setattr(handover, "next_attempt", lambda now, built: utc("2026-12-13 12:15"))
    handover.main()
    assert capsys.readouterr().out == "2026-12-13T12:15:00Z\n"


def test_a_failed_check_hands_over_nothing(monkeypatch, capsys):
    def broken(zones, now):
        raise RuntimeError("MotherDuck is unreachable")

    monkeypatch.setattr(tasks, "tomorrows_prices_built", broken)
    handover.main()

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "No hand-over" in captured.err


def test_now_must_carry_a_time_zone():
    with pytest.raises(ValueError, match="timezone-aware"):
        next_attempt(datetime(2026, 12, 13, 5), built=False)  # noqa: DTZ001
