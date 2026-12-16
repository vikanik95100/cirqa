"""Weekly summary: Monday to Sunday against the week before.

Written once per week, on Sunday after the evening summary's hour or by the
first run later that has Sunday evening's data. Kept (encrypted) in
state/week.enc as {monday: week}. The numbers, the comparison and the topic of
the advice are chosen here; the model only puts them into words.
"""
import json
import os
from datetime import date, datetime, timedelta
from statistics import mean

from . import crypto
from .ai import _call_claude, _call_groq, _clean
from .evening import FROM, KYIV, SYNCED_AFTER, _hm, synced_at
from .model import MONTHS, plural
from .plan import asleep_at as _bed, clock as _clock

KEEP = 26
SHOW = 12
MIN_NIGHTS = 4  # fewer nights than this say nothing about a week
DAY_ON = ["у понеділок", "у вівторок", "у середу", "у четвер", "у пʼятницю", "у суботу", "у неділю"]

SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "summary": {"type": "string"},
        "focus": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"title": {"type": "string"}, "text": {"type": "string"}},
                "required": ["title", "text"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["headline", "summary", "focus"],
    "additionalProperties": False,
}

SYSTEM = """Ти пишеш короткий підсумок тижня для жінки, яка носить браслет Garmin. Вона не лікар і не спортсменка. \
Пиши тільки українською (жодних російських чи англійських слів), просто й тепло, як розумна подруга. \
Звертайся на «ти» в жіночому роді («ти спала», «ти пройшла»), ніколи на «ви».

Що потрібно:
- headline: одна фраза про те, яким був тиждень (до 50 символів).
- summary: 2–3 короткі речення: що цього тижня було добре і що просіло. Назви 2–3 найважливіші цифри, не всі підряд.
- focus: рівно 1 порада на наступний тиждень. Короткий заголовок і 1–2 речення: що саме робити і чому, з її цифрами.

Правила:
- Усі числа й порівняння вже пораховані: бери їх дослівно, нічого не рахуй і не порівнюй сама.
- Порада має бути саме про те, що в полі «на чому зосередитися». Інших порад не давай.
- Якщо порівняння з минулим тижнем немає, не пиши, що щось зросло чи впало.
- Вона лягає пізно, і це її звичний режим: не радь лягати о 22–23 і не соромь за пізній сон.
- Стрес, відновлення й оцінка сну вимірюються в балах від 0 до 100, не у відсотках. Це стрес тіла за пульсом, а не настрій.
- Не вигадуй причин і подій, яких немає в даних. Ніяких діагнозів, ліків і добавок. Без вигуків."""


# key, name in the app, how to read it from a day, unit, which direction is good, smallest change worth showing
METRICS = (
    ("rec", "Відновлення", lambda d: d.get("recovery"), "", 1, 3),
    ("sleep", "Сон за ніч", lambda d: d["sleep"].get("total"), "min", 1, 10),
    ("score", "Оцінка сну", lambda d: d["sleep"].get("score"), "", 1, 3),
    ("hrv", "HRV", lambda d: d.get("hrv"), " мс", 1, 2),
    ("rhr", "Пульс у спокої", lambda d: d.get("rhr"), " уд/хв", -1, 2),
    ("stress", "Стрес", lambda d: d.get("stress"), "", -1, 3),
    ("steps", "Кроки за день", lambda d: d.get("steps"), "n", 1, 300),
)


def _fmt(v, unit):
    return _hm(v) if unit == "min" else f"{v:,}".replace(",", " ") if unit == "n" else f"{v}{unit}"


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
    acts = [a for d in w for a in d.get("acts") or []]
    end = monday + timedelta(days=6)
    label = f"{monday.day}–{end.day} {MONTHS[end.month - 1]}" if monday.month == end.month else f"{monday.day} {MONTHS[monday.month - 1]} – {end.day} {MONTHS[end.month - 1]}"
    return {
        "from": monday.isoformat(), "to": end.isoformat(), "label": label, "nights": _nights(w), "compare": compare, "rows": rows,
        "best": pick(ranked[-1]) if len(ranked) > 1 else None, "hard": pick(ranked[0]) if len(ranked) > 1 else None,
        "bed": {"avg": _clock(mean(beds)), "from": _clock(min(beds)), "to": _clock(max(beds)), "spread": round(max(beds) - min(beds))} if beds else None,
        "acts": {"n": len(acts), "min": sum(a["min"] for a in acts)},
        "need": _avg(w, lambda d: (d.get("sleep_x") or {}).get("need")), "goal": _avg(w, lambda d: d.get("step_goal")),
    }


def _focus(n: dict) -> str:
    """The one thing worth changing next week, from the clearest weak spot."""
    need, goal = n.get("need"), n.get("goal")
    raw = {r["k"]: r for r in n["rows"]}
    sleep, steps, bed = raw.get("sleep", {}).get("raw"), raw.get("steps", {}).get("raw"), n.get("bed")
    if bed:  # a rounder time reads better in advice
        h, m = map(int, bed["avg"].split(":"))
        bed = {**bed, "avg": _clock(round((h * 60 + m) / 15) * 15)}
    if sleep and need and need - sleep >= 30:
        return f"більше сну: за ніч у середньому бракувало {_hm(need - sleep)}, лягати на 20–30 хвилин раніше за звичний час {bed['avg'] if bed else ''}".strip()
    if bed and bed["spread"] >= 90:
        return (f"рівніший режим: цього тижня час засинання був від {bed['from']} до {bed['to']}. "
                f"Засинати щодня приблизно в один час, близько {bed['avg']}, плюс-мінус 30 хвилин")
    if raw.get("stress", {}).get("t") == "warn":
        return "менше напруги: стрес тіла вищий, ніж минулого тижня. Щодня одна коротка пауза на 5–10 хвилин: повільне дихання або спокійна прогулянка"
    if steps and goal and steps < goal:
        return f"трохи більше руху: у середньому {_fmt(steps, 'n')} кроків на день за цілі {_fmt(int(goal), 'n')}. Додати одну прогулянку на 10–15 хвилин щодня"
    return "зберегти цей ритм: сон, режим і рух у нормі, нічого різко не міняти"


def facts(n: dict) -> dict:
    out = {"тиждень": n["label"]}
    for r in n["rows"]:
        cmp = "" if "p" not in r else f", минулого тижня {r['p']}, " + {"good": "стало краще", "warn": "стало гірше", "": "майже без змін"}[r["t"]]
        out[f"{r['n']}, середнє"] = r["v"] + cmp
    if not n["compare"]:
        out["порівняння з минулим тижнем"] = "немає, бо за минулий тиждень замало даних"
    if n["best"]:
        out["найвище відновлення"] = f"{n['best']['on']}, {n['best']['r']}"
        out["найнижче відновлення"] = f"{n['hard']['on']}, {n['hard']['r']}"
    if n["bed"]:
        out["час засинання"] = f"у середньому {n['bed']['avg']}, найраніше {n['bed']['from']}, найпізніше {n['bed']['to']}"
    k = n["acts"]["n"]
    out["тренування"] = f"{k} {plural(k, 'тренування', 'тренування', 'тренувань')}, разом {_hm(n['acts']['min'])}" if k else "не було"
    out["на чому зосередитися"] = _focus(n)
    return out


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
    """Newest first. A week whose text could not be written still shows its numbers."""
    saved, now = load_weeks(state_dir), now.astimezone(KYIV)
    monday = target(date.fromisoformat(app["date"]), now)
    key, sunday, at = monday.isoformat(), monday + timedelta(days=6), synced_at(app)
    if key not in saved and at and at >= datetime(sunday.year, sunday.month, sunday.day, SYNCED_AFTER, tzinfo=KYIV):
        n = numbers(days, monday)
        if n:
            text = write(n)
            saved[key] = {**n, "text": text}
            if text:
                keep = {k: v for k, v in sorted(saved.items())[-KEEP:] if v.get("text")}
                state_dir.mkdir(exist_ok=True)
                (state_dir / "week.enc").write_text(crypto.seal(crypto.state_key(), json.dumps(keep, ensure_ascii=False).encode()))
    return [saved[k] for k in sorted(saved, reverse=True)[:SHOW]]


def write(n: dict) -> dict | None:
    data = facts(n)
    if os.environ.get("ANTHROPIC_API_KEY"):
        result, note = _call_claude(data, SYSTEM, SCHEMA)
    elif os.environ.get("GROQ_API_KEY"):
        result, note = _call_groq(data, SYSTEM, SCHEMA)
    else:
        return None
    print(f"Week: {note}")
    result = _clean(result) if result else None
    return {"headline": result["headline"], "summary": result["summary"], "focus": result["focus"][:1], "by": result["by"]} if result else None
