"""Open-Meteo weather forecasts with a fixed lead time: fetch, parse, append to raw.

The Previous Runs API returns, for each hour, the value forecast N days before
that hour (`<variable>_previous_dayN`). The price forecast needs weather as it
was known before the auction, and this is the archive that keeps it: the
Historical Forecast API joins the first hours of every run, so its values were
issued after our decision (ADR-014).

Free for non-commercial use, without a key; the data is CC BY 4.0, so whatever
shows it must credit Open-Meteo.
"""

from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, time as clock, timedelta
import logging
import time

import duckdb
import requests

from power_market_lens.battery.config import WeatherConfig
from power_market_lens.ingest.models import WeatherForecastRow
from power_market_lens.ingest.warehouse import append_rows

log = logging.getLogger(__name__)

API = "https://previous-runs-api.open-meteo.com/v1/forecast"
TABLE = "open_meteo_weather_forecasts"
# API variable -> (row field, unit). The units are checked on every response.
VARIABLES = {
    "wind_speed_100m": ("wind_speed_100m_kmh", "km/h"),
    "shortwave_radiation": ("shortwave_radiation_wm2", "W/m²"),
    "temperature_2m": ("temperature_2m_c", "°C"),
}
# Days per request: every point and variable of a quarter is about 60,000
# values, which the API answers in a few seconds.
CHUNK_DAYS = 90

# (config, first day, last day inclusive) -> one document per point, in order.
Fetch = Callable[[WeatherConfig, date, date], list[dict]]


class OpenMeteoDocumentError(ValueError):
    """The response is not what was asked for, or has an unexpected shape."""


def _api_name(variable: str, lead_time_hours: int) -> str:
    return f"{variable}_previous_day{lead_time_hours // 24}"


def fetch_forecasts(
    config: WeatherConfig,
    first: date,
    last: date,
    *,
    attempts: int = 4,
    base_delay_s: float = 15.0,
    sleep: Callable[[float], None] = time.sleep,
) -> list[dict]:
    """Every point's forecasts for the UTC days `first` to `last`, inclusive.

    A 429, a 5xx, a timeout or a dropped connection is retried with exponential
    backoff; anything else is raised at once. The waits add up to more than a
    minute because the API's tightest quota is per minute.
    """
    params = {
        "latitude": ",".join(str(point.latitude) for point in config.points),
        "longitude": ",".join(str(point.longitude) for point in config.points),
        "hourly": ",".join(_api_name(v, config.lead_time_hours) for v in VARIABLES),
        "models": config.model,
        "timezone": "UTC",
        "start_date": first.isoformat(),
        "end_date": last.isoformat(),
    }
    for attempt in range(1, attempts + 1):
        try:
            response = requests.get(API, params=params, timeout=60)
            response.raise_for_status()
            body = response.json()
            # One point comes back as an object, several as a list.
            return body if isinstance(body, list) else [body]
        except (requests.HTTPError, requests.Timeout, requests.ConnectionError) as error:
            status = getattr(getattr(error, "response", None), "status_code", None)
            transient = status is None or status == 429 or status >= 500
            if not transient or attempt == attempts:
                raise
            delay = base_delay_s * 2 ** (attempt - 1)
            log.warning("Open-Meteo failed (%r); retry %d in %.0fs", error, attempt, delay)
            sleep(delay)
    raise AssertionError("unreachable")  # the loop either returns or raises


def parse_forecasts(docs: list[dict], config: WeatherConfig) -> list[WeatherForecastRow]:
    """One row per point and hour. An hour missing any variable gives no row:
    missing stays missing, and the completeness test in dbt sees it."""
    if len(docs) != len(config.points):
        raise OpenMeteoDocumentError(f"asked for {len(config.points)} points, got {len(docs)}")
    rows: list[WeatherForecastRow] = []
    incomplete = 0
    for point, doc in zip(config.points, docs, strict=True):
        series = _checked_series(doc, config, point.id)
        for hour, *values in zip(doc["hourly"]["time"], *series.values(), strict=True):
            if any(value is None for value in values):
                incomplete += 1
                continue
            rows.append(
                WeatherForecastRow(
                    point_id=point.id,
                    latitude=point.latitude,
                    longitude=point.longitude,
                    weather_model=config.model,
                    valid_hour_utc=datetime.fromisoformat(hour).replace(tzinfo=UTC),
                    lead_time_hours=config.lead_time_hours,
                    **dict(zip(series, values, strict=True)),
                )
            )
    if incomplete:
        log.warning("Open-Meteo: %d point-hours without every variable, not stored", incomplete)
    return rows


def _checked_series(doc: dict, config: WeatherConfig, point_id: str) -> dict[str, list]:
    """The document's values by row field, once its clock and units are checked."""
    if doc.get("utc_offset_seconds") != 0:
        raise OpenMeteoDocumentError(f"{point_id}: expected UTC, got {doc.get('timezone')}")
    series = {}
    for variable, (field, unit) in VARIABLES.items():
        name = _api_name(variable, config.lead_time_hours)
        found = doc["hourly_units"].get(name)
        if found != unit:
            raise OpenMeteoDocumentError(f"{point_id}: expected {name} in {unit}, got {found}")
        series[field] = doc["hourly"][name]
    return series


def _chunks(first: date, last: date) -> Iterator[tuple[date, date]]:
    while first <= last:
        chunk_last = min(first + timedelta(days=CHUNK_DAYS - 1), last)
        yield first, chunk_last
        first = chunk_last + timedelta(days=1)


def load_weather_forecasts(
    con: duckdb.DuckDBPyConnection,
    config: WeatherConfig,
    start: datetime,
    end: datetime,
    *,
    fetch: Fetch = fetch_forecasts,
    run_id: str,
) -> int:
    """Append the forecasts for the UTC days that [start, end) touches, from
    the archive's first day on. Returns the rows appended."""
    first = max(start.astimezone(UTC).date(), config.first_day)
    last = (end.astimezone(UTC) - timedelta(microseconds=1)).date()
    appended = 0
    for chunk_first, chunk_last in _chunks(first, last):
        rows = parse_forecasts(fetch(config, chunk_first, chunk_last), config)
        appended += append_rows(
            con,
            TABLE,
            rows,
            source="open-meteo:previous-runs",
            window_start=datetime.combine(chunk_first, clock(0), tzinfo=UTC),
            window_end=datetime.combine(chunk_last + timedelta(days=1), clock(0), tzinfo=UTC),
            run_id=run_id,
        )
    return appended
