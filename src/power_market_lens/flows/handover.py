"""When should the pipeline try again? (ADR-012)

    python -m power_market_lens.flows.handover    # prints a UTC time, or nothing

GitHub's scheduler fires few of the pipeline's six daily slots, and hours
late: in December 2026, one or two a day, the slot meant for the afternoon
often starting the next morning. A run that ends before tomorrow's prices
are out therefore hands over to a later attempt it schedules itself: a waiter
workflow sleeps until the time printed here, then dispatches the pipeline.
`workflow_dispatch` does not go through the scheduler that drops runs.

The rule, in Brussels time, the clock SDAC runs on:

- tomorrow's prices are built: no later attempt is needed;
- before 13:15: try at 13:15, just after the auction results (about 12:45)
  have reached ENTSO-E;
- from 13:15 to 20:00: the auction or ENTSO-E is late; try again in 45 minutes;
- from 20:00: stop. The scheduled slots keep trying, and the freshness check
  reports the day if the prices never arrive.
"""

from datetime import datetime, time, timedelta
from pathlib import Path

from power_market_lens.zones import SDAC_TIMEZONE, ZONES

FIRST_ATTEMPT = time(13, 15)
LAST_ATTEMPT = time(20, 0)
RETRY_AFTER = timedelta(minutes=45)


def next_attempt(now: datetime, built: bool) -> datetime | None:
    """When the pipeline should run next for tomorrow's prices; None for no need."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if built:
        return None
    local = now.astimezone(SDAC_TIMEZONE)
    first = local.replace(
        hour=FIRST_ATTEMPT.hour, minute=FIRST_ATTEMPT.minute, second=0, microsecond=0
    )
    if local < first:
        return first
    if local.time() < LAST_ATTEMPT:
        return local + RETRY_AFTER
    return None


def main() -> None:
    """Print the next attempt's UTC time, or nothing.

    In GitHub Actions the time is also written as `at=…` to the step's output
    file ($GITHUB_OUTPUT), and the workflow reads it from there, never from
    stdout: on 13 Dec 2026 MotherDuck printed a compute-limit warning to
    stdout, the workflow took it for the time, and the wait it started failed.

    A failed check prints nothing: the run that asks has already done its
    work, and a hand-over is an extra, not a duty. The scheduled slots and the
    freshness check still cover the day.
    """
    # Imported here: the flows' tasks bring Prefect, which the rule above does not need.
    from datetime import UTC  # noqa: PLC0415
    import os  # noqa: PLC0415
    import sys  # noqa: PLC0415

    from power_market_lens.flows.tasks import tomorrows_prices_built  # noqa: PLC0415

    now = datetime.now(UTC)
    try:
        built = tomorrows_prices_built(sorted(ZONES), now)
    except Exception as error:  # noqa: BLE001 - see the docstring
        print(
            f"::warning::No hand-over: could not check tomorrow's prices ({error})", file=sys.stderr
        )
        return
    attempt = next_attempt(now, built)
    if attempt is None:
        return
    at = attempt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(at)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as file:
            file.write(f"at={at}\n")


if __name__ == "__main__":
    main()
