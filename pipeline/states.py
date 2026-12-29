"""Garmin's own analyses, which appear after about three weeks of nights: HRV status, the sleep
window, health status, training status, recovery time and what charged or drained the energy.

fetch_states() keeps them by date in state/extras.enc, so earlier days have them too. states() turns
one day into words. As in advice.py, every sentence is a rule over her own numbers.
"""
from datetime import date, datetime, timedelta

from .model import MONTHS, fnum, g, hm, num, plural, whole
from .plan import clock

KEEP = 60
SPAN = 27  # Garmin gives at most 28 days at once

HRV_WORD = {"BALANCED": ("Збалансований", "good"), "UNBALANCED": ("Незбалансований", "warn"),
            "LOW": ("Низький", "warn"), "POOR": ("Дуже низький", "warn")}
HRV_WAS = {"BALANCED": "збалансованим", "UNBALANCED": "незбалансованим", "LOW": "низьким", "POOR": "дуже низьким"}
ALIGN_WORD = {"ALIGNED": ("Збігається", "good"), "BEHIND": ("Пізніше за вікно", "warn"), "AHEAD": ("Раніше за вікно", "warn")}
TRAIN = {
    "DETRAINING": ("Форма знижується", "sleep", "Garmin бачить, що тренувань менше, ніж зазвичай, тож форма потроху знижується."),
    "RECOVERY": ("Відновлення", "good", "Навантаження легше, ніж зазвичай, і тіло встигає відновитися."),
    "MAINTAINING": ("Форма тримається", "good", "Навантаження вистачає, щоб тримати форму."),
    "PRODUCTIVE": ("Форма зростає", "good", "Навантаження вдале, і форма зростає."),
    "PEAKING": ("Пік форми", "good", "Форма зараз найкраща. Такий стан зазвичай триває недовго."),
    "OVERREACHING": ("Забагато навантаження", "warn", "Навантаження дуже високе, і тілу потрібен відпочинок."),
    "UNPRODUCTIVE": ("Навантаження без користі", "warn", "Навантаження достатнє, але форма знижується. Найчастіше бракує сну або відпочинку."),
    "STRAINED": ("Тіло перевтомлене", "warn", "Тіло не встигає відновлюватися після навантаження."),
    "PAUSED": ("Пауза", "", "У Garmin Connect оцінку тренувань поставлено на паузу."),
}
TRAIN_TIPS = {
    "DETRAINING": ["Коротка перерва не страшна. Щоб повернути форму, почни з 2–3 легких тренувань на тиждень.",
                   "Записуй прогулянки й тренування в Garmin Connect: рух без запису сюди не рахується."],
    "RECOVERY": ["Коли відчуєш, що сил знову багато, повертай звичні тренування."],
    "MAINTAINING": ["Щоб форма зростала, додай одне трохи довше або інтенсивніше тренування на тиждень."],
    "PRODUCTIVE": ["Продовжуй так само й залишай легкі дні між важкими."],
    "PEAKING": ["Гарний час для найважчого тренування. Після нього дай собі кілька легких днів."],
}
REST_TIPS = ["Кілька днів обирай легкі прогулянки замість важких тренувань.", "Лягай раніше: сон зараз допоможе найбільше."]
READY = {
    "BOOSTED_BY_LIGHTER_TRAINING": "Оцінку підняли легші дні без важких тренувань.",
    "EXCELLENT_RECOVERY": "Тіло чудово відновилося.", "WELL_RECOVERED": "Тіло добре відновилося.",
    "RECOVERED_AND_READY": "Тіло відновилося й готове до руху.", "RESTED_AND_READY": "Ти відпочила й готова до руху.",
    "READY_FOR_ACTION": "Тіло готове до активного дня.", "GOOD_SLEEP_HISTORY": "Оцінку підняли добрі ночі за останній тиждень.",
    "GOOD_SLEEP_LAST_NIGHT": "Оцінку підняв добрий сон минулої ночі.", "BOOSTED_BY_GOOD_SLEEP": "Оцінку підняв добрий сон минулої ночі.",
    "ENERGIZING_NAP": "Сил додав денний сон.", "IMPROVED_BY_NAPPING": "Сил додав денний сон.", "BOOSTED_BY_NAPPING": "Сил додав денний сон.",
    "TAKE_IT_EASY": "Garmin радить не перевантажуватися.", "TIME_TO_RECHARGE": "Garmin радить відпочити й набратися сил.",
    "FIND_TIME_TO_RELAX": "Garmin радить знайти час на спокій.", "FOCUS_ON_SLEEP_PATTERNS": "Найбільше допоможе рівніший режим сну.",
    "FOCUS_ON_ENERGY_LEVELS": "Garmin радить поберегти сили.",
}
EVENT = {"SLEEP": "Сон", "NAP": "Денний сон", "RECOVERY": "Відпочинок", "STRESS": "Стрес", "ACTIVITY": "Тренування"}
HEALTH = (("HRV", "HRV", "мс", 0), ("HR", "пульс уві сні", "уд/хв", 0), ("RESPIRATION", "дихання", "вд/хв", 1),
          ("SKIN_TEMP_C", "температура шкіри", "°C", 1), ("SPO2", "кисень у крові", "%", 0))


def day_name(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]}"


# ---------------------------------------------------------------- Garmin's answers, by date

def p_hrv(raw):
    out = {}
    for s in (raw or {}).get("hrvSummaries") or []:
        b = s.get("baseline") or {}
        out[s["calendarDate"]] = {"w": num(s.get("weeklyAvg")), "n": num(s.get("lastNightAvg")), "s": s.get("status"),
                                  "lo": num(b.get("balancedLow")), "hi": num(b.get("balancedUpper"))}
    return out


def _local_min(ms):
    """Minutes from midnight of a local timestamp."""
    return None if not num(ms) else int(num(ms) // 60000 % 1440)


def p_window(raw):
    out = {}
    for r in raw or []:
        v = r.get("values") or {}
        a, b = fnum(v.get("sleepAlignmentOswStart")), fnum(v.get("sleepAlignmentOswEnd"))
        out[r["calendarDate"]] = {"s": v.get("sleepAlignmentStatus"), "win": None if a is None or b is None else [int(a), int(b)],
                                  "slept": [_local_min(v.get("localSleepStartTimeInMillis")), _local_min(v.get("localSleepEndTimeInMillis"))]}
    return out


def p_train(raw):
    out = {}
    for rows in ((raw or {}).get("reportData") or {}).values():
        for r in rows or []:
            a = r.get("acuteTrainingLoadDTO") or {}
            out[r["calendarDate"]] = {"p": r.get("trainingStatusFeedbackPhrase"), "a": fnum(a.get("dailyTrainingLoadAcute")),
                                      "lo": fnum(a.get("minTrainingLoadChronic")), "hi": fnum(a.get("maxTrainingLoadChronic"))}
    return out


def p_ready(raw):
    """The newest reading of each day."""
    out = {}
    for r in sorted(raw or [], key=lambda r: r.get("timestampLocal") or ""):
        if r.get("score") is not None:
            out[r["calendarDate"]] = {"at": (r.get("timestampLocal") or "")[:16], "rest": fnum(r.get("recoveryTime")), "p": r.get("feedbackShort")}
    return out


def p_age(raw):
    return {r["calendarDate"]: round(fnum(g(r, "values", "fitnessAge")), 1) for r in raw or [] if fnum(g(r, "values", "fitnessAge"))}


def p_events(raw):
    out = []
    for x in raw or []:
        e = x.get("event") or {}
        v, long = fnum(e.get("bodyBatteryImpact")), num(e.get("durationInMilliseconds"))
        if e.get("eventType") not in EVENT or not e.get("eventStartTimeGmt") or v is None or not long:
            continue
        a = datetime.fromisoformat(e["eventStartTimeGmt"][:19]) + timedelta(milliseconds=e.get("timezoneOffset") or 0)
        b = a + timedelta(milliseconds=long)
        out.append({"k": e["eventType"], "from": a.isoformat(timespec="minutes"), "to": b.isoformat(timespec="minutes"), "v": round(v)})
    return sorted(out, key=lambda e: e["from"])


def p_health_days(raw):
    out = {}
    for d in raw or []:
        m = {x.get("type"): x for x in d.get("metrics") or []}
        row = {}
        for typ, _, _, _ in HEALTH:
            x = m.get(typ) or {}
            v, lo, hi = fnum(x.get("value")), fnum(x.get("baselineLowerLimit")), fnum(x.get("baselineUpperLimit"))
            if v is not None and lo is not None and hi is not None and hi > lo:
                row[typ] = [v, lo, hi]
        if d.get("calendarDate"):
            out[d["calendarDate"]] = row
    return out


def join(old, new):
    both = {**(old or {}), **(new or {})}
    return {d: both[d] for d in sorted(both)[-KEEP:]}


def sections(call, out, iso, health):
    """What fetch_extras() should run; every part may fail on its own."""
    t, start = iso(0), iso(-SPAN)

    def events():
        have = out.get("energy_days") or {}
        return join(have, {d: p_events(call("get_body_battery_events", d)) for d in (iso(-n) for n in range(SPAN, -1, -1)) if d not in have or d >= iso(-2)})

    return {
        "hrv_days": lambda: join(out.get("hrv_days"), p_hrv(call("get_hrv_data_range", start, t))),
        "window_days": lambda: join(out.get("window_days"), p_window(call("get_sleep_daily", start, t))),
        "train_days": lambda: join(out.get("train_days"), p_train(call("get_weekly_training_status", start, t))),
        "ready_days": lambda: join(out.get("ready_days"), p_ready(call("get_training_readiness_range", start, t))),
        "age_days": lambda: join(out.get("age_days"), p_age(call("get_fitness_age_daily", start, t))),
        "health_days": lambda: join(out.get("health_days"), p_health_days(health())),
        "energy_days": events,
    }


# ---------------------------------------------------------------- one night slept in two parts

def split_nights(days, body) -> None:
    """When she wakes up and falls asleep again, Garmin may keep only the last part of the night. The energy
    events still have the first one. Safe to run again."""
    log = (body or {}).get("energy_days") or {}
    for d in days:
        s = d["sleep"]
        s["split"] = None
        if not s.get("total") or not s.get("start"):
            continue
        start = datetime.fromisoformat(f"{d['date']}T{s['start']}")
        if start.hour >= 18:
            start -= timedelta(days=1)
        for e in log.get(d["date"]) or []:
            a, b = datetime.fromisoformat(e["from"]), datetime.fromisoformat(e["to"])
            if e["k"] == "SLEEP" and b <= start - timedelta(minutes=10) and (b - a).total_seconds() >= 3600 and start - a < timedelta(hours=14):
                s["split"] = {"from": a.strftime("%H:%M"), "to": b.strftime("%H:%M"), "min": round((b - a).total_seconds() / 60)}
                break


# ---------------------------------------------------------------- one day in words

def _upto(rows, iso, n=14):
    """The last n dated rows up to this day, oldest first."""
    return [(d, rows[d]) for d in sorted(rows or {}) if d <= iso][-n:]


def _fresh(rows, iso):
    """The row of this day, or of the day before while the new night has not arrived yet."""
    last = _upto(rows, iso, 1)
    return last[0] if last and last[0][0] >= (date.fromisoformat(iso) - timedelta(days=1)).isoformat() else None


def _span(lo, hi):
    return f"{round(lo)}–{round(hi)}"


def hrv_state(body, iso):
    rows = [(d, r) for d, r in _upto(body.get("hrv_days"), iso) if r.get("w")]
    if not rows or rows[-1][0] < (date.fromisoformat(iso) - timedelta(days=1)).isoformat():
        return None
    d, r = rows[-1]
    series = [{"d": d, "w": r["w"], "n": r["n"], "lo": r["lo"], "hi": r["hi"]} for d, r in rows]
    if r["s"] not in HRV_WORD or not r["lo"]:
        return {"wait": True, "series": series}
    word, tone = HRV_WORD[r["s"]]
    now = f"Середній HRV за останні 7 ночей — {round(r['w'])} мс."
    norm = f"твоєю нормою, {_span(r['lo'], r['hi'])} мс"
    tips = ["На кілька днів обери легші тренування й лягай раніше.", "Якщо стан не повертається довше ніж тиждень або ти погано почуваєшся, порадься з лікарем."]
    if r["s"] == "BALANCED":
        now += f" Це в межах твоєї норми, {_span(r['lo'], r['hi'])} мс: тіло встигає відновлюватися."
        tips = ["Тримай той самий ритм: сталий час сну допомагає HRV найбільше."]
    elif r["s"] == "UNBALANCED" and r["w"] > r["hi"]:
        now += f" Це вище за твою норму, {_span(r['lo'], r['hi'])} мс. Часто це добрий знак, але після різкого збільшення навантаження тіло так само посилено відновлюється."
        tips = ["Якщо останніми днями було багато тренувань, додай легкий день."]
    elif r["s"] == "POOR":
        now += " Це нижче, ніж зазвичай буває у твоєму віці. Тілу зараз потрібен відпочинок."
    else:
        now += f" Це нижче за твою норму, {_span(r['lo'], r['hi'])} мс: тілу бракує відпочинку."
    run = 1
    while run < len(rows) and rows[-run - 1][1]["s"] == r["s"]:
        run += 1
    was = rows[-run - 1] if run < len(rows) and rows[-run - 1][1]["s"] in HRV_WAS else None
    if run > 1:
        now += f" Так уже {run} {plural(run, 'день', 'дні', 'днів')} поспіль" + (f", а {day_name(was[0])} стан був {HRV_WAS[was[1]['s']]}." if was else ".")
    elif was:
        now += f" Ще {day_name(was[0])} стан був {HRV_WAS[was[1]['s']]}."
    return {"word": word, "tone": tone, "line": f"{round(r['w'])} мс, норма {_span(r['lo'], r['hi'])}", "now": now, "tips": tips,
            "w": r["w"], "lo": r["lo"], "hi": r["hi"], "series": series}


def _off(a, b):
    """Minutes from b to a around the clock: positive when a is later."""
    return (a - b + 720) % 1440 - 720


def align(body, iso, live=True):
    got = _fresh(body.get("window_days"), iso)
    if not got or not got[1].get("win") or None in got[1]["slept"]:
        return None
    r, (a, b), (x, y) = got[1], got[1]["win"], got[1]["slept"]
    kind = r["s"] if r["s"] in ALIGN_WORD else "BEHIND" if _off(x, a) + _off(y, b) > 0 else "AHEAD"
    word, tone = ALIGN_WORD[kind]
    night = ("Минулої ночі" if live else "Цієї ночі") if got[0] == iso else f"У ніч на {day_name(got[0])}"
    now = f"Твоє найкраще вікно сну — з {clock(a)} до {clock(b)}. {night} ти спала з {clock(x)} до {clock(y)}"
    if kind == "ALIGNED":
        now += ", і Garmin вважає, що це добре збігається з твоїм внутрішнім годинником."
        tips = ["Лягай і вставай приблизно в цей самий час, навіть у вихідні."]
    else:
        side, sign = ("пізніше", 1) if kind == "BEHIND" else ("раніше", -1)
        parts = [f"{verb} на {hm(sign * v)} {side}" for verb, v in (("заснула", _off(x, a)), ("прокинулася", _off(y, b))) if sign * v >= 10]
        now += (": " + " і ".join(parts) if parts else "") + "."
        tips = [f"Рухайся до вікна потроху: лягай щодня на 15 хвилин {'раніше' if sign > 0 else 'пізніше'}, ніж учора."]
        tips.append("Після пробудження відсунь штори або вийди надвір: ранкове світло зсуває внутрішній годинник раніше." if sign > 0 else
                    "Увечері побудь довше при світлі: воно зсуває внутрішній годинник пізніше.")
    nights = [(d, n) for d, n in _upto(body.get("window_days"), iso, 7) if n.get("win") and None not in n["slept"]]
    hit = sum(n["s"] == "ALIGNED" for _, n in nights)
    if len(nights) >= 3:
        now += f" За останні {len(nights)} {plural(len(nights), 'ніч', 'ночі', 'ночей')} сон збігся з вікном {hit} {plural(hit, 'раз', 'рази', 'разів')}." if hit else \
            f" За останні {len(nights)} {plural(len(nights), 'ніч', 'ночі', 'ночей')} збігів із вікном не було."
    return {"word": word, "tone": tone, "line": f"вікно {clock(a)}–{clock(b)}", "now": now, "tips": tips, "win": [a, b],
            "nights": [{"d": d, "a": n["slept"][0], "b": n["slept"][1], "win": n["win"], "ok": n["s"] == "ALIGNED"} for d, n in nights]}


def train(body, iso, days):
    rows = _upto(body.get("train_days"), iso, 28)
    if not rows or rows[-1][0] < (date.fromisoformat(iso) - timedelta(days=1)).isoformat():
        return None
    key = lambda r: next((k for k in TRAIN if (r.get("p") or "").startswith(k)), None)
    r = rows[-1][1]
    k, load = key(r), [{"d": d, "a": x["a"], "lo": x["lo"], "hi": x["hi"]} for d, x in rows if x["a"] is not None]
    out = {"load": load}
    if not k:
        return {**out, "wait": True}
    word, tone, now = TRAIN[k]
    run = 1
    while run < len(rows) and key(rows[-run - 1][1]) == k:
        run += 1
    if run < len(rows):
        now += f" Такий статус {'тримається з' if run > 1 else 'з’явився'} {day_name(rows[-run][0])}."
    if r["a"] is not None and r["lo"] and r["hi"]:
        now += f" Навантаження за останні дні — {round(r['a'])}, а твоя звична зона — {_span(r['lo'], r['hi'])}."
    last = next((d for d in reversed(days) if d["date"] <= iso and any(a.get("key") not in ("breathwork", "meditation") for a in d.get("acts") or [])), None)
    if k == "DETRAINING" and last:
        now += f" Останнє записане тренування було {day_name(last['date'])}."
    return {**out, "word": word, "tone": tone, "line": f"{'так з' if run > 1 else 'з’явився'} {day_name(rows[-run][0])}" if run < len(rows) else "", "now": now,
            "tips": TRAIN_TIPS.get(k, [] if k == "PAUSED" else REST_TIPS)}


def load_now(tr, live=True):
    """Words for the load itself: where it stands against her usual zone."""
    r = (tr or {}).get("load") or []
    r = r[-1] if r else None
    if not r or not r["lo"] or not r["hi"]:
        return None
    zone, v = _span(r["lo"], r["hi"]), round(r["a"])
    is_ = f"Зараз навантаження {v}" if live else f"Навантаження за останні дні було {v}"
    if v < r["lo"]:
        return {"word": "Нижче зони", "tone": "sleep", "now": f"{is_}, а твоя звична зона — {zone}. Тіло відпочиває, але якщо так довго, форма потроху знижується.",
                "tips": ["Повертайся поступово: спершу легкі тренування, потім довші.", "Сюди входять лише записані тренування. Звичайна ходьба без запису не рахується."]}
    if v > r["hi"]:
        return {"word": "Вище зони", "tone": "warn", "now": f"{is_}, а твоя звична зона — {zone}. Це більше, ніж тіло звикло, тож зростає ризик перевтоми.",
                "tips": ["Додай один-два легкі дні, перш ніж знову тренуватися важко."]}
    return {"word": "У зоні", "tone": "good", "now": f"{is_}, і це в межах твоєї звичної зони, {zone}: форма тримається або зростає без перевантаження.", "tips": []}


def health(body, iso):
    got = _fresh(body.get("health_days"), iso)
    if not got or not got[1]:
        return None
    dec = lambda v, n: (f"{abs(v):.{n}f}".replace(".", ","), "−" if v < 0 else "")
    text = lambda v, n: "".join(reversed(dec(v, n)))
    out, n = [], len(got[1])
    for typ, name, unit, k in HEALTH:
        if typ in got[1]:
            v, lo, hi = got[1][typ]
            if v < lo or v > hi:
                out.append(f"{name} {text(v, k)} {unit} ({'вище' if v > hi else 'нижче'}, зазвичай від {text(lo, k)} до {text(hi, k)})")
    have = [name for typ, name, _, _ in HEALTH if typ in got[1]]
    names = ", ".join(have[:-1]) + (" і " if len(have) > 1 else "") + have[-1]
    if not out:
        return {"word": "Усе в нормі", "tone": "good", "line": f"{n} {plural(n, 'нічний показник', 'нічні показники', 'нічних показників')}",
                "now": f"{names[0].upper()}{names[1:]} — усе в межах твоєї звичної норми.", "tips": []}
    return {"word": f"Поза нормою: {len(out)}", "tone": "warn", "line": f"із {n} нічних показників", "now": f"Поза твоєю нормою: {'; '.join(out)}.",
            "tips": ["Кілька показників одразу можуть означати втому або початок хвороби: відпочинь і поспостерігай за собою." if len(out) > 1 else
                     "Один показник поза межами буває й після звичайної поганої ночі. Подивися, чи повернеться він завтра."]}


def recovery_time(body, iso, now=None):
    """When the body is fully recovered from training. now is the live moment, None for an earlier day."""
    r = (body.get("ready_days") or {}).get(iso)
    if not r or r.get("rest") is None or not r.get("at"):
        return None
    end = datetime.fromisoformat(r["at"]) + timedelta(minutes=r["rest"])
    seen = now.replace(tzinfo=None) if now else datetime.fromisoformat(iso) + timedelta(days=1)
    why = READY.get(r.get("p")) or ""
    if end <= seen:
        return {"word": "Завершено", "now": f"{why} Час відновлення після тренувань уже минув.".strip()}
    left = (end - seen).total_seconds() / 60 if now else r["rest"]
    when = f"{'сьогодні' if end.date() == seen.date() else day_name(end.date().isoformat())} близько {clock(round((end.hour * 60 + end.minute) / 30) * 30)}"
    return {"word": hm(left) if left < 60 else f"{round(left / 60)} год", "now": f"{why} Після тренувань тіло повністю відновиться {when}. До того часу обирай щось легке.".strip()}


def energy(body, iso):
    return [{"k": e["k"], "n": EVENT[e["k"]], "from": e["from"][11:], "to": e["to"][11:], "v": e["v"]} for e in (body.get("energy_days") or {}).get(iso) or []]


def states(body, iso, days, now=None) -> dict:
    """now is the live moment (Kyiv time); None for an earlier day."""
    body, yday = body or {}, (date.fromisoformat(iso) - timedelta(days=1)).isoformat()
    tr = train(body, iso, days)
    out = {"hrv_state": hrv_state(body, iso), "align": align(body, iso, bool(now)), "health": health(body, iso), "train": tr, "load": load_now(tr, bool(now)),
           "ready": recovery_time(body, iso, now), "energy": {"today": energy(body, iso), "yday": energy(body, yday) if now else []},
           "ages": [a for _, a in _upto(body.get("age_days"), iso, SPAN + 1)]}
    return whole({k: v for k, v in out.items() if v})
