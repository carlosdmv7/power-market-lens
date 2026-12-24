"""Open-Meteo forecasts against a recorded response; no network (CLAUDE.md)."""

import copy
from datetime import UTC, date, datetime, timedelta
import json
from pathlib import Path

import duckdb
import pytest
import requests

from power_market_lens.battery.config import load_battery_config
from power_market_lens.ingest import open_meteo
from power_market_lens.ingest.warehouse import ensure_raw_tables

FIXTURE = (
    Path(__file__).parent
    / "fixtures"
    / "open_meteo"
    / "recorded_previous_runs_2024-03-07_2024-03-08.json"
)
CONFIG = load_battery_config().weather
MARCH_8, MARCH_9 = datetime(2024, 3, 8, tzinfo=UTC), datetime(2024, 3, 9, tzinfo=UTC)


@pytest.fixture
def docs() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture
def con():
    connection = duckdb.connect()
    ensure_raw_tables(connection)
    yield connection
    connection.close()


def one_day(docs: list[dict]) -> list[dict]:
    """The recorded response cut to its second, complete day."""
    cut = copy.deepcopy(docs)
    for doc in cut:
        doc["hourly"] = {name: values[24:] for name, values in doc["hourly"].items()}
    return cut


def test_hours_missing_a_variable_give_no_row(docs):
    rows = open_meteo.parse_forecasts(docs, CONFIG)

    # Wind starts at 18:00 on the 7th, so that day has 6 complete hours.
    assert len(rows) == 9 * (6 + 24)
    assert min(row.valid_hour_utc for row in rows) == datetime(2024, 3, 7, 18, tzinfo=UTC)


def test_values_keep_their_point_hour_and_variable(docs):
    rows = open_meteo.parse_forecasts(docs, CONFIG)
    position = [point.id for point in CONFIG.points].index("sevilla")
    hourly = docs[position]["hourly"]
    noon = hourly["time"].index("2024-03-08T12:00")

    (row,) = [
        r
        for r in rows
        if r.point_id == "sevilla" and r.valid_hour_utc == datetime(2024, 3, 8, 12, tzinfo=UTC)
    ]

    assert row.lead_time_hours == 48
    assert row.wind_speed_100m_kmh == hourly["wind_speed_100m_previous_day2"][noon]
    assert row.shortwave_radiation_wm2 == hourly["shortwave_radiation_previous_day2"][noon]
    assert row.temperature_2m_c == hourly["temperature_2m_previous_day2"][noon]


def test_the_grid_cell_answering_is_the_one_asked_for(docs):
    # The API matches documents to points by order alone.
    for point, doc in zip(CONFIG.points, docs, strict=True):
        assert abs(doc["latitude"] - point.latitude) <= 0.25
        assert abs(doc["longitude"] - point.longitude) <= 0.25


def test_another_unit_is_refused(docs):
    docs[0]["hourly_units"]["wind_speed_100m_previous_day2"] = "m/s"
    with pytest.raises(open_meteo.OpenMeteoDocumentError, match="km/h"):
        open_meteo.parse_forecasts(docs, CONFIG)


def test_local_time_is_refused(docs):
    docs[0]["utc_offset_seconds"] = 3600
    with pytest.raises(open_meteo.OpenMeteoDocumentError, match="UTC"):
        open_meteo.parse_forecasts(docs, CONFIG)


def test_a_missing_point_is_refused(docs):
    with pytest.raises(open_meteo.OpenMeteoDocumentError, match="9 points, got 8"):
        open_meteo.parse_forecasts(docs[:-1], CONFIG)


def test_loading_twice_appends_once_and_a_revision_is_kept(con, docs):
    day = one_day(docs)

    def load(run: str) -> int:
        return open_meteo.load_weather_forecasts(
            con, CONFIG, MARCH_8, MARCH_9, fetch=lambda *_: day, run_id=run
        )

    assert (load("a"), load("b")) == (9 * 24, 0)
    day[0]["hourly"]["temperature_2m_previous_day2"][5] += 1
    assert load("c") == 1


def test_a_long_window_is_split_and_starts_with_the_archive(con):
    asked = []

    def fetch(_, first, last):
        asked.append((first, last))
        return [
            {
                "utc_offset_seconds": 0,
                "hourly_units": {
                    f"{name}_previous_day2": unit
                    for name, (_, unit) in open_meteo.VARIABLES.items()
                },
                "hourly": {
                    "time": [],
                    **{f"{name}_previous_day2": [] for name in open_meteo.VARIABLES},
                },
            }
            for _ in CONFIG.points
        ]

    open_meteo.load_weather_forecasts(
        con,
        CONFIG,
        datetime(2024, 1, 1, tzinfo=UTC),
        datetime(2024, 9, 1, tzinfo=UTC),
        fetch=fetch,
        run_id="r",
    )

    assert asked[0][0] == CONFIG.first_day
    assert asked[-1][1] == date(2024, 8, 31)  # the window's end is exclusive
    assert all((last - first).days < open_meteo.CHUNK_DAYS for first, last in asked)
    for (_, last), (following, _) in zip(asked, asked[1:], strict=False):
        assert following == last + timedelta(days=1)


def test_a_window_before_the_archive_asks_for_nothing(con):
    def fetch(*_):
        raise AssertionError("no request expected")

    start = datetime(2024, 1, 1, tzinfo=UTC)
    count = open_meteo.load_weather_forecasts(
        con, CONFIG, start, start + timedelta(days=5), fetch=fetch, run_id="r"
    )
    assert count == 0


class _Response:
    def __init__(self, status: int, body=None):
        self.status_code, self._body = status, body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code), response=self)

    def json(self):
        return self._body


@pytest.mark.parametrize(("statuses", "waits"), [([429, 503, 200], [15, 30]), ([200], [])])
def test_transient_errors_are_retried(monkeypatch, statuses, waits):
    responses = iter([_Response(status, [{}]) for status in statuses])
    monkeypatch.setattr(open_meteo.requests, "get", lambda *_, **__: next(responses))
    slept = []

    day = date(2024, 3, 8)
    assert open_meteo.fetch_forecasts(CONFIG, day, day, sleep=slept.append) == [{}]
    assert slept == waits


def test_a_rejected_request_is_not_retried(monkeypatch):
    monkeypatch.setattr(open_meteo.requests, "get", lambda *_, **__: _Response(400))
    day = date(2024, 3, 8)
    with pytest.raises(requests.HTTPError):
        open_meteo.fetch_forecasts(CONFIG, day, day, sleep=lambda _: pytest.fail("retried"))
