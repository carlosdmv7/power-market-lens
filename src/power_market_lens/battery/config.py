"""The virtual battery's configuration, read from `config/battery.toml`.

Validated at load: a misspelt key or a lead time the API does not offer fails
here, not as a silently different forecast later.
"""

from datetime import date
from pathlib import Path
import tomllib
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONFIG_FILE = Path(__file__).resolve().parents[3] / "config" / "battery.toml"


class _Config(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class BatteryRules(_Config):
    power_mw: float = Field(gt=0)
    capacity_mwh: float = Field(gt=0)
    round_trip_efficiency: float = Field(gt=0, le=1)
    max_cycles_per_day: float = Field(gt=0)
    wear_cost_eur_per_mwh: float = Field(ge=0)


class BacktestConfig(_Config):
    first_day: date


LocalHour = Annotated[int, Field(ge=0, le=23)]


class FixedHours(_Config):
    charge: tuple[LocalHour, ...] = Field(min_length=1)
    discharge: tuple[LocalHour, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _charges_before_it_sells(self) -> Self:
        # The battery starts each day empty, so any other order sells nothing.
        if max(self.charge) >= min(self.discharge):
            raise ValueError("every charge hour must come before the first discharge hour")
        return self


class WeatherPoint(_Config):
    id: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class WeatherConfig(_Config):
    model: str
    # Whole days: the Previous Runs API offers lead times of 1 to 7 days. One
    # day is refused because it is issued after the auction closes for the last
    # hours of the delivery day (ADR-014).
    lead_time_hours: int = Field(ge=48, le=168, multiple_of=24)
    first_day: date
    points: tuple[WeatherPoint, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _ids_are_unique(self) -> Self:
        ids = [point.id for point in self.points]
        if len(set(ids)) != len(ids):
            raise ValueError(f"repeated weather point id in {ids}")
        return self


class BatteryConfig(_Config):
    battery: BatteryRules
    backtest: BacktestConfig
    fixed_hours: FixedHours
    weather: WeatherConfig


def load_battery_config(path: Path = CONFIG_FILE) -> BatteryConfig:
    with path.open("rb") as file:
        return BatteryConfig.model_validate(tomllib.load(file))
