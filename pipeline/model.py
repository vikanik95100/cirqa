"""Turn raw Garmin answers into the numbers the app shows.

normalize_day(raw)  -> one compact day record (what we keep in history)
build_app(days)     -> the JSON the iPhone app reads (today, sleep, trends)

Garmin dates a night by the morning you wake up, so the record for D holds
the sleep that ended on D, HRV for that night, and D's activity so far.
Every field is optional: the band or Garmin may not report some of them.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from statistics import mean, median

from .workout import activities

STAGE = {0: "D", 1: "L", 2: "R", 3: "W"}  # Garmin activityLevel -> deep/light/REM/awake
WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"]
MONTHS = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня",
          "серпня", "вересня", "жовтня", "листопада", "грудня"]
MONTHS_SHORT = ["січ", "лют", "бер", "кві", "тра", "чер", "лип", "сер", "вер", "жов", "лис", "гру"]


def g(d, *path, default=None):
    for p in path:
        if isinstance(d, dict):
            d = d.get(p)
        elif isinstance(d, list) and isinstance(p, int) and -len(d) <= p < len(d):
            d = d[p]
        else:
            return default
        if d is None:
            return default
    return d


def num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) and f > 0 else None
    except (TypeError, ValueError):
        return None


def mins(sec):
    s = num(sec)
    return round(s / 60) if s is not None else None


def hhmm_local(ms):
    s = num(ms)
    if s is None:
        return None
    # *TimestampLocal values are local wall-clock time encoded as epoch ms
    return datetime.fromtimestamp(s / 1000, tz=timezone.utc).strftime("%H:%M")


def parse_gmt(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "")[:19])
    except ValueError:
        return None


def find_key(d, pred, depth=0):
    """First value (depth-first) whose key matches pred; Garmin nests the same field differently per device."""
    if depth > 6:
        return None
    if isinstance(d, dict):
        for k, v in d.items():
            if pred(k) and not isinstance(v, (dict, list)) and v is not None:
                return v
        for v in d.values():
            r = find_key(v, pred, depth + 1)
            if r is not None:
                return r
    elif isinstance(d, list):
        for v in d:
            r = find_key(v, pred, depth + 1)
            if r is not None:
                return r
    return None


def fnum(v):
    """Like num() but keeps zero and negatives (temperature deviations)."""
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def skin_temp(raw):
    """Overnight skin temperature as deviation from the personal baseline, in °C."""
    src = raw.get("sleep") or {}
    v = find_key(src, lambda k: "skintemp" in k.lower() and "deviation" in k.lower() and k.lower().endswith("c"))
    if v is None:
        f = find_key(src, lambda k: "skintemp" in k.lower() and "deviation" in k.lower() and k.lower().endswith("f"))
        v = fnum(f) * 5 / 9 if fnum(f) is not None else None
    return round(fnum(v), 2) if fnum(v) is not None else None


PHASES = {"MENSTRUAL": "Менструація", "FOLLICULAR": "Фолікулярна фаза", "OVULATION": "Овуляція",
          "FERTILE": "Фертильне вікно", "LUTEAL": "Лютеїнова фаза", "PMS": "Передменструальна фаза"}


PHASE_NUM = {"1": "Менструація", "2": "Фолікулярна фаза", "3": "Фертильне вікно", "4": "Лютеїнова фаза"}


def cycle_info(raw):
    c = raw.get("cycle")
    if not c:
        return None
    day = find_key(c, lambda k: k.lower() in ("dayincycle", "cycleday", "currentcycleday", "dayofcycle"))
    phase = find_key(c, lambda k: k.lower() in ("currentphase", "phase", "currentphasetype", "phasetype"))
    to_next = find_key(c, lambda k: "daysuntilnextphase" in k.lower() or "daysleftinphase" in k.lower() or "remainingdaysinphase" in k.lower())
    length = find_key(c, lambda k: k.lower() in ("predictedcyclelength", "cyclelength", "averagecyclelength"))
    start = find_key(c, lambda k: k.lower() in ("startdate", "cyclestartdate", "periodstartdate"))
    if day is None and phase is None:
        return None
    ph = str(phase or "").upper()
    # Garmin sends the phase as a number: 1 period, 2 follicular, 3 fertile window, 4 luteal
    label = PHASE_NUM.get(ph) or next((v for k, v in PHASES.items() if k in ph), None)
    return {"day": int(fnum(day)) if fnum(day) else None, "phase": label or (str(phase).capitalize() if phase else None),
            "to_next": int(fnum(to_next)) if fnum(to_next) is not None else None,
            "length": int(fnum(length)) if fnum(length) else None, "start": str(start)[:10] if start else None}



# ---------------------------------------------------------------- day timelines & extras

SCHEMA = 3
READY_PARTS = (("sleepScore", "Сон минулої ночі"), ("sleepHistory", "Сон за останні дні"), ("recoveryTime", "Відновлення після тренувань"),
               ("hrv", "HRV"), ("acwr", "Навантаження"), ("stressHistory", "Стрес за останні дні"))
FIT_PARTS = (("vigorousMinutesAvg", "Інтенсивні хвилини на тиждень", "хв"), ("vigorousDaysAvg", "Інтенсивні дні на тиждень", "дн."),
             ("rhr", "Пульс у спокої", "уд/хв"), ("bmi", "ІМТ", ""))
SLOT_MS = 15 * 60 * 1000  # the app draws the day in 15-minute slots


def _day_start_ms(raw):
    for sec, key in (("stress", "startTimestampGMT"), ("heart_rates", "startTimestampGMT"), ("summary", "wellnessStartTimeGmt")):
        t = parse_gmt(g(raw, sec, key))
        if t:
            return int(t.timestamp() * 1000)
    return None


def _slots(points, start, how="last"):
    """[(ts_ms, value)] -> 96 values (None where nothing was measured)."""
    out = [None] * 96
    acc = [[] for _ in range(96)]
    for ts, v in points:
        if ts is None or v is None:
            continue
        i = int((ts - start) // SLOT_MS)
        if 0 <= i < 96:
            acc[i].append(v)
    for i, vs in enumerate(acc):
        if vs:
            out[i] = round(max(vs) if how == "max" else sum(vs) if how == "sum" else sum(vs) / len(vs))
    return out


def timeline(raw):
    start = _day_start_ms(raw)
    if not start:
        return None
    st = raw.get("stress") or {}
    stress = [(p[0], p[1]) for p in st.get("stressValuesArray") or [] if len(p) > 1 and isinstance(p[1], (int, float)) and p[1] >= 0]
    bb = [(p[0], p[2]) for p in st.get("bodyBatteryValuesArray") or [] if len(p) > 2 and isinstance(p[2], (int, float))]
    hr = [(p[0], p[1]) for p in g(raw, "heart_rates", "heartRateValues") or [] if len(p) > 1 and isinstance(p[1], (int, float))]
    steps = []
    for b in raw.get("steps_data") or []:
        t = parse_gmt(b.get("startGMT"))
        if t:
            steps.append((int(t.timestamp() * 1000), b.get("steps") or 0))
    tl = {"bb": _slots(bb, start), "st": _slots(stress, start), "hr": _slots(hr, start), "sp": _slots(steps, start, "sum")}
    return tl if any(any(v is not None for v in arr) for arr in tl.values()) else None


def _curve(points, n=48):
    """Downsample an overnight series to about n points."""
    vals = [v for v in points if v is not None]
    if not vals:
        return []
    step = max(1, len(vals) // n)
    return [round(sum(vals[i:i + step]) / len(vals[i:i + step])) for i in range(0, len(vals), step)]


QUAL = {"EXCELLENT": "Відмінно", "GOOD": "Добре", "FAIR": "Задовільно", "POOR": "Погано"}
SCORE_PARTS = (("totalDuration", "Тривалість"), ("deepPercentage", "Глибокий сон"), ("remPercentage", "REM"),
               ("lightPercentage", "Легкий сон"), ("awakeCount", "Пробудження"), ("restlessness", "Неспокій"),
               ("stress", "Стрес уві сні"))


def day_extras(raw):
    sl = raw.get("sleep") or {}
    dto = sl.get("dailySleepDTO") or {}
    summ = raw.get("summary") or {}
    scores = dto.get("sleepScores") or {}
    parts = []
    for key, name in SCORE_PARTS:
        q = g(scores, key, "qualifierKey")
        if q:
            parts.append({"name": name, "q": QUAL.get(q, q.capitalize()), "tone": {"EXCELLENT": "good", "GOOD": "good", "FAIR": "warn", "POOR": "bad"}.get(q, "")})
    fa = raw.get("fitnessage") or {}
    rd = raw.get("readiness")
    rd = rd[0] if isinstance(rd, list) and rd else rd if isinstance(rd, dict) else {}
    hrv_pts = [num(p.get("hrvValue")) for p in g(raw, "hrv", "hrvReadings") or []] or [num(p.get("value")) for p in sl.get("hrvData") or []]
    mix = {k: fnum(summ.get(f"{k}StressPercentage")) for k in ("rest", "low", "medium", "high")}
    return {
        "schema": SCHEMA,
        "tl": timeline(raw),
        "dist_km": round(summ["totalDistanceMeters"] / 1000, 2) if summ.get("totalDistanceMeters") else None,
        "active_min": round(((summ.get("activeSeconds") or 0) + (summ.get("highlyActiveSeconds") or 0)) / 60),
        "floors": num(summ.get("floorsAscended")),
        "int_week": num(g(raw, "intensity", "weeklyTotal")) or num(g(raw, "intensity", "weeklyModerate")),
        "int_goal": num(g(raw, "intensity", "weekGoal")) or num(summ.get("intensityMinutesGoal")) or 150,
        "stress_mix": mix if any(v is not None for v in mix.values()) else None,
        "stress_min": {k: round(summ[f"{k}StressDuration"] / 60) for k in ("rest", "low", "medium", "high")}
        if all(summ.get(f"{k}StressDuration") is not None for k in ("rest", "low", "medium", "high")) else None,
        "stress_max": num(summ.get("maxStressLevel")),
        "resp_wake": num(summ.get("avgWakingRespirationValue")),
        "fit_age": round(fnum(fa.get("fitnessAge")), 1) if fnum(fa.get("fitnessAge")) else None,
        "age": num(fa.get("chronologicalAge")),
        "fit_age_goal": round(fnum(fa.get("achievableFitnessAge")), 1) if fnum(fa.get("achievableFitnessAge")) else None,
        "g_ready": num(rd.get("score")), "g_ready_level": rd.get("level"),
        "g_ready_parts": [{"name": n, "pct": round(num(rd.get(k + "FactorPercent")))} for k, n in READY_PARTS
                          if num(rd.get(k + "FactorPercent")) and rd.get(k + "FactorFeedback") != "NONE"],
        "fit_parts": [{"name": n, "v": fnum(c.get("value")), "goal": fnum(c.get("targetValue")), "unit": u,
                       "age": round(fnum(c.get("potentialAge")), 1) if fnum(c.get("potentialAge")) else None}
                      for k, n, u in FIT_PARTS for c in [g(fa, "components", k) or {}] if c.get("value") is not None],
        "acts": activities(raw),
        "sleep_x": {
            "need": num(g(dto, "sleepNeed", "actual")), "parts": parts,
            "need_next": num(g(dto, "nextSleepNeed", "actual")), "need_base": num(g(dto, "nextSleepNeed", "baseline")),
            "restless": num(sl.get("restlessMomentsCount")), "stress": fnum(dto.get("avgSleepStress")),
            "bb_gain": fnum(sl.get("bodyBatteryChange")), "avg_hr": num(dto.get("avgHeartRate")),
            "awake_n": num(dto.get("awakeCount")), "nap": mins(dto.get("napTimeSeconds")),
            "hr_curve": _curve([num(p.get("value")) for p in sl.get("sleepHeartRate") or []]),
            "hrv_curve": _curve(hrv_pts),
            "hrv_high": num(g(raw, "hrv", "hrvSummary", "lastNight5MinHigh")),
        },
    }

# ---------------------------------------------------------------- per day

def normalize_day(raw: dict) -> dict:
    sl = raw.get("sleep") or {}
    dto = sl.get("dailySleepDTO") or {}
    summ = raw.get("summary") or {}
    hrv = g(raw, "hrv", "hrvSummary") or {}
    readiness = raw.get("readiness")
    if isinstance(readiness, list):
        readiness = readiness[0] if readiness else None

    stages = []
    for lv in sl.get("sleepLevels") or []:
        a, b = parse_gmt(lv.get("startGMT")), parse_gmt(lv.get("endGMT"))
        k = STAGE.get(int(lv.get("activityLevel", -1))) if lv.get("activityLevel") is not None else None
        if a and b and k and b > a:
            m = (b - a).total_seconds() / 60
            if stages and stages[-1][0] == k:
                stages[-1][1] += m
            else:
                stages.append([k, m])
    stages = [[k, round(m, 1)] for k, m in stages if m >= 1]

    min_hr = None
    for p in sl.get("sleepHeartRate") or []:
        v = num(p.get("value"))
        if v and (min_hr is None or v < min_hr[0]):
            min_hr = (v, p.get("startGMT"))

    start_ms = num(dto.get("sleepStartTimestampLocal"))
    day = {
        "date": raw["date"],
        "sleep": {
            "score": num(g(dto, "sleepScores", "overall", "value")),
            "total": mins(dto.get("sleepTimeSeconds")),
            "deep": mins(dto.get("deepSleepSeconds")),
            "light": mins(dto.get("lightSleepSeconds")),
            "rem": mins(dto.get("remSleepSeconds")),
            "awake": mins(dto.get("awakeSleepSeconds")) or 0,
            "start": hhmm_local(start_ms),
            "end": hhmm_local(dto.get("sleepEndTimestampLocal")),
            "bed_min": (lambda t: t.hour * 60 + t.minute)(datetime.fromtimestamp(start_ms / 1000, tz=timezone.utc)) if start_ms else None,
            "resp": num(dto.get("averageRespirationValue")) or num(g(raw, "respiration", "avgSleepRespirationValue")),
            "min_hr": min_hr[0] if min_hr else None,
            "stages": stages,
        },
        "hrv": num(hrv.get("lastNightAvg")) or num(sl.get("avgOvernightHrv")),
        "hrv_week": num(hrv.get("weeklyAvg")),
        "hrv_low": num(g(hrv, "baseline", "balancedLow")),
        "hrv_high": num(g(hrv, "baseline", "balancedUpper")),
        "rhr": num(summ.get("restingHeartRate")) or num(sl.get("restingHeartRate")),
        "stress": num(summ.get("averageStressLevel")),
        "steps": num(summ.get("totalSteps")) or 0,
        "step_goal": num(summ.get("dailyStepGoal")),
        "bb_now": num(summ.get("bodyBatteryMostRecentValue")),
        "bb_high": num(summ.get("bodyBatteryHighestValue")),
        "bb_wake": num(summ.get("bodyBatteryAtWakeTime")),
        "kcal": num(summ.get("activeKilocalories")) or 0,
        "int_mod": num(summ.get("moderateIntensityMinutes")) or 0,
        "int_vig": num(summ.get("vigorousIntensityMinutes")) or 0,
        "readiness": num(g(readiness, "score")),
        "kcal_total": num(summ.get("totalKilocalories")),
        "hr_max": num(summ.get("maxAvgHeartRate")) or num(summ.get("maxHeartRate")),
        "bb_charged": num(summ.get("bodyBatteryChargedValue")),
        "bb_drained": num(summ.get("bodyBatteryDrainedValue")),
        "hrv_status": hrv.get("status"),
        "skin_temp": skin_temp(raw),
        "spo2": num(g(raw, "spo2", "averageSpO2")) or num(dto.get("averageSpO2Value")),
        "vo2": num(find_key(raw.get("max_metrics"), lambda k: k in ("vo2MaxPreciseValue", "vo2MaxValue"))),
        "cycle": cycle_info(raw),
        "synced": summ.get("lastSyncTimestampGMT"),
    }
    day.update(day_extras(raw))
    if day["sleep"]["min_hr"] and min_hr[1]:
        t = parse_gmt(min_hr[1])
        day["sleep"]["min_hr_gmt"] = t.isoformat() if t else None
    return day


# ---------------------------------------------------------------- scores

def clamp(v, lo=0, hi=100):
    return max(lo, min(hi, v))


def avg(xs):
    xs = [x for x in xs if x is not None]
    return mean(xs) if xs else None


STILL_MIN = 120  # quiet time right before the recorded sleep; on ordinary nights it is under an hour


def quiet_before(day, prev):
    """When a night is much shorter than she needs, but before it she lay still for hours and Body Battery kept
    growing, the band has probably missed a part of the sleep. Returns when that quiet time began."""
    s, tl, before = day["sleep"], day.get("tl"), (prev or {}).get("tl") or {}
    total, bed = s.get("total"), s.get("bed_min")
    if not total or bed is None or not tl or (g(day, "sleep_x", "need") or 480) - total < 60:
        return None
    line = lambda k: (before.get(k) or [None] * 96) + (tl.get(k) or [None] * 96)
    hr, bb, steps = line("hr"), line("bb"), line("sp")
    i = n = int(bed) // 15 + (96 if bed < 1080 else 0)  # after 18:00 it is the evening before
    while n > 0 and hr[n - 1] is not None and (steps[n - 1] or 0) <= 5 and None not in (bb[n - 1], bb[n]) and bb[n - 1] <= bb[n]:
        n -= 1
    return f"{n % 96 // 4:02d}:{n % 4 * 15:02d}" if (i - n) * 15 >= STILL_MIN else None


def quiet_text(day) -> str:
    s, p = day["sleep"], day["sleep"].get("split")
    if p:
        return (f"Цієї ночі ти спала двічі: з {p['from']} до {p['to']} і з {s['start']} до {s['end']}. Garmin зберіг лише другу частину, "
                f"{hm(s['total'])}, а разом вийшло приблизно {hm(p['min'] + s['total'])}.")
    return (f"Браслет записав лише {hm(s['total'])} сну, з {s['start']} до {s['end']}. Але вже приблизно з {s['quiet']} "
            "ти майже не рухалася, а заряд тіла ріс, тож насправді могла спати довше.")


def odd_pulse(v, day, prior):
    """A resting pulse far below both her usual one and the calm part of the same night is a slip of the sensor.
    A slip lasts minutes, so the night is judged by its lowest tenth, not by its lowest moment."""
    usual, curve = [d["rhr"] for d in prior[-28:] if d.get("rhr")], sorted((day.get("sleep_x") or {}).get("hr_curve") or [])
    low = curve[len(curve) // 10] if len(curve) >= 20 else day["sleep"].get("min_hr")
    return bool(v and low and len(usual) >= 5 and v < 0.85 * median(usual) and v < low - 5)


def check(days):
    """Marks what the band most likely got wrong, so that no score or text is built on it. Safe to run again."""
    for i, d in enumerate(days):
        v = d.get("rhr") or d.get("rhr_odd")
        odd = odd_pulse(v, d, days[:i])
        d["rhr"], d["rhr_odd"] = (None, v) if odd else (v, None)
        d["sleep"]["quiet"] = (d["sleep"].get("split") or {}).get("from") or quiet_before(d, days[i - 1] if i and date.fromisoformat(d["date"]) - date.fromisoformat(days[i - 1]["date"]) == timedelta(days=1) else None)


def recovery_parts(day, prior):
    """(name, weight, score 0-100) of everything the recovery score is made of."""
    parts = []
    base_hrv = avg([d["hrv"] for d in prior[-28:]]) or day.get("hrv_week")
    if day.get("hrv") and base_hrv:
        parts.append(("hrv", 0.35, clamp(60 + 40 * (day["hrv"] - base_hrv) / (0.2 * base_hrv))))
    base_rhr = avg([d["rhr"] for d in prior[-28:]])
    if day.get("rhr") and base_rhr:
        parts.append(("rhr", 0.2, clamp(60 + 40 * (base_rhr - day["rhr"]) / (0.08 * base_rhr))))
    if day["sleep"].get("score"):
        parts.append(("sleep", 0.3, day["sleep"]["score"]))
    bb = day.get("bb_wake") or day.get("bb_high")
    if bb:
        parts.append(("bb", 0.15, bb))
    return parts


def recovery(day, prior):
    """Own Oura/Whoop-style score from HRV, resting HR, sleep and Body Battery.
    None for a day without a recorded night: the pulse and the battery alone say too little."""
    if not day["sleep"].get("total"):
        return None
    parts = recovery_parts(day, prior)
    if not parts:
        return day.get("readiness")
    return round(sum(w * s for _, w, s in parts) / sum(w for _, w, _ in parts))


def worn(day) -> bool:
    """False for days before she had the band: Garmin reports them with 0 steps."""
    return bool(day.get("rhr") or day.get("steps") or day["sleep"].get("total"))


def strain(day):
    if not day:
        return None
    load = (day.get("int_mod") or 0) + 2 * (day.get("int_vig") or 0) + (day.get("kcal") or 0) / 25
    return round(100 * (1 - math.exp(-load / 60)))


def strain_word(s):
    if s is None:
        return ""
    return "легке" if s < 34 else "помірне" if s < 67 else "високе"


def band(r):
    if r is None:
        return "none"
    return "green" if r >= 67 else "yellow" if r >= 34 else "red"


def hm(m):
    if m is None:
        return "—"
    m = round(m)
    return f"{m // 60} г {m % 60:02d} хв" if m >= 60 else f"{m} хв"


def whole(x):
    """Texts with "1 г 50 хв" kept on one line, in a string or in everything inside a dict or list."""
    if isinstance(x, str):
        return re.sub(r"(?<=\d) (?=(?:г|хв|мс)\b)|(?<=\d г) (?=\d)", "\u00a0", x)
    return {k: whole(v) for k, v in x.items()} if isinstance(x, dict) else [whole(v) for v in x] if isinstance(x, list) else x


def colon(m):
    m = round(m or 0)
    return f"{m // 60}:{m % 60:02d}"


DAY_ON = ["у понеділок", "у вівторок", "у середу", "у четвер", "у пʼятницю", "у суботу", "у неділю"]


def plural(n, one, few, many):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def pct_word(p, more, less):
    return more if p > 0 else less


# ---------------------------------------------------------------- texts

def morning_tip(day, prior, rec):
    bits, chips = [], []
    base = avg([d["hrv"] for d in prior[-28:]])
    if day.get("hrv") and base:
        p = round(100 * (day["hrv"] - base) / base)
        if abs(p) >= 5:
            bits.append(f"HRV на {abs(p)}% {pct_word(p, 'вищий', 'нижчий')} за твоє середнє")
            chips.append({"t": f"HRV {'+' if p > 0 else '−'}{abs(p)}%", "tone": "good" if p > 0 else "warn"})
        else:
            bits.append("HRV такий, як зазвичай")
    deeps = [d["sleep"]["deep"] for d in prior if d["sleep"].get("total") and d["sleep"].get("deep") is not None][-14:]
    deep = day["sleep"].get("deep")
    if deep is not None and len(deeps) >= 3:
        dd = round(deep - median(deeps))
        if abs(dd) >= 10:
            bits.append(f"глибокого сну на {abs(dd)} хв {'більше' if dd > 0 else 'менше'}, ніж зазвичай")
            chips.append({"t": f"Глибокий сон {'+' if dd > 0 else '−'}{abs(dd)} хв", "tone": "sleep" if dd > 0 else "warn"})
    tot = day["sleep"].get("total")
    if tot and tot < 360 and not day["sleep"].get("quiet"):
        bits.append(f"сон був коротким, {hm(tot)}")
    first = ", а ".join(bits[:2]) if bits else "Дані за ніч ще не надійшли з браслета"
    first = first[0].upper() + first[1:] + "."
    advice = {
        "green": "Сьогодні добрий день для інтенсивного тренування.",
        "yellow": "Краще помірне тренування й ранній відбій.",
        "red": "Сьогодні краще відпочинок: прогулянка, розтяжка, більше сну.",
        "none": "Синхронізуй Garmin Connect на телефоні, щоб дані оновилися.",
    }[band(rec)]
    return {"lead": first, "advice": advice, "chips": chips[:2]}


# where Garmin wants every part of the sleep score to be: a share of the sleep, in percent
STAGE_RANGE = {"Глибокий сон": ("deep", 16, 33), "REM": ("rem", 21, 31), "Легкий сон": ("light", 30, 64)}
SLEEP_STRESS_OK = 15


def share(day, key):
    """Percent of the sleep itself, as in Garmin Connect: without the time awake."""
    s = day["sleep"]
    return round(100 * s[key] / s["total"]) if s.get("total") and s.get(key) is not None else None


def score_parts(day):
    """The parts of the sleep score with her own numbers: note is for the screen, why for a sentence, off is -1 or 1 outside the range."""
    s, x, out = day["sleep"], day.get("sleep_x") or {}, []
    for p in x.get("parts") or []:
        note = why = ""
        off = 0
        if p["name"] in STAGE_RANGE:
            key, lo, hi = STAGE_RANGE[p["name"]]
            v = share(day, key)
            if v is not None:
                off = -1 if v < lo else 1 if v > hi else 0
                note = f"{hm(s[key])}, {v}% сну" + (": замало" if off < 0 else ": забагато" if off > 0 else "") + f", найкраще {lo}–{hi}%"
                why = f"{'REM-сон' if key == 'rem' else p['name'].lower()} ({v}% сну, а найкраще {lo}–{hi}%)"
        elif p["name"] == "Тривалість" and s.get("total"):
            need = x.get("need")
            note = f"записано {hm(s['total'])}, це лише частина сну" if s.get("split") else hm(s["total"]) + (f", треба було {hm(need)}" if need else "")
            why = f"тривалість ({hm(s['total'])}" + (f", а треба було {hm(need)})" if need else ")")
        elif p["name"] == "Пробудження" and x.get("awake_n") is not None:
            n, m = round(x["awake_n"]), s.get("awake") or 0
            note = (f"{n} {plural(n, 'раз', 'рази', 'разів')}" + (f", разом {hm(m)}" if m else "") if n else "довгих не було") + (": найкраще не більше одного" if n > 1 else "")
            why = f"пробудження ({n} {plural(n, 'раз', 'рази', 'разів')})"
        elif p["name"] == "Неспокій" and x.get("restless") is not None:
            n = round(x["restless"])
            note, why = f"ти ворушилася {n} {plural(n, 'раз', 'рази', 'разів')}", f"неспокійний сон ({n} {plural(n, 'рух', 'рухи', 'рухів')} за ніч)"
        elif p["name"] == "Стрес уві сні" and x.get("stress") is not None:
            v = round(x["stress"])
            note, why = f"{v} зі 100, найкраще до {SLEEP_STRESS_OK}", f"стрес уві сні ({v} зі 100, а найкраще до {SLEEP_STRESS_OK})"
        out.append({**p, "note": note, "why": why, "off": off})
    return out


def score_reasons(day, n=2):
    """What lowered the score most: first the parts Garmin calls poor, then the fair ones. Too much light sleep only mirrors too little of the rest."""
    order = ["Тривалість", "REM", "Глибокий сон", "Стрес уві сні", "Пробудження", "Неспокій", "Легкий сон"]
    parts = sorted((p for p in score_parts(day) if p["why"]), key=lambda p: order.index(p["name"]))
    if any(p["name"] != "Легкий сон" and p["tone"] in ("bad", "warn") for p in parts):
        parts = [p for p in parts if p["name"] != "Легкий сон"]
    return ([p for p in parts if p["tone"] == "bad"] + [p for p in parts if p["tone"] == "warn"])[:n]


def reasons_text(day):
    why, little = score_reasons(day), (day["sleep"].get("score") or 0) >= 80
    if len(why) > 1:
        return f"{'Трохи' if little else 'Найбільше'} знизили оцінку {' і '.join(p['why'] for p in why)}."
    verb = {"Тривалість": "знизила", "Пробудження": "знизили"}
    return f"Оцінку {'трохи ' if little else ''}{verb.get(why[0]['name'], 'знизив')} {why[0]['why']}." if why else ""


def sleep_insight(day, prior):
    """What stands out in this night. Empty without a recorded night. The usual night is the median: one odd night must not move it."""
    if not day["sleep"].get("total"):
        return ""
    if day["sleep"].get("quiet"):
        return quiet_text(day) + (" Час сну можна виправити в Garmin Connect." if day["sleep"].get("split") else " Якщо це так, час сну можна виправити в Garmin Connect, хоча оцінка після цього може й не змінитися.")
    before = [d["sleep"] for d in prior if d["sleep"].get("total") and not d["sleep"].get("quiet")]
    out, known = [], len(before) >= 3
    total, need = day["sleep"].get("total"), g(day, "sleep_x", "need")
    why = score_reasons(day)
    if why:
        out.append(reasons_text(day))
    if total and need and need - total >= 60 and not any(p["name"] == "Тривалість" for p in why):
        out.append(f"Сну вийшло на {hm(need - total)} менше, ніж було треба.")
    deeps = [s["deep"] for s in before[-14:] if s.get("deep") is not None]
    deep = day["sleep"].get("deep")
    dd = round(deep - median(deeps)) if deep is not None and deeps and known else 0
    if abs(dd) >= 10:
        still = "все одно було " if dd > 0 and any(p["name"] == "Глибокий сон" for p in why) else ""
        out.append(f"Глибокого сну {still}на {hm(abs(dd))} {'більше' if dd > 0 else 'менше'}, ніж зазвичай.")
    beds = [s.get("bed_min") for s in before[-7:]]
    beds = [(b + 1440 if b < 720 else b) for b in beds if b is not None]
    bed = day["sleep"].get("bed_min")
    if bed is not None and beds and known:
        diff = round((bed + 1440 if bed < 720 else bed) - median(beds))
        if abs(diff) >= 30:
            out.append(f"Ти заснула о {int(bed) // 60:02d}:{int(bed) % 60:02d}, на {hm(abs(diff))} {'пізніше' if diff > 0 else 'раніше'}, ніж зазвичай.")
        if diff >= 30 and dd <= -10:
            out.append("Пізній відбій часто зменшує глибокий сон.")
    return " ".join(out) or ("Ніч була схожою на твої звичайні: без помітних відхилень." if known else
                             "Це одна з перших ночей із браслетом, тож порівнювати ще немає з чим.")


def sleep_label(score):
    if score is None:
        return "Немає даних"
    return "Чудовий сон" if score >= 90 else "Хороший сон" if score >= 80 else "Непоганий сон" if score >= 60 else "Слабкий сон"


def activity_score(day):
    if not day:
        return None
    steps = min(1.0, (day.get("steps") or 0) / (day.get("step_goal") or 8000))
    mins_ = min(1.0, ((day.get("int_mod") or 0) + 2 * (day.get("int_vig") or 0)) / 22)
    return round(100 * (0.65 * steps + 0.35 * mins_))


HRV_STATUS = {"BALANCED": "Збалансований", "UNBALANCED": "Незбалансований", "LOW": "Низький", "POOR": "Дуже низький"}


def temp_block(days):
    """Skin temperature series + a retrospective ovulation estimate (3-over-6 rule)."""
    series = [{"date": d["date"], "t": d.get("skin_temp"), "cd": (d.get("cycle") or {}).get("day")} for d in days[-35:]]
    vals = [x["t"] for x in series]
    shift = None
    cd = series[-1]["cd"] if series else None
    cycle_start = (date.fromisoformat(series[-1]["date"]) - timedelta(days=cd - 1)).isoformat() if cd else None
    # first night whose 3-night run sits above the highest of the 6 nights before it (+0.05 °C)
    for i in range(6, len(vals) - 2):
        prev = [v for v in vals[i - 6:i] if v is not None]
        run = vals[i:i + 3]
        if len(prev) >= 4 and all(v is not None for v in run):
            cover = max(prev) + 0.05
            if cycle_start and series[i]["date"] <= cycle_start:
                continue  # only the current cycle
            if all(v > cover for v in run) and mean(run) - mean(prev) >= 0.2:
                shift = {"from": series[i]["date"], "ovulation": series[i - 1]["date"], "cover": round(cover, 2)}
    today = vals[-1] if vals else None
    if shift:
        f = date.fromisoformat(shift["from"]); o = date.fromisoformat(shift["ovulation"])
        last = [v for v in vals[-3:] if v is not None]
        shift["holds"] = bool(last) and mean(last) > shift["cover"] - 0.05
        note = (f"Температура піднялася з {f.day} {MONTHS[f.month - 1]}" + (" і тримається вище. " if shift["holds"] else ", а останніми ночами знову нижча. ") +
                f"Ймовірна овуляція — близько {o.day} {MONTHS[o.month - 1]}.")
    elif sum(v is not None for v in vals) < 4:
        note = "Браслету потрібно кілька ночей, щоб визначити твою норму температури."
    else:
        note = "Стійкого підйому температури поки не видно. Після овуляції вона зазвичай зростає на 0,2–0,5 °C."
    return {"today": today, "series": series, "shift": shift, "note": note}


# ---------------------------------------------------------------- app JSON


def more_block(days, today, yesterday, past=False):
    acts = [a for d in reversed(days[-14:]) for a in sorted(d.get("acts") or [], key=lambda a: a["time"], reverse=True)][:10]
    for a in acts:
        dd = date.fromisoformat(a["date"])
        a["day"] = "Сьогодні" if a["date"] == today["date"] else "Вчора" if yesterday and a["date"] == yesterday["date"] else f"{dd.day} {MONTHS_SHORT[dd.month - 1]}"
    latest = lambda k: next((d[k] for d in reversed(days) if d.get(k) is not None), None)
    wk = [a for d in days[-7:] for a in d.get("acts") or []]
    return {
        "week": {"n": len(wk), "min": sum(a["min"] for a in wk), "km": round(sum(a["km"] or 0 for a in wk), 1),
                 "kcal": avg([d.get("kcal_total") for d in finished(days[-7:], past)])},
        "tl_today": today.get("tl"), "tl_yday": yesterday.get("tl") if yesterday else None,
        "mix_today": today.get("stress_mix"), "mix_yday": yesterday.get("stress_mix") if yesterday else None,
        "smin_today": today.get("stress_min"), "smin_yday": yesterday.get("stress_min") if yesterday else None,
        "stress_max": today.get("stress_max"),
        "dist_km": today.get("dist_km"), "active_min": today.get("active_min"), "kcal_active": today.get("kcal"),
        "kcal_total": today.get("kcal_total"), "floors": today.get("floors"),
        "int_week": today.get("int_week"), "int_goal": today.get("int_goal") or 150,
        "acts": acts,
        "fit_age": latest("fit_age"), "age": latest("age"), "fit_age_goal": latest("fit_age_goal"),
        "g_ready_parts": today.get("g_ready_parts") or [], "fit_parts": latest("fit_parts") or [],
        "g_ready": today.get("g_ready"), "g_ready_level": {"HIGH": "Висока", "MODERATE": "Помірна", "LOW": "Низька", "POOR": "Дуже низька", "PRIME": "Найвища"}.get(str(today.get("g_ready_level") or "").upper()),
        "resp_wake": today.get("resp_wake") or (yesterday or {}).get("resp_wake"),
    }

def finished(days, past=False):
    """The days whose steps, stress and calories are complete: today is still being counted, so it would pull the averages down."""
    return days if past or len(days) < 2 else days[:-1]


def build_app(days: list[dict], now_iso: str, past: bool = False) -> dict:
    days = sorted(days, key=lambda d: d["date"])
    for d in days:
        if not worn(d):  # zeros from days without the band would pull the averages down
            d["steps"] = d["kcal_total"] = None
    check(days)
    for i, d in enumerate(days):
        d["recovery"] = recovery(d, days[:i])
    today = days[-1]
    prior = days[:-1]
    yesterday = prior[-1] if prior else None
    td = date.fromisoformat(today["date"])
    s = today["sleep"]
    rec = today["recovery"]
    base_hrv = avg([d["hrv"] for d in prior[-28:]])
    base_rhr = avg([d["rhr"] for d in prior[-28:]])
    st = strain(yesterday)

    total_bed = sum(m for _, m in s["stages"]) if s["stages"] else None
    stage_rows = []
    for key, name, k in (("deep", "Глибокий", "D"), ("light", "Легкий", "L"), ("rem", "REM", "R"), ("awake", "Неспання", "W")):
        m = s.get(key)
        if m is not None:
            stage_rows.append({"k": k, "name": name, "time": colon(m), "pct": (round(100 * m / total_bed) if total_bed else 0) if k == "W" else share(today, key) or 0})  # stages: of the sleep, as Garmin counts

    def window(n):
        w = days[-n:]
        prev = days[-2 * n:-n]
        recs = [d["recovery"] for d in w if d["recovery"] is not None]
        prev_recs = [d["recovery"] for d in prev if d["recovery"] is not None]
        sl = [d["sleep"]["total"] for d in w if d["sleep"].get("total") and not d["sleep"].get("quiet")]
        r_avg = round(mean(recs)) if recs else None
        delta = None
        if n == 7 and recs and len(prev_recs) >= 4:
            dlt = round(mean(recs) - mean(prev_recs))
            delta = f"{'+' if dlt > 0 else '−'}{abs(dlt)} за тиждень" if dlt else "без змін за тиждень"
        greens = sum(1 for r in recs if r >= 67)
        if n == 30:
            delta = f"{greens} {plural(greens, 'добрий день', 'добрі дні', 'добрих днів')}" if greens else None
        best = max((d for d in w if d["recovery"] is not None), key=lambda d: d["recovery"], default=None)
        if n == 7:
            if best:
                wd = ["понеділок", "вівторок", "середу", "четвер", "пʼятницю", "суботу", "неділю"][date.fromisoformat(best["date"]).weekday()]
                note = f"Найвище відновлення було {'у' if wd.startswith('в') else 'в'} {wd}: {best['recovery']}."
            else:
                note = "Поки замало даних."
        else:
            short = [d for d in w if d["sleep"].get("total") and d["sleep"]["total"] < 360 and not d["sleep"].get("quiet") and d["recovery"] is not None]
            rest = [d["recovery"] for d in w if d["sleep"].get("total") and d["sleep"]["total"] >= 360 and d["recovery"] is not None]
            if len(short) >= 2 and rest:
                note = (f"Після ночей, коротших за 6 годин, відновлення в середньому {round(mean(d['recovery'] for d in short))}, "
                        f"а після довших — {round(mean(rest))}.")
            else:
                note = f"Днів із добрим відновленням, від 67: {greens} із {len(recs)}."
        sleep_avg = mean(sl) if sl else None
        goal_hits = sum(1 for m in sl if m >= 450)
        snote = (f"Ціль 7 г 30 хв ти досягла {goal_hits} {plural(goal_hits, 'раз', 'рази', 'разів')} із {len(sl)}." if sl else "Поки немає даних про сон.")
        first = date.fromisoformat(w[0]["date"])
        label = (f"{first.day} – {td.day} {MONTHS[td.month - 1]}" if first.month == td.month
                 else f"{first.day} {MONTHS_SHORT[first.month - 1]} – {td.day} {MONTHS_SHORT[td.month - 1]}")
        return {
            "label": label,
            "rec": [d["recovery"] for d in w],
            "hrv": [d["hrv"] for d in w],
            "sleep": [d["sleep"].get("total") for d in w],
            "steps": [d.get("steps") for d in w],
            "stress": [d.get("stress") for d in w],
            "rhr": [d.get("rhr") for d in w],
            "bb_wake": [d.get("bb_wake") for d in w],
            "steps_avg": round(avg([d.get("steps") for d in finished(w, past)]) or 0),
            "stress_avg": round(avg([d.get("stress") for d in finished(w, past)]) or 0),
            "rhr_avg": round(avg([d.get("rhr") for d in w]) or 0),
            "labels": [WEEKDAYS[date.fromisoformat(d["date"]).weekday()] for d in w] if n == 7
            else [f"{date.fromisoformat(w[0]['date']).day} {MONTHS_SHORT[date.fromisoformat(w[0]['date']).month - 1]}"] + [""] * 5
            + [f"{td.day} {MONTHS_SHORT[td.month - 1]}"],
            "rec_avg": r_avg, "rec_delta": delta, "rec_note": note,
            "hrv_avg": round(avg([d["hrv"] for d in w])) if avg([d["hrv"] for d in w]) else None,
            "sleep_avg": hm(sleep_avg) if sleep_avg else "—", "sleep_note": snote,
        }

    return {
        "v": 2,
        "updated": now_iso,
        "synced": today.get("synced"),
        "date": today["date"],
        "date_label": f"{WEEKDAYS[td.weekday()]} · {td.day} {MONTHS[td.month - 1]}",
        "night_label": f"Ніч на {td.day} {MONTHS[td.month - 1]}",
        "today": {
            "recovery": rec, "band": band(rec),
            "sleep_score": s.get("score"), "sleep_total": hm(s.get("total")),
            "sleep_window": f"{s['start']} – {s['end']}" if s.get("start") and s.get("end") else "",
            "strain": st, "strain_word": strain_word(st),
            "energy": today.get("bb_now"),
            "hrv": today.get("hrv"), "hrv_base": round(base_hrv) if base_hrv else None,
            "rhr": today.get("rhr") or today.get("rhr_odd"), "rhr_base": round(base_rhr) if base_rhr else None,
            "rhr_odd": bool(today.get("rhr_odd")),
            "stress": today.get("stress"),
            "steps": today.get("steps"), "step_goal": today.get("step_goal") or 8000,
            "tip": morning_tip(today, prior, rec),
            "hyp": [k for k, _ in s["stages"]][:24],
        },
        "extra": {
            "activity": activity_score(today),
            "cycle": next((d["cycle"] for d in reversed(days[-3:]) if d.get("cycle")), None),
            "vo2": next((d["vo2"] for d in reversed(days) if d.get("vo2")), None),
            "hrv_week": today.get("hrv_week"),
            "hrv_status": HRV_STATUS.get(str(today.get("hrv_status") or "").upper(), "Без статусу"),
            "spo2": today.get("spo2"),
            "temp": temp_block(days),
            "yesterday": None if not yesterday else {
                "sleep": f"{round(yesterday['sleep']['score']) if yesterday['sleep'].get('score') else '—'} / {hm(yesterday['sleep'].get('total'))}",
                "bb": f"+{round(yesterday.get('bb_charged') or 0)} / −{round(yesterday.get('bb_drained') or 0)}",
                "steps": yesterday.get("steps"),
                "hr": f"{round(yesterday['rhr']) if yesterday.get('rhr') else '—'} спокій / {round(yesterday['hr_max']) if yesterday.get('hr_max') else '—'} макс",
                "kcal": yesterday.get("kcal_total"),
                "hrv": yesterday.get("hrv"),
                "stress": yesterday.get("stress"),
            },
        },
        "more": more_block(days, today, yesterday, past),
        "sleep": {
            "x": {**today["sleep_x"], "parts": score_parts(today)} if today.get("sleep_x") else None,
            "need": hm(g(today, "sleep_x", "need")) if g(today, "sleep_x", "need") else None,
            "score": s.get("score"), "label": "Лише частина сну" if s.get("split") else "Можливо, не весь сон" if s.get("quiet") else sleep_label(s.get("score")),
            "total": hm(s.get("total")), "window": f"{s['start']} – {s['end']}" if s.get("start") else "",
            "stages": s["stages"], "rows": stage_rows,
            "hrv": today.get("hrv"), "min_hr": s.get("min_hr"), "resp": s.get("resp"),
            "insight": sleep_insight(today, prior),
        },
        "trends": {"7": window(7), "30": window(30)},
        # what each night was like, so the phone can compare it with the habits marked the day before
        "nights": [{"d": d["date"], "s": d["sleep"].get("score"), "h": d.get("hrv"), "r": d["recovery"]} for d in days if d["sleep"].get("total")],
    }
