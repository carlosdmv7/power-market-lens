from datetime import date

from pydantic import ValidationError
import pytest

from power_market_lens.battery.config import WeatherConfig, WeatherPoint, load_battery_config

POINT = WeatherPoint(id="a", latitude=40, longitude=-3)


def weather(**changes) -> WeatherConfig:
    values = {
        "model": "m",
        "lead_time_hours": 48,
        "first_day": date(2024, 3, 8),
        "points": (POINT,),
    }
    return WeatherConfig(**(values | changes))


def test_the_committed_file_is_valid():
    config = load_battery_config().weather
    assert config.lead_time_hours == 48
    assert len(config.points) == 9


def test_a_one_day_lead_time_is_refused():
    # Issued after the auction closed, for the last hours of the delivery day.
    with pytest.raises(ValidationError, match="lead_time_hours"):
        weather(lead_time_hours=24)


def test_a_repeated_point_id_is_refused():
    with pytest.raises(ValidationError, match="repeated weather point id"):
        weather(points=(POINT, POINT))
