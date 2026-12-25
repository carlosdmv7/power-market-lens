"""Daily refresh: re-pull the trailing window for every zone, dbt build, score
the hours for unusual conditions (ADR-008), then check that ENTSO-E is still
delivering (source freshness). A zone whose load
fails does not stop the others; the run fails at the end, naming it. The
Eurostat household prices are loaded too, when Eurostat has updated them, and
the weather forecasts for the Spanish price forecast (ADR-014).

Run as a plain process (ADR-002): `python -m power_market_lens.flows.daily`.
Scheduled runs add `--skip-if-done`: the pipeline is scheduled several times a
day because GitHub drops scheduled runs, and only the first attempt that finds
tomorrow's prices missing does the work.
With PREFECT_API_URL and PREFECT_API_KEY set, the run is recorded in Prefect
Cloud; without them it runs against a temporary local Prefect server.
APP_ENV picks the database and the dbt target (dev or prod).
"""

import argparse
from datetime import UTC, datetime

from prefect import flow, get_run_logger

from power_market_lens.config import load_settings
from power_market_lens.flows.tasks import (
    PRICE_MARTS,
    load_household_prices,
    load_weather,
    load_zones,
    raise_for_failed,
    run_build,
    run_monitor,
    source_freshness,
    tomorrows_prices_published,
    zones_missing_tomorrow,
)
from power_market_lens.flows.windows import daily_windows
from power_market_lens.zones import ZONES


@flow(name="power-market-lens-daily")
def daily_refresh(
    zones: list[str] | None = None,
    trailing_days: int | None = None,
    skip_if_done: bool = False,
    only_when_published: bool = False,
) -> dict[str, int]:
    """`only_when_published` (the retries Auction wait starts, ADR-012): a
    retry is about tomorrow's prices only. It skips until ENTSO-E publishes
    them for a zone still missing them, then loads those zones' prices and
    builds the two price marts, nothing else. The full refresh (every
    entity, the whole build, the monitor) is the scheduled runs' job: in
    December 2026, retries doing it every 45 to 90 minutes spent MotherDuck's
    daily compute and the throttled runs failed."""
    settings = load_settings()
    logger = get_run_logger()
    now = datetime.now(UTC)
    zone_codes = zones or sorted(ZONES)
    if skip_if_done:
        missing = _missing(zone_codes, now, logger)
        if not missing:
            logger.info("Tomorrow's prices are already built for every zone; nothing to do")
            return {}
        if only_when_published:
            published = _published(missing, now, logger)
            if not published:
                logger.info(
                    "Tomorrow's prices for %s are not on ENTSO-E yet; nothing new to load",
                    ", ".join(missing),
                )
                return {}
            return _prices_only(published, now, settings, logger)
    windows = daily_windows(now, trailing_days or settings.trailing_window_days)
    logger.info("Daily refresh of %s into %s: %s", zone_codes, settings.database, windows)

    counts, failed = load_zones(zone_codes, windows)
    household_counts, household_failed = load_household_prices()
    counts |= household_counts
    failed += household_failed
    weather_counts, weather_failed = load_weather(windows)
    counts |= weather_counts
    failed += weather_failed
    # A failed build is recorded, not raised: what it did build is still
    # monitored and checked for freshness, and the run fails at the end.
    failed += run_build(settings.app_env)
    # The monitor reads the marts just built, then dbt tests its table (ADR-008).
    failed += run_monitor(settings.app_env)
    # After the build, so the marts are refreshed with whatever did arrive
    # before a stale source fails the run.
    source_freshness(settings.app_env)
    raise_for_failed(failed)
    return counts


def _missing(zone_codes: list[str], now: datetime, logger) -> list[str]:
    try:
        return zones_missing_tomorrow(zone_codes, now)
    except Exception:  # noqa: BLE001 - a failed check must never skip the refresh
        logger.warning("Could not check whether today's work is done; refreshing", exc_info=True)
        return list(zone_codes)


def _published(zone_codes: list[str], now: datetime, logger) -> list[str]:
    """The zones ENTSO-E now publishes tomorrow's prices for; all of them when
    it cannot be asked, so a failed check never skips a load."""
    try:
        published = tomorrows_prices_published(zone_codes, now)
    except Exception:  # noqa: BLE001 - a failed check must never skip the refresh
        logger.warning("Could not ask ENTSO-E for tomorrow's prices; loading them", exc_info=True)
        return list(zone_codes)
    if published:
        logger.info("ENTSO-E now publishes tomorrow's prices for %s", ", ".join(published))
    return published


def _prices_only(zone_codes: list[str], now: datetime, settings, logger) -> dict[str, int]:
    """A retry's work: these zones' day-ahead prices, then the price marts."""
    windows = daily_windows(now, 1)
    logger.info(
        "Retry: loading day-ahead prices for %s into %s, then building the price marts",
        ", ".join(zone_codes),
        settings.database,
    )
    counts, failed = load_zones(zone_codes, windows, entities=("day_ahead_prices",))
    failed += run_build(settings.app_env, select=PRICE_MARTS)
    raise_for_failed(failed)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--skip-if-done",
        action="store_true",
        help="exit without loading when tomorrow's prices are already built (scheduled runs)",
    )
    parser.add_argument(
        "--only-when-published",
        action="store_true",
        help="with --skip-if-done: also exit while ENTSO-E has no new prices to load (retries)",
    )
    args = parser.parse_args()
    daily_refresh(skip_if_done=args.skip_if_done, only_when_published=args.only_when_published)


if __name__ == "__main__":
    main()
