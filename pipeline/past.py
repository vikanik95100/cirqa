"""Views of earlier days, so the app can open any of the last 30 days.

Each view has the same shape as the live data for the Today, Sleep and
Movement screens, as they stood at the end of that day. They go to
site/past.enc, which the app downloads only when an earlier day is opened.
"""
import copy
from datetime import date

from .advice import Day, advice
from .evening import review
from .model import MONTHS_SHORT, build_app, strain, strain_word, worn
from .plan import plan
from .states import states

SHOW = 30


def day_index(days: list[dict]) -> list[dict]:
    """Small list for the day picker; build_app must have run first (it sets recovery)."""
    return [{"d": d["date"], "r": d.get("recovery"), "s": d["sleep"].get("score")} for d in days[-SHOW:] if worn(d)]


def calendar(days: list[dict]) -> list[dict]:
    """Numbers for the month card in Trends: recovery, sleep, stress, steps and the step goal of each worn day."""
    return [{"d": d["date"], "r": d.get("recovery"), "s": d["sleep"].get("score"), "st": d.get("stress"),
             "k": d.get("steps"), "g": d.get("step_goal")} for d in days if worn(d)]


def past_views(days: list[dict], body: dict | None = None) -> dict:
    out = {}
    start = max(0, len(days) - SHOW)
    for i in range(start, len(days) - 1):  # the last day is the live one
        if not worn(days[i]):
            continue
        sub = copy.deepcopy(days[:i + 1])
        day = sub[-1]
        a = build_app(sub, "", past=True)
        t, m, w = a["today"], a["more"], a["trends"]["7"]
        a["plan"], a["states"] = plan(a, sub), states(body, day["date"], sub)
        m["int_week"] = Day(a, sub, True).intensity_week()  # as of that day: Garmin gives the whole week
        text = advice(a, sub, past=True) if day["sleep"].get("total") and t.get("recovery") is not None else None
        evening = review(a, sub, past=True)
        t["strain"] = strain(day)  # that day's own load, not the day before it
        t["strain_word"] = strain_word(t["strain"])
        dd = date.fromisoformat(day["date"])
        m["acts"] = [x for x in m["acts"] if x["date"] == day["date"]]
        for x in m["acts"]:
            x["day"] = f"{dd.day} {MONTHS_SHORT[dd.month - 1]}"
        for k in ("tl_yday", "mix_yday", "smin_yday"):
            m[k] = None
        a["extra"]["yesterday"] = None
        if not day["sleep"].get("total"):
            t["tip"] = {"lead": "За цю ніч браслет даних не записав.", "advice": "", "chips": []}
        out[day["date"]] = {
            **{k: a[k] for k in ("date", "date_label", "night_label", "today", "extra", "more", "sleep", "states")},
            "week": {k: w[k] for k in ("labels", "steps", "steps_avg", "sleep_avg", "rhr_avg", "stress_avg")},
            "ai": text and {k: text[k] for k in ("headline", "summary", "focus")},
            "evening": evening,
        }
    return out
