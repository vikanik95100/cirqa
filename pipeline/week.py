"""Weekly summary: Monday to Sunday against the week before.

Appears on Sunday after the evening summary's hour, or with the first run later
that has Sunday evening's data. The words are written here by rules (see
advice.py for the reason) and made again by every run; only the numbers are kept
(encrypted) in state/week.enc as {monday: week}, because the daily history is
shorter than the list of weeks.
"""
import json
from datetime import date, datetime, timedelta
from statistics import mean, median

from . import crypto
from .evening import FROM, KYIV, SYNCED_AFTER, synced_at
from .model import DAY_ON, MONTHS, hm, plural, whole
from .plan import asleep_at as _bed, clock as _clock

KEEP = 26
SHOW = 12
MIN_NIGHTS = 4  # fewer nights than this say nothing about a week
A_DAY = ("важкий понеділок", "важкий вівторок", "важка середа", "важкий четвер", "важка пʼятниця", "важка субота", "важка неділя")
# what a change against the week before is called: (when higher, when lower)
CHANGE = {"rec": ("відновлення вище", "відновлення нижче"), "sleep": ("сон довший", "сон коротший"), "stress": ("стрес вищий", "стрес нижчий"),
          "steps": ("кроків більше", "кроків менше"), "hrv": ("HRV вищий", "HRV нижчий"), "score": ("оцінка сну вища", "оцінка сну нижча"),
          "rhr": ("пульс у спокої вищий", "пульс у спокої нижчий")}


# key, name in the app, how to read it from a day, unit, which direction is good, smallest change worth showing
METRICS = (
    ("rec", "Відновлення", lambda d: d.get("recovery"), "", 1, 3),
    ("sleep", "Сон за ніч", lambda d: None if d["sleep"].get("quiet") else d["sleep"].get("total"), "min", 1, 10),
    ("score", "Оцінка сну", lambda d: None if d["sleep"].get("quiet") else d["sleep"].get("score"), "", 1, 3),
    ("hrv", "HRV", lambda d: d.get("hrv"), " мс", 1, 2),
    ("rhr", "Пульс у спокої", lambda d: d.get("rhr"), " уд/хв", -1, 2),
    ("stress", "Стрес", lambda d: d.get("stress"), "", -1, 3),
    ("steps", "Кроки за день", lambda d: d.get("steps"), "n", 1, 300),
)


def _fmt(v, unit):
    return hm(v) if unit == "min" else f"{v:,}".replace(",", " ") if unit == "n" else f"{v}{unit}"


def _avg(days, get):
    v = [x for x in map(get, days) if x is not None]
    return round(mean(v)) if v else None


def _nights(days):
    return sum(1 for d in days if d["sleep"].get("total"))


def numbers(days: list[dict], monday: date) -> dict | None:
    """Everything about one week that can be calculated. None when there is too little data."""
    def span(start):
        a, b = start.isoformat(), (start + timedelta(days=6)).isoformat()
        return [d for d in days if a <= d["date"] <= b]

    w, prev = span(monday), span(monday - timedelta(days=7))
    if _nights(w) < MIN_NIGHTS:
        return None
    compare = _nights(prev) >= MIN_NIGHTS
    rows = []
    for key, name, get, unit, sign, tol in METRICS:
        v, p = _avg(w, get), _avg(prev, get) if compare else None
        if v is None:
            continue
        r = {"k": key, "n": name, "v": _fmt(v, unit), "raw": v}
        if p is not None:
            diff = v - p
            r["p"] = _fmt(p, unit)
            r["t"] = "" if abs(diff) < tol else "good" if diff * sign > 0 else "warn"
            r["d"] = "без змін" if abs(diff) < tol else ("+" if diff > 0 else "−") + _fmt(abs(diff), "min" if unit == "min" else "n" if unit == "n" else "")
        rows.append(r)

    ranked = sorted((d for d in w if d.get("recovery") is not None), key=lambda d: d["recovery"])
    pick = lambda d: {"d": d["date"], "on": DAY_ON[date.fromisoformat(d["date"]).weekday()], "r": d["recovery"]}
    beds = [b for b in map(_bed, w) if b is not None]
    first = [d["recovery"] for d in ranked if date.fromisoformat(d["date"]).weekday() < 4]
    acts = [a for d in w for a in d.get("acts") or []]
    end = monday + timedelta(days=6)
    label = f"{monday.day}–{end.day} {MONTHS[end.month - 1]}" if monday.month == end.month else f"{monday.day} {MONTHS[monday.month - 1]} – {end.day} {MONTHS[end.month - 1]}"
    return {
        "from": monday.isoformat(), "to": end.isoformat(), "label": label, "nights": _nights(w), "compare": compare, "rows": rows,
        "best": pick(ranked[-1]) if len(ranked) > 1 else None, "hard": pick(ranked[0]) if len(ranked) > 1 else None,
        "bed": {"avg": _clock(mean(beds)), "from": _clock(min(beds)), "to": _clock(max(beds)), "mid": _clock(round(median(beds) / 15) * 15), "spread": round(max(beds) - min(beds))} if beds else None,
        "low": sorted(date.fromisoformat(d["date"]).weekday() for d in ranked if d["recovery"] < 34), "first": round(mean(first)) if first else None,
        "acts": {"n": len(acts), "min": sum(a["min"] for a in acts)},
        "need": _avg(w, lambda d: (d.get("sleep_x") or {}).get("need")), "goal": _avg(w, lambda d: d.get("step_goal")),
    }


def _headline(n: dict, raw: dict) -> str:
    low, rec = n.get("low") or [], raw.get("rec", {}).get("raw")
    if rec is None:
        return "Твій тиждень у цифрах"
    if low:
        what = (A_DAY[low[0]] if len(low) == 1 else "важкі вихідні" if low == [5, 6] else "важкий початок" if low[-1] <= 2 else
                "важкий кінець" if low[0] >= 3 else "кілька важких днів")
        if low[0] >= 4 and (n.get("first") or 0) >= 67:
            return f"Сильний початок, {what}"
        return f"Добрий тиждень, але {what}" if rec >= 67 else f"Нелегкий тиждень: {what}"
    was = raw["rec"].get("p")
    if was and abs(rec - int(was)) >= 8:
        return "Сил більше, ніж минулого тижня" if rec > int(was) else "Сил менше, ніж минулого тижня"
    return "Сильний тиждень" if rec >= 75 else "Добрий тиждень" if rec >= 67 else "Рівний тиждень" if rec >= 50 else "Тиждень, коли сил було мало"


def _summary(n: dict, raw: dict) -> str:
    out, b, h = [], n.get("best"), n.get("hard")
    if b and h and b["r"] - h["r"] >= 15:
        out.append(f"Тіло найкраще відпочило {b['on']} (відновлення {b['r']}), а найважче йому було {h['on']} ({h['r']}).")
    elif b and "rec" in raw:
        out.append(f"Відновлення трималося рівно, у середньому {raw['rec']['raw']}.")
    if n["compare"]:
        said = {t: [CHANGE[k][raw[k]["d"].startswith("−")] for k in CHANGE if raw.get(k, {}).get("t") == t] for t in ("good", "warn")}
        if said["good"]:
            out.append(f"Краще, ніж минулого тижня: {', '.join(said['good'])}.")
        if said["warn"]:
            out.append(f"{'Гірше' if said['good'] else 'Гірше, ніж минулого тижня'}: {', '.join(said['warn'])}.")
        if not said["good"] and not said["warn"]:
            out.append("Усе приблизно так само, як минулого тижня.")
    slept, need = raw.get("sleep", {}).get("raw"), n.get("need")
    if slept and need:
        gap = need - slept
        out.append(f"Ти спала в середньому {hm(slept)}, " + ("і цього вистачало." if gap < 15 else "і цього майже вистачало." if gap < 30 else f"а до потреби бракувало {hm(gap)}."))
    k = n["acts"]["n"]
    if k:
        out.append(f"{'Було' if k > 1 else 'Було одне'} {str(k) + ' ' if k > 1 else ''}{plural(k, 'тренування', 'тренування', 'тренувань')}, {'разом ' if k > 1 else ''}{hm(n['acts']['min'])}.")
    return " ".join(out)


def _focus(n: dict, raw: dict) -> dict:
    """The one thing worth changing next week, from the clearest weak spot."""
    need, goal, bed = n.get("need"), n.get("goal"), n.get("bed")
    slept, steps = raw.get("sleep", {}).get("raw"), raw.get("steps", {}).get("raw")
    if slept and need and need - slept >= 30:
        return {"title": "Більше сну", "text": f"За ніч у середньому бракувало {hm(need - slept)}. Спробуй лягати на 20–30 хвилин раніше, ніж зазвичай."}
    if bed and bed["spread"] >= 90:
        return {"title": "Рівніший режим", "text": f"Цього тижня ти засинала від {bed['from']} до {bed['to']}. Спробуй щодня засинати приблизно о {bed.get('mid') or bed['avg']}, "
                                                   "плюс-мінус пів години: рівніший графік помітно покращує сон."}
    if raw.get("stress", {}).get("t") == "warn":
        return {"title": "Щоденна пауза", "text": "Стрес тіла був вищий, ніж минулого тижня. Раз на день зупинися на 5–10 хвилин: повільне дихання або спокійна прогулянка."}
    if steps and goal and steps < goal:
        return {"title": "Трохи більше руху", "text": f"У середньому виходило {_fmt(steps, 'n')} кроків на день, а ціль — {_fmt(int(goal), 'n')}. Додай щодня одну прогулянку на 10–15 хвилин."}
    return {"title": "Так тримати", "text": "Сон, режим і рух у нормі, нічого міняти не треба."}


def words(n: dict) -> dict:
    raw = {r["k"]: r for r in n["rows"]}
    return whole({"headline": _headline(n, raw), "summary": _summary(n, raw), "focus": [_focus(n, raw)]})


def load_weeks(state_dir) -> dict:
    try:
        return json.loads(crypto.open_(crypto.state_key(), (state_dir / "week.enc").read_text()))
    except Exception:
        return {}


def target(shown: date, now: datetime) -> date:
    """Monday of the newest week that is over (or is ending tonight)."""
    monday = shown - timedelta(days=shown.weekday())
    tonight = shown.weekday() == 6 and (now.date() > shown or now.hour >= FROM)
    return monday if tonight else monday - timedelta(days=7)


def weeks(app: dict, days: list[dict], state_dir, now: datetime) -> list[dict]:
    """Newest first."""
    before, now = load_weeks(state_dir), now.astimezone(KYIV)
    saved = {k: {x: v for x, v in w.items() if x != "text"} for k, w in before.items()}
    monday = target(date.fromisoformat(app["date"]), now)
    sunday, at = monday + timedelta(days=6), synced_at(app)
    if at and at >= datetime(sunday.year, sunday.month, sunday.day, SYNCED_AFTER, tzinfo=KYIV):
        saved.setdefault(monday.isoformat(), None)
    first = min(d["date"] for d in days)
    for k in list(saved):  # count again while both weeks are still in the history; older ones keep what was saved
        there = (date.fromisoformat(k) - timedelta(days=7)).isoformat() >= first
        n = numbers(days, date.fromisoformat(k)) if there or "low" not in (saved[k] or {}) else None
        if n:
            saved[k] = n
        elif not saved[k]:
            del saved[k]
    saved = dict(sorted(saved.items())[-KEEP:])
    if saved != before:
        state_dir.mkdir(exist_ok=True)
        (state_dir / "week.enc").write_text(crypto.seal(crypto.state_key(), json.dumps(saved, ensure_ascii=False).encode()))
    return [{**saved[k], "text": words(saved[k])} for k in sorted(saved, reverse=True)[:SHOW]]
