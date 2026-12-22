"""Everything Garmin has about a workout, made small enough for the phone.

fetch(api, day)  -> the day's activities plus the details of each one
activities(raw)  -> compact records: numbers, charts, sets, laps, route, weather

The route keeps only its shape (0-100 in a box): no coordinates are stored.
"""
import math
import time

V = 1  # bump when a record gets new fields, so saved days download their workouts again

ACT_TYPES = {
    "walking": "Ходьба", "casual_walking": "Прогулянка", "speed_walking": "Швидка ходьба", "indoor_walking": "Ходьба на доріжці",
    "running": "Біг", "treadmill_running": "Бігова доріжка", "trail_running": "Біг пересіченою місцевістю", "track_running": "Біг на стадіоні",
    "hiking": "Похід", "cycling": "Велосипед", "indoor_cycling": "Велотренажер", "mountain_biking": "Гірський велосипед", "gravel_cycling": "Велосипед",
    "strength_training": "Силове тренування", "yoga": "Йога", "pilates": "Пілатес", "barre": "Барре", "mobility": "Мобільність",
    "breathwork": "Дихальна вправа", "meditation": "Медитація", "stop_watch": "Секундомір", "cardio": "Кардіо", "indoor_cardio": "Кардіо",
    "hiit": "HIIT", "jump_rope": "Скакалка", "dance": "Танці", "boxing": "Бокс", "elliptical": "Еліпсоїд", "stair_climbing": "Сходи",
    "rowing": "Веслування", "indoor_rowing": "Гребний тренажер", "lap_swimming": "Плавання", "open_water_swimming": "Плавання",
    "tennis": "Теніс", "padel": "Падел", "badminton": "Бадмінтон", "volleyball": "Волейбол", "bouldering": "Скелелазіння", "indoor_climbing": "Скелелазіння",
    "resort_skiing": "Лижі", "resort_skiing_snowboarding_ws": "Лижі", "cross_country_skiing_ws": "Бігові лижі", "snowboarding": "Сноуборд", "skating_ws": "Ковзани",
    "other": "Активність",
}
ACT_ICON = {**dict.fromkeys(("walking", "casual_walking", "speed_walking", "indoor_walking", "hiking", "stair_climbing"), "walk"),
            **dict.fromkeys(("running", "treadmill_running", "trail_running", "track_running"), "run"),
            **dict.fromkeys(("cycling", "indoor_cycling", "mountain_biking", "gravel_cycling"), "bike"), "strength_training": "lift",
            **dict.fromkeys(("yoga", "pilates", "barre", "mobility", "breathwork", "meditation"), "yoga")}
TE_LABEL = {"RECOVERY": "Відновлення", "AEROBIC_BASE": "Аеробна база", "TEMPO": "Темп", "LACTATE_THRESHOLD": "Лактатний поріг",
            "VO2MAX": "VO₂ max", "ANAEROBIC_CAPACITY": "Анаеробна витривалість", "SPEED": "Швидкість"}
NAMES = {"Relax and Focus (Short)": "Спокій і зосередженість (коротка)", "Relax and Focus": "Спокій і зосередженість",
         "Relax and Focus (Long)": "Спокій і зосередженість (довга)", "Coherence": "Рівне дихання", "Tranquility": "Заспокоєння"}
EXERCISE = {
    "BENCH_PRESS": "Жим лежачи", "CALF_RAISE": "Підйоми на литки", "CARDIO": "Кардіо", "CARRY": "Перенесення ваги", "CHOP": "Дроворуб",
    "CORE": "Вправа на кор", "CRUNCH": "Скручування", "CURL": "Згинання рук на біцепс", "DEADLIFT": "Станова тяга", "FLYE": "Розведення рук",
    "HIP_RAISE": "Сідничний міст", "HIP_STABILITY": "Стабілізація стегон", "HIP_SWING": "Махи гирею", "HYPEREXTENSION": "Гіперекстензія",
    "LATERAL_RAISE": "Махи руками", "LEG_CURL": "Згинання ніг", "LEG_RAISE": "Підйоми ніг", "LUNGE": "Випади", "OLYMPIC_LIFT": "Ривок або поштовх",
    "PLANK": "Планка", "PLYO": "Стрибкова вправа", "PULL_UP": "Підтягування або тяга згори", "PUSH_UP": "Віджимання", "ROW": "Тяга до себе",
    "SHOULDER_PRESS": "Жим над головою", "SHOULDER_STABILITY": "Стабілізація плечей", "SHRUG": "Шраги", "SIT_UP": "Підйоми тулуба", "SQUAT": "Присідання",
    "TOTAL_BODY": "Вправа на все тіло", "TRICEPS_EXTENSION": "Розгинання рук на трицепс", "WARM_UP": "Розминка", "RUN": "Біг",
    "BANDED_EXERCISES": "Вправа з гумкою", "BATTLE_ROPE": "Канати", "SUSPENSION": "Вправа на петлях", "SANDBAG": "Вправа з мішком", "SLED": "Санчата",
    "ELLIPTICAL": "Еліпсоїд", "INDOOR_BIKE": "Велотренажер", "INDOOR_ROW": "Гребний тренажер", "STAIR_STEPPER": "Степер",
}
WEATHER = (("thunder", "Гроза"), ("snow", "Сніг"), ("sleet", "Мокрий сніг"), ("freezing", "Крижаний дощ"), ("drizzle", "Мряка"), ("light rain", "Невеликий дощ"),
           ("shower", "Дощ"), ("rain", "Дощ"), ("fog", "Туман"), ("mist", "Туман"), ("haze", "Імла"), ("partly", "Мінлива хмарність"),
           ("mostly cloudy", "Переважно хмарно"), ("mostly", "Переважно ясно"), ("overcast", "Хмарно"), ("cloud", "Хмарно"), ("fair", "Ясно"), ("clear", "Ясно"), ("sunny", "Сонячно"), ("wind", "Вітряно"))
POINTS = 90


def _n(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _r(v, k=0):
    v = _n(v)
    return None if v is None else round(v, k) if k else round(v)


def _pos(v, k=0):
    v = _r(v, k)
    return v if v and v > 0 else None


def fetch(api, day: str) -> dict:
    acts, out = api.get_activities_by_date(day, day), {}
    for a in acts or []:
        i, far = a.get("activityId"), bool(a.get("distance"))
        want = {"details": lambda: api.get_activity_details(i, 2000, 0)}
        if (a.get("activityType") or {}).get("typeKey") == "strength_training" or a.get("totalSets"):
            want["sets"] = lambda: api.get_activity_exercise_sets(i)
        if far and (a.get("lapCount") or 0) > 1:
            want["splits"] = lambda: api.get_activity_splits(i)
        if a.get("hasPolyline"):
            want["weather"] = lambda: api.get_activity_weather(i)
        got = {"ok": True}
        for key, call in want.items():
            time.sleep(0.25)
            try:
                got[key] = call()
            except Exception as e:  # keep the workout, try its details again next hour
                got["ok"] = False
                print(f"  {day} workout {key}: {type(e).__name__}")
        out[str(i)] = got
    return {"activities": acts, "activity_details": out}


def _buckets(pairs, total, k=0):
    """Means over equal slices of the workout; None where the band has nothing."""
    n = max(2, min(POINTS, int(total // 5) or 2))
    sums = [[0.0, 0] for _ in range(n)]
    for t, v in pairs:
        b = sums[min(n - 1, max(0, int(t / total * n)))]
        b[0] += v
        b[1] += 1
    out = [round(s / c, k) if c else None for s, c in sums]
    return [int(v) if v is not None and not k else v for v in out]


def _series(details, a) -> dict:
    cols = {m["key"]: m["metricsIndex"] for m in (details or {}).get("metricDescriptors") or []}
    rows = [r.get("metrics") or [] for r in (details or {}).get("activityDetailMetrics") or []]
    clock = cols.get("sumDuration", cols.get("sumElapsedDuration"))
    if clock is None or not rows:
        return {}

    def pick(key, ok=lambda v: True, mul=1.0):
        i = cols.get(key)
        if i is None:
            return []
        vals = [(_n(r[clock]), _n(r[i])) for r in rows if len(r) > max(i, clock)]
        return [(t, v * mul) for t, v in vals if t is not None and v is not None and ok(v)]

    total, line = max(_n(a.get("duration")) or 0, 1), {}
    out = {"line": line}
    hr = pick("directHeartRate", lambda v: v > 25)
    if len(hr) > 5:
        line["hr"] = _buckets(hr, total)
        out["hr_min"], (at, _) = round(min(v for _, v in hr)), max(hr, key=lambda p: p[1])
        out["peak_min"] = max(1, math.ceil(at / 60))
        halves = [[v for t, v in hr if (t < total / 2) == first] for first in (True, False)]
        if all(halves):
            out["halves"] = [round(sum(h) / len(h)) for h in halves]
    bb = [v for _, v in pick("directBodyBattery", lambda v: v > 0)]
    if bb:
        out["bb_from"], out["bb_to"] = round(bb[0]), round(bb[-1])
    if a.get("avgStress") is not None:
        st = pick("directCurrentStress", lambda v: v >= 0)
        if len(st) > 5:
            line["st"] = _buckets(st, total)
    if a.get("avgRespirationRate"):
        rs = pick("directRespirationRate", lambda v: v > 0)
        if len(rs) > 5:
            line["rs"] = _buckets(rs, total, 1)
    if a.get("distance"):
        sp = pick("directSpeed", lambda v: 0 <= v < 40, 3.6)
        if len(sp) > 5:
            line["sp"] = _buckets(sp, total, 1)
        el = pick("directCorrectedElevation", lambda v: v > -450) or pick("directElevation", lambda v: v > -450)
        if len(el) > 5:
            line["el"] = _buckets(el, total)
        i, j = cols.get("directLatitude"), cols.get("directLongitude")
        if i is not None and j is not None:
            pts = [(_n(r[i]), _n(r[j])) for r in rows if len(r) > max(i, j)]
            route = _shape([(la, lo) for la, lo in pts if la and lo])
            if route:
                out["route"] = route
    return out


def _shape(pts):
    """The path as x,y in a 100-wide or 100-high box. The place itself is not kept."""
    if len(pts) < 10:
        return None
    pts = pts[::max(1, len(pts) // 150)] + [pts[-1]]
    k = math.cos(math.radians(pts[0][0]))
    xs, ys = [lo * k for _, lo in pts], [-la for la, _ in pts]
    x0, y0 = min(xs), min(ys)
    size = max(max(xs) - x0, max(ys) - y0)
    if size * 111_000 < 60:  # she stayed in one place
        return None
    return [[round((x - x0) / size * 100, 1), round((y - y0) / size * 100, 1)] for x, y in zip(xs, ys)]


def _sets(raw):
    out = []
    for s in (raw or {}).get("exerciseSets") or []:
        sec = _r(s.get("duration")) or 0
        if s.get("setType") == "REST":
            if out:
                out[-1]["rest"] = (out[-1].get("rest") or 0) + sec
            continue
        e = (s.get("exercises") or [{}])[0] or {}
        p, name = _n(e.get("probability")), EXERCISE.get(e.get("category") or "")
        sure = p is None or p >= 80  # a set she corrected herself has no probability
        grams = _pos(s.get("weight"))
        out.append({"n": name if name and (sure or p >= 50) else None, "maybe": bool(name and not sure), "sec": sec, "reps": _pos(s.get("repetitionCount")),
                    "kg": round(grams / 1000, 1) if grams else None})
    return out or None


def _laps(raw):
    out = []
    for lap in (raw or {}).get("lapDTOs") or []:
        if lap.get("distance") and lap.get("duration"):
            out.append({"km": round(lap["distance"] / 1000, 2), "sec": round(lap["duration"]), "hr": _pos(lap.get("averageHR")),
                        "kmh": round(lap["distance"] / lap["duration"] * 3.6, 1)})
    return out if len(out) > 1 else None


def _weather(raw):
    t = _n((raw or {}).get("temp"))
    if t is None:
        return None
    c = lambda f: round((f - 32) / 1.8)
    desc = str((raw.get("weatherTypeDTO") or {}).get("desc") or "").lower()
    feels, wind = _n(raw.get("apparentTemp")), _n(raw.get("windSpeed"))  # Garmin sends °F and mph
    return {"t": c(t), "feels": c(feels) if feels is not None else None, "wind": round(wind * 0.447) if wind is not None else None,
            "hum": _r(raw.get("relativeHumidity")), "sky": next((ua for en, ua in WEATHER if en in desc), None)}


def _name(a, kind):
    """Garmin's own title, unless it only repeats the type (cut to 15 letters) or names the place."""
    name = str(a.get("activityName") or "").strip()
    place = str(a.get("locationName") or "").strip()
    if not name or kind.lower().startswith(name.lower()) or (place and name.lower().startswith(place.lower())):
        return None
    return NAMES.get(name, name)


def activities(raw) -> list[dict]:
    out = []
    for a in raw.get("activities") or []:
        key = (a.get("activityType") or {}).get("typeKey") or "other"
        kind = ACT_TYPES.get(key, key.replace("_", " ").capitalize())
        got = (raw.get("activity_details") or {}).get(str(a.get("activityId"))) or {}
        t, end = str(a.get("startTimeLocal") or ""), _n(a.get("duration")) or 0
        far, whole = _n(a.get("distance")) or 0, _n(a.get("elapsedDuration")) or end
        speed, moving = _n(a.get("averageSpeed")), _n(a.get("movingDuration"))
        zones = [_n(a.get(f"hrTimeInZone_{z}")) or 0 for z in range(1, 6)] if any(a.get(f"hrTimeInZone_{z}") is not None for z in range(1, 6)) else None
        kcal, bmr = _pos(a.get("calories")), _pos(a.get("bmrCalories"))
        rec = {
            "id": a.get("activityId"), "v": V if got.get("ok") else 0, "key": key,
            "date": t[:10], "time": t[11:16], "end": _clock(t[11:16], whole), "type": kind, "icon": ACT_ICON.get(key, "act"), "name": _name(a, kind),
            "min": round(end / 60), "whole": round(whole / 60) if whole > end + 60 else None,
            "moving": round(moving / 60) if far and moving and moving < end - 60 else None,
            "km": round(far / 1000, 2) if far else None,
            "hr": _pos(a.get("averageHR")), "hr_max": _pos(a.get("maxHR")), "kcal": kcal, "kcal_act": kcal - bmr if kcal and bmr and kcal > bmr else None,
            "te": _r(a.get("aerobicTrainingEffect"), 1), "te_ana": _r(a.get("anaerobicTrainingEffect"), 1), "te_label": TE_LABEL.get(a.get("trainingEffectLabel") or ""),
            "load": _pos(a.get("activityTrainingLoad")),
            "int_min": (a.get("moderateIntensityMinutes") or 0) + 2 * (a.get("vigorousIntensityMinutes") or 0),
            "int_mod": a.get("moderateIntensityMinutes") or None, "int_vig": a.get("vigorousIntensityMinutes") or None,
            "bb": a.get("differenceBodyBattery"), "water": _pos(a.get("waterEstimated")),
            "zones": [round(z / 60) for z in zones] if zones else None, "zsec": [round(z) for z in zones] if zones else None,
            "pace": round(1000 / speed / 60, 2) if far and speed else None, "speed": round(speed * 3.6, 1) if far and speed else None,
            "speed_max": round(a["maxSpeed"] * 3.6, 1) if far and _n(a.get("maxSpeed")) else None,
            "steps": _pos(a.get("steps")) if far else None, "stride": _pos(a.get("avgStrideLength")) if far else None,
            "cadence": _pos(a.get("averageRunningCadenceInStepsPerMinute")), "cadence_max": _pos(a.get("maxRunningCadenceInStepsPerMinute")),
            "elev": _pos(a.get("elevationGain")), "elev_down": _pos(a.get("elevationLoss")),
            "alt": [_r(a["minElevation"]), _r(a["maxElevation"])] if far and _n(a.get("minElevation")) is not None and _n(a.get("maxElevation")) is not None else None,
            "vo2": _pos(a.get("vO2MaxValue")), "power": _pos(a.get("avgPower")),
            "breath": _pos(a.get("avgRespirationRate"), 1), "breath_max": _pos(a.get("maxRespirationRate"), 1),
            "stress": [_r(a.get(k)) for k in ("startStress", "endStress", "avgStress", "maxStress")] if a.get("avgStress") is not None else None,
            "sets": a.get("activeSets") or None, "reps": a.get("totalReps") or None,
            "set_list": _sets(got.get("sets")), "laps": _laps(got.get("splits")), "sky": _weather(got.get("weather")),
            **_series(got.get("details"), a),
        }
        out.append({k: v for k, v in rec.items() if v is not None or k in ("name", "km", "hr", "kcal", "bb")})
    return out


def _clock(start, sec):
    try:
        h, m = map(int, start.split(":"))
    except ValueError:
        return None
    t = (h * 60 + m + round(sec / 60)) % 1440
    return f"{t // 60:02d}:{t % 60:02d}"
