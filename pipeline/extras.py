"""Garmin sections that are not tied to one day: health status, cycle calendar,
training load, habits, water, weight, records and badges.

Every section is fetched and parsed on its own. If one fails, the last good copy
from state/extras.enc is used, so a Garmin hiccup never empties the screen.
"""
import json
import re
import time
from datetime import date, timedelta

from . import crypto, states
from .model import MONTHS_SHORT, fnum, g, num

HEALTH = (("HRV", "HRV", "мс", "hrv"), ("HR", "Пульс уві сні", "уд/хв", "rhr"),
          ("RESPIRATION", "Дихання", "вд/хв", "resp"), ("SKIN_TEMP_C", "Температура шкіри", "°C", "temp"),
          ("SPO2", "Кисень у крові", "%", "spo2"))
# every mark of Garmin's "Lifestyle logging"; site/index.html knows them by these Ukrainian names
HABITS = {
    "Alcohol": "Алкоголь", "Caffeine": "Кофеїн", "Morning Caffeine": "Кава зранку", "Late Caffeine": "Пізня кава",
    "Healthy Meals": "Здорова їжа", "Heavy Meals": "Важка їжа", "Late Meals": "Пізня їжа", "Intermittent Fasting": "Інтервальне голодування",
    "Light Exercise": "Легке тренування", "Moderate Exercise": "Помірне тренування", "Vigorous Exercise": "Інтенсивне тренування",
    "Light Exercise Before Bed": "Легке тренування перед сном", "Moderate Exercise Before Bed": "Помірне тренування перед сном",
    "Vigorous Exercise Before Bed": "Інтенсивне тренування перед сном",
    "Cold Showers/Baths": "Холодний душ", "Journaling": "Записи в щоденник", "Sauna/Steam Room": "Сауна", "Stretching": "Розтяжка",
    "Sunlight": "Сонячне світло", "Meditation": "Медитація",
    "Acupuncture": "Голковколювання", "Chiropractor": "Хіропрактик", "Compression Therapy": "Компресійна терапія", "Cupping": "Масаж банками",
    "Light Therapy": "Світлотерапія", "Massage Therapy": "Масаж", "Physical Therapy": "Фізіотерапія",
    "CPAP Machine": "Апарат CPAP", "Ear Plugs/Headphones": "Беруші чи навушники", "Eye Mask": "Маска для очей",
    "Humidifier Use": "Зволожувач повітря", "Nasal Strips": "Пластир для носа", "Oversleeping": "Задовгий сон", "Pet in Bedroom": "Тварина в спальні",
    "Reading in Bed": "Книжка перед сном", "Screens Before Bed": "Екрани перед сном", "Shared Bed": "Спільне ліжко", "Sleep Sounds": "Звуки для сну",
    "Allergy Symptoms": "Алергія", "Breastfeeding": "Грудне годування", "Caregiving": "Догляд за близькими", "High Altitude": "Високо в горах",
    "Illness": "Хвороба", "Infant at Home": "Немовля вдома", "Injured": "Травма", "Migraines": "Мігрень", "Period Day": "День місячних",
    "Travel": "Подорож", "Traveling/Vacation": "Подорож",
}
BALANCE_NOTE = {
    "AEROBIC_HIGH_SHORTAGE": "Бракує інтенсивного кардіо: додай швидку ходьбу вгору, біг або інтервали.",
    "AEROBIC_LOW_SHORTAGE": "Бракує легкого кардіо: додай спокійні довгі прогулянки.",
    "ANAEROBIC_SHORTAGE": "Бракує коротких дуже інтенсивних навантажень.",
    "AEROBIC_HIGH_FOCUS": "Зараз переважає інтенсивне кардіо.", "AEROBIC_LOW_FOCUS": "Зараз переважає легке кардіо.",
    "ANAEROBIC_FOCUS": "Зараз переважають короткі дуже інтенсивні навантаження.",
    "BALANCED": "Навантаження добре збалансоване.", "WELL_BALANCED": "Навантаження добре збалансоване.",
}
ACWR = {"OPTIMAL": ["Оптимальне", "good"], "LOW": ["Низьке", "sleep"], "HIGH": ["Високе", "warn"], "VERY_HIGH": ["Дуже високе", "warn"]}
RECORDS = {12: ("Найбільше кроків за день", "steps"), 13: ("Найбільше кроків за тиждень", "steps"),
           14: ("Найбільше кроків за місяць", "steps"), 15: ("Найдовша серія з виконаною ціллю", "days"),
           16: ("Поточна серія з виконаною ціллю", "days"), 1: ("1 км", "time"), 3: ("5 км", "time"),
           4: ("10 км", "time"), 7: ("Найдовша пробіжка", "dist"), 8: ("Найдовша велопоїздка", "dist")}
BADGES = {
    "activity_log_5days": "5 днів тренувань поспіль", "activity_log_2days": "2 дні тренувань поспіль",
    "breath": "Дихальні вправи", "wellness_intense_weekly_goal": "Тижнева ціль інтенсивності",
    "activity_temperature_under32f": "Тренування на морозі", "wellness_intense_100": "100 хвилин інтенсивності",
    "activity_1log_more_1day": "Два тренування за день", "activity_1log": "Перше тренування",
    "wellness_sleep_8hr": "8 годин сну", "fitness_set_pr": "Особистий рекорд", "social_add_profile_photo": "Фото профілю",
    "strengh": "Силові тренування", "strength": "Силові тренування", "sleep_above_75_score_7_days": "7 ночей з оцінкою сну від 75",
    "sleep_30_days": "Сон із браслетом 30 днів", "steps_3day_goal": "Ціль кроків 3 дні поспіль",
    "steps_7day_goal": "Ціль кроків 7 днів поспіль", "steps_30day_goal": "Ціль кроків 30 днів поспіль",
    "steps_60day_goal": "Ціль кроків 60 днів поспіль", "walk_1_mile_30_days": "1,6 км пішки 30 днів поспіль",
    "walk": "Прогулянки", "activity_30_minutes_30_days": "30 хвилин руху 30 днів поспіль", "nutrition_day_log_weight": "Запис ваги",
    "Beat Yesterday": "Краще, ніж учора",
}


def _short(d):
    d = date.fromisoformat(str(d)[:10])
    return f"{d.day} {MONTHS_SHORT[d.month - 1]}"


def _badge_name(b):
    k = b.get("badgeKey") or ""
    name = b.get("badgeName") or k
    intense = re.fullmatch(r"Intense (\d+)", name)  # Garmin's own wording for the weekly minutes
    return BADGES.get(k) or BADGES.get(name) or (f"{intense[1]} хвилин інтенсивності" if intense else None) or BADGES.get(k.split("_")[0]) or name


def p_health(raw):
    """Garmin's Health Status: nightly values against her own normal range."""
    days = sorted((d for d in raw or [] if d.get("calendarDate")), key=lambda d: d["calendarDate"])
    if not days:
        return None
    rows = []
    for typ, name, unit, info in HEALTH:
        series = [next((fnum(m.get("value")) for m in d.get("metrics") or [] if m.get("type") == typ), None) for d in days][-14:]
        m = next((m for m in days[-1].get("metrics") or [] if m.get("type") == typ), {})
        if all(v is None for v in series):
            continue
        lo, hi = fnum(m.get("baselineLowerLimit")), fnum(m.get("baselineUpperLimit"))
        rows.append({"key": info, "name": name, "unit": unit, "value": fnum(m.get("value")), "series": series,
                     "range": [lo, hi] if lo is not None and hi is not None and hi > lo else None})
    return {"date": days[-1]["calendarDate"], "learning": not any(r["range"] for r in rows),
            "outliers": days[-1].get("outliersCount") or 0, "rows": rows}


def p_cycle(raw):
    out = []
    for c in (raw or {}).get("cycleSummaries") or []:
        if c.get("startDate"):
            out.append({"start": c["startDate"], "period": int(c.get("periodLength") or 5),
                        "f_start": int(c.get("fertileWindowStart") or 0), "f_len": int(c.get("lengthOfFertileWindow") or 0),
                        "predicted": bool(c.get("predictedCycle"))})
    return sorted(out, key=lambda c: c["start"]) or None


def p_load(status, balance):
    st = next(iter((g(status, "latestTrainingStatusData") or {}).values()), {}) or {}
    a = st.get("acuteTrainingLoadDTO") or {}
    b = next(iter((g(balance, "metricsTrainingLoadBalanceDTOMap") or {}).values()), {}) or {}
    bars = [{"name": n, "v": round(fnum(b.get(k)) or 0), "lo": round(fnum(b.get(k + "TargetMin")) or 0), "hi": round(fnum(b.get(k + "TargetMax")) or 0)}
            for n, k in (("Легке кардіо", "monthlyLoadAerobicLow"), ("Інтенсивне кардіо", "monthlyLoadAerobicHigh"), ("Анаеробне", "monthlyLoadAnaerobic"))
            if b.get(k) is not None]
    acute = fnum(a.get("dailyTrainingLoadAcute"))  # 0 is a real value: no training lately
    if acute is None and not bars:
        return None
    word = ACWR.get(str(a.get("acwrStatus") or "").upper())
    return {"acute": acute, "lo": num(a.get("minTrainingLoadChronic")), "hi": num(a.get("maxTrainingLoadChronic")),
            "word": word, "bars": bars, "note": BALANCE_NOTE.get(b.get("trainingBalanceFeedbackPhrase"))}


def habit_log(old, raws):
    """Every habit marked in Garmin Connect, by date, so the app can compare weeks of them."""
    log = dict(old or {})
    for d, raw in raws.items():
        marks = {HABITS.get(r.get("name"), r.get("name")): r["logStatus"] == "YES" for r in (raw or {}).get("dailyLogsReport") or []
                 if r.get("name") and r.get("logStatus") in ("YES", "NO")}
        log.pop(d, None)
        if marks:
            log[d] = marks
    return {d: log[d] for d in sorted(log)[-90:]}


def p_habits(raw):
    """Names of the marks switched on in Garmin Connect today, so the journal shows the same ones."""
    return [HABITS.get(r["name"], r["name"]) for r in (raw or {}).get("dailyLogsReport") or [] if r.get("name")] or None


def p_water(raw):
    goal = num((raw or {}).get("goalInML"))
    if not goal:
        return None
    return {"date": raw.get("calendarDate"), "ml": round(fnum(raw.get("valueInML")) or 0), "goal": round(goal),
            "sweat": round(fnum(raw.get("sweatLossInML")) or 0)}


def p_weight(raw):
    pts = [{"date": s["summaryDate"], "kg": round(s["latestWeight"]["weight"] / 1000, 1), "bmi": fnum(s["latestWeight"].get("bmi"))}
           for s in (raw or {}).get("dailyWeightSummaries") or [] if g(s, "latestWeight", "weight")]
    return sorted(pts, key=lambda p: p["date"]) or None


def p_records(raw):
    out = []
    for r in raw or []:
        name, kind = RECORDS.get(r.get("typeId"), (None, None))
        v = num(r.get("value"))
        if name and v:
            out.append({"name": name, "kind": kind, "v": v, "day": _short(r["prStartTimeLocalFormatted"]) if r.get("prStartTimeLocalFormatted") else None})
    return out or None


def p_badges(earned, progress):
    e = sorted(earned or [], key=lambda b: b.get("badgeEarnedDate") or "", reverse=True)
    nxt, seen = [], set()
    ratio = lambda b: (b.get("badgeProgressValue") or 0) / (b.get("badgeTargetValue") or 1)
    for b in sorted(progress or [], key=ratio, reverse=True):
        series = "_".join(w for w in (b.get("badgeKey") or "").split("_") if not any(c.isdigit() for c in w)).replace("strengh", "strength")
        if b.get("badgeTargetValue") and series not in seen:
            seen.add(series)
            nxt.append({"name": _badge_name(b), "v": round(b.get("badgeProgressValue") or 0), "of": round(b["badgeTargetValue"])})
    if not e and not nxt:
        return None
    return {"n": len(e), "earned": [{"name": _badge_name(b), "day": _short(b["badgeEarnedDate"])} for b in e if b.get("badgeEarnedDate")][:12], "next": nxt[:4]}


def p_zones(raw):
    z = next((x for x in raw or [] if x.get("sport") == "DEFAULT"), (raw or [None])[0])
    if not z or not z.get("zone1Floor"):
        return None
    return {"floors": [z.get(f"zone{i}Floor") for i in range(1, 6)], "max": z.get("maxHeartRateUsed")}


def fetch_extras(api, state_dir, today=None) -> dict:
    f = state_dir / "extras.enc"
    try:
        out = json.loads(crypto.open_(crypto.state_key(), f.read_text())) if f.exists() else {}
    except Exception:
        out = {}
    today = today or api.today()
    iso = lambda n: (today + timedelta(days=n)).isoformat()
    t = iso(0)

    def call(method, *args):
        time.sleep(0.25)
        return getattr(api, method)(*args)

    memo = {}

    def status():  # one call holds training status, load balance and the latest VO2 max
        if "s" not in memo:
            memo["s"] = call("get_training_status", t)
        return memo["s"]

    def lifestyle():
        if "l" not in memo:
            memo["l"] = {iso(-n): call("get_lifestyle_logging_data", iso(-n)) for n in range(7 if out.get("habit_log") else 14)}
        return memo["l"]

    def health():
        if "h" not in memo:
            memo["h"] = call("get_health_status_range", iso(-states.SPAN), t)
        return memo["h"]

    sections = {
        "health": lambda: p_health(health()),
        "cycle": lambda: p_cycle(call("get_menstrual_calendar_data", iso(-31), iso(60))),
        "load": lambda: p_load(g(status(), "mostRecentTrainingStatus"), g(status(), "mostRecentTrainingLoadBalance")),
        "vo2": lambda: num(g(status(), "mostRecentVO2Max", "generic", "vo2MaxPreciseValue")),
        "vo2_at": lambda: g(status(), "mostRecentVO2Max", "generic", "calendarDate"),
        "habits": lambda: p_habits(lifestyle()[t]),
        "habit_log": lambda: habit_log(out.get("habit_log"), lifestyle()),
        "water": lambda: p_water(call("get_hydration_data", t)),
        "weight": lambda: p_weight(call("get_weigh_ins", iso(-180), t)),
        "records": lambda: p_records(call("get_personal_record")),
        "badges": lambda: p_badges(call("get_earned_badges"), call("get_in_progress_badges")),
        "zones": lambda: p_zones(call("get_heart_rate_zones")),
        **states.sections(call, out, iso, health),
    }
    for key, fn in sections.items():
        try:
            val = fn()
            if val is not None or key not in out:
                out[key] = val
        except Exception as e:
            print(f"  extras {key}: {type(e).__name__}")
    if (out.get("water") or {}).get("date") not in (None, t):
        out["water"] = None  # yesterday's water must not look like today's
    f.write_text(crypto.seal(crypto.state_key(), json.dumps(out, ensure_ascii=False).encode()))
    return out


def load_extras(state_dir) -> dict:
    f = state_dir / "extras.enc"
    try:
        return json.loads(crypto.open_(crypto.state_key(), f.read_text())) if f.exists() else {}
    except Exception:
        return {}
