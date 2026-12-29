"""Tonight's plan: when to go to bed and until when coffee is fine.

Needs only the nights already slept, so it stays the same all day. The app
repeats the last step itself (see planFor in index.html) when she picks another
wake-up time, so keep bedtime() and planFor the same.

Times are minutes from midnight of the day shown; after midnight they go past
1440 (02:00 = 1560).
"""
from statistics import median

NIGHTS = 7
MIN_NIGHTS = 3
FALL_ASLEEP = 15  # the band records when she fell asleep, not when she lay down
EARLIER = 30  # after a short night or a low recovery
GOOD_RECOVERY = 67
COFFEE = 9 * 60  # a 2023 review puts one cup at 8.8 hours before bed
BASE_NEED = 480


def clock(m) -> str:
    m = round(m) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def minute(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def asleep_at(day) -> int | None:
    """None also when the band has probably missed the beginning of the night."""
    s = day["sleep"]
    b = minute(s["split"]["from"]) if s.get("split") else None if s.get("quiet") else s.get("bed_min")
    return None if b is None else b + 1440 if b < 720 else b


def _woke_at(day) -> int | None:
    try:
        h, m = day["sleep"]["end"].split(":")
        return int(h) * 60 + int(m)
    except (KeyError, AttributeError, ValueError):
        return None


def _r15(m) -> int:
    return round(m / 15) * 15


def bedtime(p: dict, wake: int) -> int:
    """Lie down at the usual time (earlier after a bad night), or sooner if the wake-up time demands it."""
    enough = wake + 1440 - p["need"] - p["awake"]
    return int((min(p["asleep"] - p["early"], enough) - FALL_ASLEEP) // 15 * 15)


def plan(app: dict, days: list[dict]) -> dict | None:
    nights = [d for d in days[-NIGHTS:] if d["sleep"].get("total") and asleep_at(d) is not None and _woke_at(d) is not None]
    if len(nights) < MIN_NIGHTS:
        return None
    last, x = days[-1], days[-1].get("sleep_x") or {}
    base = next((b for b in ((d.get("sleep_x") or {}).get("need_base") for d in reversed(days)) if b), BASE_NEED)
    slept = lambda d: d["sleep"]["total"] + ((d.get("sleep_x") or {}).get("nap") or 0) + ((d["sleep"].get("split") or {}).get("min") or 0)
    rec = app["today"].get("recovery")
    why = None
    if last["sleep"].get("total"):
        why = "short" if x.get("need") and slept(last) < x["need"] and not last["sleep"].get("quiet") else "rec" if rec is not None and rec < GOOD_RECOVERY else None
    p = {
        "need": int(x.get("need_next") or base), "base": int(base),
        "awake": round(median(d["sleep"].get("awake") or 0 for d in nights)),
        "asleep": _r15(median(asleep_at(d) for d in nights)), "wake": _r15(median(_woke_at(d) for d in nights)),
        "early": EARLIER if why else 0, "why": why,
        "nights": [{"d": d["date"], "m": slept(d)} for d in nights],
        "debt": max(0, round(sum(base - slept(d) for d in nights))),
    }
    p["bed"] = bedtime(p, p["wake"])
    p["coffee"] = p["bed"] - COFFEE
    return p
