"""The job GitHub runs every hour (and you can run it locally).

    python -m pipeline.run                 # cloud / normal run
    python -m pipeline.run --from-raw DIR  # rebuild from saved raw days, no Garmin calls

Reads the encrypted Garmin tokens and day history from state/, downloads the
days that are new or missing, and writes:
    state/garmin.enc   refreshed tokens (Garmin rotates them)
    state/extras.enc   cycle calendar, load, habits, records (last good copy)
    state/week.enc     weekly summaries
    state/history.enc  compact day records, last 60 days
    site/data.enc      what the iPhone app shows, encrypted with the data key
    site/past.enc      the same screens for earlier days, loaded on demand
"""
import argparse
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import crypto, workout
from .extras import fetch_extras, load_extras
from .model import SCHEMA, build_app, normalize_day
from .past import calendar, day_index, past_views
from .plan import plan
from .states import split_nights, states
from .verdict import verdicts

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
SITE = ROOT / "site"
LOCAL = ROOT / "local"  # git-ignored, plaintext previews only
KEEP_DAYS = 60
BACKFILL = 30
REFETCH = 2  # today and the two days before it still change
KYIV = ZoneInfo("Europe/Kyiv")

CALLS = {
    "summary": "get_user_summary",
    "sleep": "get_sleep_data",
    "hrv": "get_hrv_data",
    "readiness": "get_training_readiness",
    "respiration": "get_respiration_data",
    "spo2": "get_spo2_data",
    "stress": "get_stress_data",
    "heart_rates": "get_heart_rates",
    "steps_data": "get_steps_data",
    "intensity": "get_intensity_minutes_data",
}


def load_history() -> dict:
    f = STATE / "history.enc"
    if not f.exists():
        return {}
    return json.loads(crypto.open_(crypto.state_key(), f.read_text()))


def save_history(hist: dict, today: date) -> None:
    """Keep only finished days: the last REFETCH days are downloaded again every run.
    So the file changes once a day, not hourly, and the repository stays small."""
    cut = (today - timedelta(days=REFETCH)).isoformat()
    hist = {k: hist[k] for k in sorted(hist)[-KEEP_DAYS:] if k < cut}
    if hist == load_history():
        return
    STATE.mkdir(exist_ok=True)
    (STATE / "history.enc").write_text(crypto.seal(crypto.state_key(), json.dumps(hist).encode()))


def garmin_login():
    from garminconnect import Garmin

    f = STATE / "garmin.enc"
    if not f.exists():
        raise SystemExit("state/garmin.enc is missing: run pipeline.seal_tokens on the Mac first.")
    tokens = crypto.open_(crypto.state_key(), f.read_text()).decode()
    api = Garmin()
    api.login(tokenstore=tokens)
    return api


def save_tokens(api) -> None:
    (STATE / "garmin.enc").write_text(crypto.seal(crypto.state_key(), api.client.dumps().encode()))


TODAY_ONLY = {
    "max_metrics": "get_max_metrics",
    "cycle": "get_menstrual_data_for_date",
    "fitnessage": "get_fitnessage_data",
}


def fetch_raw(api, d: str, recent: bool = False) -> dict:
    day = {"date": d}
    calls = {**CALLS, **TODAY_ONLY} if recent else CALLS
    for key, method in calls.items():
        try:
            day[key] = getattr(api, method)(d)
        except Exception as e:  # a metric the band doesn't record must not stop the run
            day[key] = None
            print(f"  {d} {key}: {type(e).__name__}")
        time.sleep(0.25)
    try:
        day.update(workout.fetch(api, d))
    except Exception as e:
        day["activities"] = None
        print(f"  {d} activities: {type(e).__name__}")
    return day


DAY_ENDS = 6  # until this hour the app keeps showing the evening's day, unless she has already slept


def shown_days(hist: dict, now: datetime) -> list[dict]:
    """Days for the app. After midnight the new day is empty, so it stays hidden until
    its sleep arrives or the morning comes; the day before keeps its full numbers."""
    days = sorted(hist.values(), key=lambda d: d["date"])
    last = days[-1]
    if len(days) > 1 and last["date"] == now.date().isoformat() and now.hour < DAY_ENDS and not last["sleep"].get("total"):
        synced = last.get("synced")
        days = days[:-1]
        if synced:  # the sync time is still the newest one
            days[-1] = {**days[-1], "synced": synced}
    return days


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-raw", type=Path)
    ap.add_argument("--preview", action="store_true", help="also write local/data.json (plaintext, git-ignored)")
    args = ap.parse_args()

    hist = load_history()
    if args.from_raw:
        for f in sorted(args.from_raw.glob("*.json")):
            raw = json.loads(f.read_text())
            hist[raw["date"]] = normalize_day(raw)
        today = datetime.now(KYIV).date()
        days = shown_days(hist, datetime.now(KYIV))
        body = load_extras(STATE)
    else:
        api = garmin_login()
        today = api.today()
        wanted = [(today - timedelta(days=i)).isoformat() for i in range(BACKFILL)]
        # refetch days saved by an older version of this script, so new fields fill in once
        todo = [d for d in wanted if d not in hist or hist[d].get("schema") != SCHEMA or d >= (today - timedelta(days=REFETCH)).isoformat()]
        print(f"Fetching {len(todo)} day(s)")
        recent = (today - timedelta(days=1)).isoformat()
        for d in sorted(todo):
            hist[d] = normalize_day(fetch_raw(api, d, recent=d >= recent))
        for d in wanted:  # workouts saved before their details were collected
            if d not in todo and any(a.get("v") != workout.V for a in hist[d].get("acts") or []):
                try:
                    hist[d]["acts"] = workout.activities(workout.fetch(api, d))
                except Exception as e:
                    print(f"  {d} workouts: {type(e).__name__}")
        days = shown_days(hist, api.now())
        body = fetch_extras(api, STATE, date.fromisoformat(days[-1]["date"]))
        save_tokens(api)

    save_history(hist, today)
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    split_nights(days, body)
    verdicts(days)
    app = build_app(days, now)
    app["body"], app["states"] = body, states(body, app["date"], days, datetime.now(KYIV))
    app["extra"]["vo2"] = app["extra"].get("vo2") or body.get("vo2")  # measured only on some days
    app["extra"]["vo2_at"] = body.get("vo2_at")
    from .advice import advice
    from .chat import chat
    from .evening import evening
    from .week import weeks
    app["plan"] = plan(app, days)
    app["ai"] = advice(app, days)  # rules, not the AI: see advice.py
    app["evening"] = evening(app, days, datetime.now(KYIV))
    app["weeks"] = weeks(app, days, STATE, datetime.now(KYIV))
    app["chat"] = chat(app, days)  # holds the Groq key: goes only into the encrypted data.enc
    app["days"], app["cal"] = day_index(days), calendar(days)
    past = {"updated": now, "days": past_views(days, body)}
    SITE.mkdir(exist_ok=True)
    (SITE / "past.enc").write_text(crypto.seal(crypto.data_key(), json.dumps(past, ensure_ascii=False).encode()))
    payload = json.dumps(app, ensure_ascii=False).encode()
    (SITE / "data.enc").write_text(crypto.seal(crypto.data_key(), payload))
    if args.preview:
        LOCAL.mkdir(exist_ok=True)
        (LOCAL / "data.json").write_text(json.dumps(app, ensure_ascii=False, indent=1))
        (LOCAL / "past.json").write_text(json.dumps(past, ensure_ascii=False, indent=1))
    t = app["today"]
    print(f"OK {app['date']}: recovery={t['recovery']} sleep={t['sleep_score']} hrv={t['hrv']} days={len(hist)}")


if __name__ == "__main__":
    main()
