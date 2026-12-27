"""Backfill: load a date range for every zone, then dbt build.

    python -m power_market_lens.flows.backfill --start 2026-07-19 --end 2026-10-17
    ... --entities weather_forecasts          # only the weather, no ENTSO-E request

The client splits the range into 30-day requests with backoff, so a multi-year
backfill respects ENTSO-E's rate limits. A zone whose load fails does not stop
the others; the run fails at the end, naming it. Raw is append-only and staging keeps
the latest load, so running the same backfill twice changes nothing downstream.
"""

import argparse
from datetime import UTC, date, datetime

from prefect import flow, get_run_logger

from power_market_lens.config import load_settings
from power_market_lens.flows.tasks import (
    JOBS,
    WEATHER_ENTITY,
    load_weather,
    load_zones,
    raise_for_failed,
    run_build,
    run_monitor,
)
from power_market_lens.flows.windows import backfill_windows
from power_market_lens.zones import ZONES

ENTITIES = (*JOBS, WEATHER_ENTITY)


@flow(name="power-market-lens-backfill")
def backfill(
    start_date: date,
    end_date: date,
    zones: list[str] | None = None,
    entities: list[str] | None = None,
) -> dict[str, int]:
    """`zones` narrows the ENTSO-E loads; the weather has no zone, so only
    `entities` can leave it out."""
    settings = load_settings()
    logger = get_run_logger()
    windows = backfill_windows(start_date, end_date, datetime.now(UTC))
    logger.info("Backfill %s–%s into %s", start_date, end_date, settings.database)

    chosen = entities or list(ENTITIES)
    counts, failed = load_zones(
        zones or sorted(ZONES), windows, entities=tuple(e for e in JOBS if e in chosen)
    )
    if WEATHER_ENTITY in chosen:
        weather_counts, weather_failed = load_weather(windows)
        counts |= weather_counts
        failed += weather_failed
    failed += run_build(settings.app_env)
    failed += run_monitor(settings.app_env)  # the monitor scores the whole history (ADR-008)
    raise_for_failed(failed)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--zones", nargs="*", default=None, help="zone codes, default all")
    parser.add_argument(
        "--entities", nargs="*", default=None, choices=ENTITIES, help="what to load, default all"
    )
    args = parser.parse_args()
    backfill(args.start, args.end, args.zones, args.entities)


if __name__ == "__main__":
    main()
