"""Re-record the real Open-Meteo response the weather tests run against.

    uv run python scripts/record_open_meteo_fixtures.py

Makes the request the loader makes (power_market_lens.ingest.open_meteo). The
two days are the archive's edge: wind and radiation start on 2024-03-07 in the
evening, so the first day is mostly nulls and the second is complete.
"""

from datetime import date
import json
from pathlib import Path

from power_market_lens.battery.config import load_battery_config
from power_market_lens.ingest.open_meteo import fetch_forecasts

FIXTURES = Path(__file__).parents[1] / "tests" / "ingest" / "fixtures" / "open_meteo"


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    docs = fetch_forecasts(load_battery_config().weather, date(2024, 3, 7), date(2024, 3, 8))
    path = FIXTURES / "recorded_previous_runs_2024-03-07_2024-03-08.json"
    path.write_text(json.dumps(docs, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{path.name}: {len(docs)} points")


if __name__ == "__main__":
    main()
