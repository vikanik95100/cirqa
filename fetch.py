"""Download the last N days of Cirqa data from Garmin Connect.

    .venv/bin/python fetch.py [days]   (default 30)

Uses the tokens saved by login.py. Raw answers go to data/raw/<date>.json,
one file per day, so we can see exactly what Garmin gives for the band.
"""
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from garminconnect import Garmin

TOKENS = "~/.garminconnect"
RAW = Path(__file__).parent / "data" / "raw"
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 30

CALLS = {
    "summary": "get_user_summary",
    "sleep": "get_sleep_data",
    "hrv": "get_hrv_data",
    "readiness": "get_training_readiness",
    "body_battery": "get_body_battery",
    "stress": "get_stress_data",
    "respiration": "get_respiration_data",
    "spo2": "get_spo2_data",
    "max_metrics": "get_max_metrics",
    "cycle": "get_menstrual_data_for_date",
    "heart_rates": "get_heart_rates",
    "steps_data": "get_steps_data",
    "intensity": "get_intensity_minutes_data",
    "fitnessage": "get_fitnessage_data",
    "activities": "get_activities_by_date",
}


def main() -> None:
    api = Garmin()
    api.login(tokenstore=TOKENS)
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW.parent / "devices.json").write_text(
        json.dumps(api.get_devices(), ensure_ascii=False, indent=1)
    )

    today = api.today()
    for i in range(DAYS):
        d = (today - timedelta(days=i)).isoformat()
        day = {"date": d}
        for key, method in CALLS.items():
            try:
                day[key] = getattr(api, method)(d, d) if key == "activities" else getattr(api, method)(d)
            except Exception as e:  # one missing metric should not stop the rest
                day[key] = None
                day.setdefault("_errors", {})[key] = type(e).__name__
            time.sleep(0.3)
        (RAW / f"{d}.json").write_text(json.dumps(day, ensure_ascii=False, indent=1))
        print(f"{d}: ok" + (f" (немає: {', '.join(day['_errors'])})" if "_errors" in day else ""))


if __name__ == "__main__":
    main()
