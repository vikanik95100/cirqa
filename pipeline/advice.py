"""The morning analysis: how she is today, what is worth doing, and what every number means.

Written by rules, not by the AI. The free model explained the numbers wrongly (a higher
pulse and a lower HRV as normal for the follicular phase, when it is the other way round;
VO2 max 37.4 as "good") and offered ten unrelated tips a day. Here every sentence follows
from her own numbers, so it is also right for earlier days and the moment a night arrives.

"Yesterday" is the last finished day: today's steps and stress are still being counted.
"""
from datetime import date, timedelta
from statistics import mean

from .model import DAY_ON, hm, plural, quiet_text, reasons_text, recovery_parts, score_reasons, whole, worn
from .plan import asleep_at, clock
from .states import day_name

NIGHTS_FOR_NORM = 5
# Garmin's table for women (The Cooper Institute): fair, good, excellent, superior
VO2_WOMEN = {20: (36.1, 39.5, 43.9, 49.6), 30: (34.4, 37.8, 42.4, 47.4), 40: (33, 36.3, 39.7, 45.3),
             50: (30.1, 33, 36.7, 41.1), 60: (27.5, 30, 33, 37.8), 70: (25.9, 28.1, 30.9, 36.7)}
VO2_WORD = ("низько", "задовільно", "добре", "відмінно", "чудово")
NEXT_PHASE = {"Менструація": "почнеться фолікулярна фаза", "Фолікулярна фаза": "почнеться фертильне вікно",
              "Фертильне вікно": "почнеться лютеїнова фаза", "Лютеїнова фаза": "почнеться менструація"}
UP = {"sleep": "сон", "hrv": "високий HRV", "rhr": "низький пульс у спокої", "bb": "запас енергії"}
DOWN = {"sleep": "слабкий сон", "hrv": "нижчий, ніж зазвичай, HRV", "rhr": "вищий, ніж зазвичай, пульс у спокої", "bb": "малий запас енергії зранку"}


def num(v) -> str:
    return f"{round(v):,}".replace(",", "\u00a0")


def dec(v) -> str:
    return f"{v:.1f}".replace(".", ",").removesuffix(",0")


def avg3(vals):
    """The mean, or None when fewer than three days have the number."""
    v = [x for x in vals if x is not None]
    return mean(v) if len(v) >= 3 else None


def _versus(v, avg, near) -> str:
    """How a number stands against the week; empty when there is nothing to compare with."""
    if avg is None:
        return ""
    if abs(v - avg) <= near:
        return "приблизно як у середньому за тиждень"
    return f"{'вище' if v > avg else 'нижче'}, ніж у середньому за тиждень ({num(avg)})"


class Day:
    def __init__(self, app, days, past=False):
        self.past = past
        self.t, self.x, self.m = app["today"], app.get("extra") or {}, app.get("more") or {}
        self.day, self.plan = days[-1], app.get("plan")
        self.date = date.fromisoformat(self.day["date"])
        since = (self.date - timedelta(days=7)).isoformat()
        self.before = [d for d in days[:-1] if worn(d)]
        self.week = [d for d in self.before if d["date"] >= since]
        self.yday = next((d for d in self.week if d["date"] == (self.date - timedelta(days=1)).isoformat()), {})
        self.slept = self.day["sleep"].get("total")
        sx = self.day.get("sleep_x") or {}
        self.need = sx.get("need")
        self.quiet = self.day["sleep"].get("quiet")  # the band has probably missed a part of this night
        self.split = self.day["sleep"].get("split")  # Garmin kept only the second part of the night
        self.states = app.get("states") or {}
        self.steps_avg = app["trends"]["7"]["steps_avg"]  # the same number as on the Movement screen
        self.luteal = (self.x.get("cycle") or {}).get("phase") == "Лютеїнова фаза"

    def norm(self, key):
        v = [d[key] for d in self.before[-28:] if d.get(key) is not None]
        return mean(v) if len(v) >= NIGHTS_FOR_NORM else None

    def intensity_week(self, today=True):
        """Minutes since Monday as of this day: for days fetched later Garmin gives the whole week.
        Without today the number stays the same until midnight."""
        got, monday = self.m.get("int_week"), (self.date - timedelta(days=self.date.weekday())).isoformat()
        if today and not self.past:
            return got
        own = sum((d.get("int_mod") or 0) + 2 * (d.get("int_vig") or 0) for d in [*self.week, *([self.day] if today else [])] if d["date"] >= monday)
        return got if got is None else min(got, own)

    @property
    def short(self):
        """At least an hour and a half less sleep than she needed."""
        return bool(self.slept and self.need and self.need - self.slept >= 90 and not self.quiet)

    def enough(self):
        return None if not self.slept or not self.need or self.quiet else self.slept >= self.need - 15


def recovery(D):
    r = D.t.get("recovery")
    if r is None or not D.slept:
        return None
    state = "сил вистачає, хоч сну й бракувало" if r >= 67 and D.short else "тіло добре відпочило" if r >= 67 else "тіло відпочило, але не повністю" if r >= 34 else "тілу потрібен відпочинок"
    vs = _versus(r, avg3(d.get("recovery") for d in D.week), 4)
    now = f"Сьогодні {r} зі 100: {state}." + (f" Це {vs}." if vs else "")
    why = _why(D)
    tip = ("Сил вистачає, але сну було замало: обери легке або помірне тренування." if r >= 67 and D.short else
           "Якщо планувала тренування, сьогодні для нього добрий день." if r >= 67 else
           "Підійдуть прогулянка або легке тренування, а важке краще відкласти." if r >= 34 else
           "Обійдися сьогодні без важких тренувань: вистачить спокійної прогулянки.")
    return "good" if r >= 67 else "ok" if r >= 34 else "attention", now + (f" {why}" if why else ""), [tip]


def _why(D) -> str:
    """What raised and what lowered the recovery score most, by its own formula."""
    p = [(w * (s - 60), k) for k, w, s in recovery_parts(D.day, D.before)]
    if len(p) < 3:
        return ""
    (hi, up), (lo, down) = max(p), min(p)
    score = D.t.get("sleep_score") or 0
    good = ("якісний, хоч і короткий, сон" if score >= 80 else "сон, хоч і короткий") if up == "sleep" and D.enough() is False else UP[up]
    a = f"найбільше допоміг {good}" if hi >= 3 else ""
    base = D.norm("hrv")
    slight = "трохи " if down == "hrv" and base and D.day["hrv"] >= 0.85 * base else ""
    b = f"знизив оцінку {'короткий запис сну' if down == 'sleep' and D.quiet else slight + DOWN[down]}" if lo <= -3 else ""
    s = ", а ".join(x for x in (a, b) if x)
    return s[:1].upper() + s[1:] + "." if s else ""


SLEEP_TIP = {
    "Глибокий сон": "Глибокому сну допомагають прохолодна темна кімната і сталий час засинання.",
    ("REM", -1): "REM-сну найбільше під ранок, тож він першим страждає, коли ніч коротка.",
    ("REM", 1): "REM-сну найбільше вранці, тож коли лягаєш пізно і спиш довго, його частка росте. Допоможе рівніший час засинання.",
    "Стрес уві сні": "Стрес уві сні піднімають пізня важка їжа, спека в кімнаті й напружений вечір.",
    "Пробудження": "Перед сном провітри кімнату і прибери світло й сповіщення телефона.",
    "Неспокій": "Перед сном провітри кімнату і прибери світло й сповіщення телефона.",
}


def sleep(D):
    s = D.t.get("sleep_score")
    if not s or not D.slept:
        return None
    if D.quiet:
        return "unknown", f"{quiet_text(D.day)} Оцінка {round(s)} зі 100 враховує лише записаний час.", ["Час сну можна виправити в Garmin Connect." if D.split else "Якщо ти заснула раніше, час сну можна виправити в Garmin Connect."]
    now = f"Ти спала {hm(D.slept)}, оцінка {round(s)} зі 100."
    if D.need:
        gap = D.slept - D.need
        now += (" Це з запасом закриває твою потребу у сні." if gap >= 60 else " Цього вистачило." if gap >= -15 else
                f" До твоєї потреби бракувало {hm(-gap)}.")
    tips, why = [], score_reasons(D.day)
    if D.enough() is False:
        tips.append("Сьогодні ляж раніше: час підказує «План на ніч».")
    if why:
        now += " " + reasons_text(D.day)
    for p in why:
        tip = SLEEP_TIP.get((p["name"], p["off"])) or SLEEP_TIP.get(p["name"])
        if tip and tip not in tips:
            tips.append(tip)
            break
    r = _spread(D)
    if r:
        tips.append(f"За тиждень ти засинала в дуже різний час: від {r[0]} до {r[1]}. Рівніший графік покращує сон найпомітніше.")
    return "good" if s >= 80 else "ok" if s >= 60 else "attention", now, tips[:2]


def _spread(D):
    v = [asleep_at(d) for d in [*D.week[-6:], D.day] if d["sleep"].get("total") and asleep_at(d) is not None]
    return (clock(min(v)), clock(max(v))) if len(v) >= 4 and max(v) - min(v) >= 150 else None


def hrv(D):
    v, base = D.day.get("hrv"), D.norm("hrv")
    if not v:
        return None
    now = f"Минулої ночі HRV був {round(v)} мс."
    if base is None:
        return "unknown", now + " Твоє звичне значення ще визначається: для нього потрібно кілька ночей.", []
    diff = (v - base) / base
    if diff > 0.05:
        return "good", f"{now} Це вище за твоє середнє ({round(base)}): добрий знак, тіло відновлюється.", []
    if diff >= -0.05:
        return "good", f"{now} Це твій звичний рівень.", []
    word = "трохи нижче" if diff >= -0.15 else "нижче" if diff >= -0.3 else "помітно нижче"
    now += f" Це {word} за твоє середнє ({round(base)})."
    if diff >= -0.15:
        return "good", now + " Такі коливання між ночами звичайні.", []
    if D.luteal:
        now += " У лютеїновій фазі HRV часто нижчий."
    return "ok" if diff >= -0.3 else "attention", now, ["Одна ніч ще нічого не означає. Якщо HRV низький кілька ночей поспіль, зменш навантаження й більше спи."]


def rhr(D):
    v, base, odd = D.day.get("rhr"), D.norm("rhr"), D.day.get("rhr_odd")
    if odd:
        return "unknown", (f"Garmin показує {round(odd)}, але це схоже на збій датчика: твоє середнє — {round(base)}, а найнижчий пульс уві сні був "
                           f"{round(D.day['sleep']['min_hr'])}. У відновлення це число не входить."), []
    if not v:
        return None
    now = f"Пульс у спокої {round(v)} {plural(round(v), 'удар', 'удари', 'ударів')} за хвилину."
    if base is None:
        return "unknown", now + " Твоє звичне значення ще визначається: для нього потрібно кілька ночей.", []
    diff = round(v) - round(base)
    if diff <= -3:
        return "good", f"{now} Це нижче за твоє середнє ({round(base)}): тіло добре відпочило.", []
    if diff <= 2:
        return "good", f"{now} Це твій звичний рівень.", []
    now += f" Це на {diff} {plural(diff, 'удар', 'удари', 'ударів')} вище за твоє середнє."
    if D.luteal:
        now += " У лютеїновій фазі він часто трохи вищий."
    return "ok" if diff < 5 else "attention", now, ["Якщо він тримається високим кілька днів, дай собі легші дні."]


def level(v) -> str:
    """Garmin's own scale, as in the app's explanation of stress."""
    return "дуже низькому" if v <= 25 else "низькому" if v <= 50 else "середньому" if v <= 75 else "високому"


def stress(D):
    v = D.yday.get("stress")
    if v is None:
        return None
    avg = avg3(d.get("stress") for d in D.week if d is not D.yday)
    now = f"Учора стрес тіла тримався на {level(v)} рівні: {round(v)} зі 100."
    if avg is not None:
        now += f" Середнє за кілька попередніх днів — {round(avg)}."
    tips = ["Зроби сьогодні дві паузи по 5 хвилин: вдих 4 секунди, видих 6 секунд."] if v > 50 else []
    return "good" if v <= 40 else "ok" if v <= 50 else "attention", now, tips


def energy(D):
    v = D.day.get("bb_wake")
    if v is None or not D.slept:
        return None
    vs = _versus(v, avg3(d.get("bb_wake") for d in D.week), 5)
    now = f"Ти прокинулася із запасом сил {round(v)} зі 100." + (f" Це {vs}." if vs else "")
    tips = ["Сил сьогодні менше, тож найважливіше зроби спочатку, а решту дня залиш легшою."] if v < 50 else []
    return "good" if v >= 70 else "ok" if v >= 50 else "attention", now, tips


def steps(D):
    v, goal = D.yday.get("steps"), D.yday.get("step_goal") or D.t.get("step_goal")
    if not v or not goal:
        return None
    avg = D.steps_avg
    now = f"Учора ти пройшла {num(v)} {plural(round(v), 'крок', 'кроки', 'кроків')}: " + (
        "ціль виконано." if v >= goal else f"це {round(100 * v / goal)}% від цілі ({num(goal)}).")
    if avg:
        now += f" За останні дні в середньому виходить {num(avg)} на день."
    return "good" if v >= goal else "ok", now, []


def intensity(D):
    v, goal = D.intensity_week(), D.m.get("int_goal")
    if v is None or not goal:
        return None
    now = f"Цього тижня вже є {round(v)} хв інтенсивності з {round(goal)}."
    left = 7 - D.date.weekday()  # today included
    if v >= goal:
        return "good", now + " Тижневу ціль виконано.", []
    per = round((goal - v) / left)
    now += f" До неділі залишилося {round(goal - v)} хв, це приблизно {per} хв на день." if left > 1 else f" До цілі залишилося {round(goal - v)} хв."
    return "good" if v >= goal * (8 - left) / 7 else "ok", now, []


def activity(D):
    a, b = steps(D), intensity(D)
    if not a and not b:
        return None
    return (a or b)[0], " ".join(x[1] for x in (a, b) if x), []


def vo2(D):
    v, age = D.x.get("vo2"), D.m.get("age")
    if not v or not age:
        return None
    scale = VO2_WOMEN[min(70, max(20, int(age) // 10 * 10))]
    i = sum(v >= s for s in scale)
    now = f"Твій VO₂ max — {dec(v)}. За шкалою Garmin для жінок твого віку це «{VO2_WORD[i]}»."
    if i < 4:
        gap = scale[i] - v
        now += f" До рівня «{VO2_WORD[i + 1]}» ({dec(scale[i])}) " + ("залишилося зовсім трохи." if gap <= 1 else f"бракує {dec(gap)}.")
    at = D.x.get("vo2_at")
    if at and (D.date - date.fromisoformat(at)).days >= 14:
        now += f" Ця оцінка від {day_name(at)}: Garmin оновить її після швидкої прогулянки або бігу надворі, записаних як тренування."
    return "good" if i >= 2 else "ok" if i else "attention", now, []


def fit_age(D):
    v, age, goal = D.m.get("fit_age"), D.m.get("age"), D.m.get("fit_age_goal")
    if not v or not age:
        return None
    diff = age - v
    now = f"Твоя форма відповідає {dec(v)} року" if v % 1 else f"Твоя форма відповідає {round(v)} {plural(round(v), 'року', 'рокам', 'рокам')}"
    now += (f": це на {dec(diff)} {_years(diff)} менше за справжній вік." if diff >= 0.1 else f": це на {dec(-diff)} {_years(-diff)} більше за справжній вік." if diff <= -0.1 else ": рівно як справжній вік.")
    ages = D.states.get("ages") or []
    if len(ages) >= 10 and abs(ages[0] - v) >= 0.2:
        now += f" За останні тижні він {'зменшився' if v < ages[0] else 'збільшився'} на {dec(abs(ages[0] - v))}: було {dec(ages[0])}."
    if goal and v - goal >= 0.5:
        now += f" Garmin вважає, що ти можеш дійти до {dec(goal)}."
    parts = [p for p in D.m.get("fit_parts") or [] if p.get("goal") and p["name"].startswith("Інтенсивні хв") and p["v"] < 0.8 * p["goal"]]
    tips = [f"Найбільший запас — у інтенсивних хвилинах: зараз {round(parts[0]['v'])} на тиждень, а ціль {round(parts[0]['goal'])}. Додавай їх потроху."] if parts else []
    return "good" if diff >= 0 else "ok", now, tips


def _years(v) -> str:
    return "року" if round(v, 1) % 1 else plural(round(v), "рік", "роки", "років")


def temp(D):
    v = D.day.get("skin_temp")
    if v is None:
        return None
    a, shift = round(abs(v), 1), (D.x.get("temp") or {}).get("shift")
    if a < 0.1:
        now = "Минулої ночі температура шкіри була такою, як зазвичай."
    else:
        now = f"Минулої ночі шкіра була на {dec(a)} °C {'теплішою' if v > 0 else 'прохолоднішою'}, ніж зазвичай."
        if a < 0.5:
            now += " Це звичайне коливання."
        elif v > 0 and (shift or D.luteal):
            now += " Після овуляції так зазвичай і буває."
    if v >= 1:
        return "attention", now, ["Якщо ти погано почуваєшся або так триває кілька ночей, відпочинь і за потреби звернися до лікаря."]
    return "good" if a < 0.5 or (v > 0 and (shift or D.luteal)) else "ok", now, []


def cycle(D):
    c = D.x.get("cycle") or {}
    if not c.get("day"):
        return None
    now, ph = f"Сьогодні {c['day']}-й день циклу" + (f", {c['phase'][:1].lower() + c['phase'][1:]}." if c.get("phase") else "."), c.get("phase")
    n = c.get("to_next")
    if n and ph in NEXT_PHASE:
        now += f" За прогнозом Garmin, через {n} {plural(n, 'день', 'дні', 'днів')} {NEXT_PHASE[ph]}."
    if ph == "Фолікулярна фаза":
        now += " У цій фазі пульс у спокої зазвичай трохи нижчий, а HRV вищий, ніж у другій половині циклу."
    elif ph == "Лютеїнова фаза":
        now += " У цій фазі пульс у спокої часто трохи вищий, а HRV нижчий. Це звично."
    elif ph == "Менструація":
        now += " Якщо сил менше, ніж зазвичай, обирай легший рух."
    return "unknown", now, []


def resp(D):
    v = D.day["sleep"].get("resp")
    base = avg3(d["sleep"].get("resp") for d in D.before[-14:])
    if not v:
        return None
    now = f"Уві сні ти робила {round(v)} {plural(round(v), 'вдих', 'вдихи', 'вдихів')} за хвилину."
    if base is None:
        return "unknown", now, []
    if v - base >= 2.5:
        return "attention", now + f" Це більше, ніж зазвичай ({round(base)}).", ["Якщо так кілька ночей поспіль або ти погано почуваєшся, дай собі відпочити."]
    return "good", now + " Це твій звичний рівень.", []


def readiness(D):
    v, parts = D.m.get("g_ready"), D.m.get("g_ready_parts") or []
    if v is None:
        return None
    now = f"Garmin оцінює твою готовність у {round(v)} зі 100."
    low = min(parts, key=lambda p: p["pct"], default=None)
    if low and low["pct"] < 70:
        now += f" Найслабша складова: {low['name'][:1].lower() + low['name'][1:] if low['name'] != 'HRV' else 'HRV'}."
    if D.states.get("ready"):
        now += " " + D.states["ready"]["now"]
    return "good" if v >= 75 else "ok" if v >= 50 else "attention", now, []


METRICS = (recovery, sleep, hrv, rhr, stress, energy, steps, activity, intensity, vo2, fit_age, temp, cycle, resp, readiness)


def _headline(D) -> str:
    r, prev = D.t["recovery"], D.yday.get("recovery")
    if D.quiet:
        return "Garmin записав лише частину сну" if D.split else "Можливо, записано не весь сон"
    if D.short and r >= 34:
        return "Сили є, але сну замало" if r >= 67 else "Сну замало: бережи сили"
    if r >= 85:
        return "Чудова форма: сил багато"
    if r >= 67:
        return "Тіло добре відпочило"
    if r < 34:
        return "Сьогодні бережи сили"
    if prev is not None and r - prev >= 12:
        return "Сили повертаються"
    if prev is not None and prev - r >= 12:
        return "Сил помітно менше, ніж учора" if prev - r >= 20 else "Сил трохи менше, ніж учора"
    return "Звичайний день: сил вистачає" if r >= 50 else "Спокійніший день піде на користь"


def _summary(D) -> str:
    r, out = D.t["recovery"], []
    ok, gap, score = D.enough(), D.slept - (D.need or D.slept), D.t.get("sleep_score")
    out.append(quiet_text(D.day) if D.quiet else f"Ти спала {hm(D.slept)}: часу вистачило, але сон був слабким (оцінка {round(score)})." if ok and score and score < 60 else
               f"Ти спала {hm(D.slept)}" + (", і цього з запасом вистачило." if ok and gap >= 60 else ", і цього вистачило." if ok else
               f", до потреби бракувало {hm(-gap)}." if ok is False else "."))
    vs = _versus(r, avg3(d.get("recovery") for d in D.week), 4)
    out.append(f"Відновлення {r}" + (f": {vs}." if vs else " зі 100."))
    out.append(_why(D))
    since = (D.date - timedelta(days=2)).isoformat()
    low = min((d for d in D.week if d.get("recovery") is not None and d["date"] >= since), key=lambda d: d["recovery"], default=None)
    if low and low["recovery"] < 34 and r >= 50:
        on = "ще вчора" if low is D.yday else DAY_ON[date.fromisoformat(low["date"]).weekday()]
        out.append(f"{on[:1].upper() + on[1:]} відновлення було лише {low['recovery']}, а зараз тіло вже оговталося.")
    s, k, goal = D.yday.get("stress"), D.yday.get("steps"), D.yday.get("step_goal")
    a = f"стрес тримався на {level(s)} рівні ({round(s)})" if s is not None else ""
    done = bool(k and goal and k >= goal)
    b = "ціль кроків ти виконала" if done else f"кроків вийшло {num(k)}" if k else ""
    if a or b:
        out.append(f"Учора {(', а ' if not done else ', але ' if s is not None and s > 50 else ', і ').join(x for x in (a, b) if x)}.")
    return " ".join(x for x in out if x)


def _focus(D) -> list[dict]:
    r, out = D.t["recovery"], []
    add = lambda title, text: out.append({"title": title, "text": text})
    v, goal = D.intensity_week(today=False), D.m.get("int_goal")
    full = v is not None and goal and v >= goal
    if D.quiet:
        add("Перевір час сну", f"Перша частина ночі, з {D.split['from']} до {D.split['to']}, не потрапила в запис. Час засинання можна виправити в Garmin Connect." if D.split else f"Якщо ти заснула раніше, ніж о {D.day['sleep']['start']}, час можна виправити в Garmin Connect.")
    trained = any(a.get("key") not in ("breathwork", "meditation") for a in D.yday.get("acts") or [])
    if r < 34:
        add("Відпочинь", "Сьогодні без важких тренувань. Якщо хочеться рухатися, вистачить спокійної прогулянки на 20 хвилин.")
    elif r < 67:
        add("Рухайся помірно", "Підійдуть прогулянка або легке тренування. Важке краще залишити на день, коли відновлення буде від 67.")
    elif D.short:
        add("Рухайся помірно", "Сили є, але сну було замало. Найкраще підійдуть прогулянка або легке тренування.")
    elif any(d["recovery"] is not None and d["recovery"] < 34 for d in D.week[-2:]):
        add("Повертайся до руху поступово", "Тіло відновилося, але перед тим були важкі дні. Почни з прогулянки або легкого тренування.")
    elif full:
        add("Рухайся для задоволення", f"Тижневу ціль уже виконано: {round(v)} хв інтенсивності з {round(goal)}. Надолужувати нічого не треба.")
    elif trained:
        add("Слухай себе", "Учора вже було тренування, але тіло відновилося. Можна потренуватися ще раз або просто прогулятися.")
    else:
        add("Добрий день для тренування", "Тіло готове до навантаження" + (f", а до тижневої цілі залишилося {round(goal - v)} хв інтенсивності." if v is not None and goal else "."))
    s, k, kg = D.yday.get("stress"), D.yday.get("steps"), D.t.get("step_goal")
    if s is not None and s > 50:
        add("Дві короткі паузи", f"Учора стрес був {round(s)}. Двічі за день подихай повільно по 5 хвилин: вдих 4 секунди, видих 6 секунд.")
    elif k is not None and kg and k < 0.6 * (D.yday.get("step_goal") or kg) and r >= 34:
        add("Пройдися 20 хвилин", f"Учора руху було мало: {num(k)} {plural(round(k), 'крок', 'кроки', 'кроків')}. Сьогоднішня ціль — {num(kg)}.")
    p, sp = D.plan, _spread(D)
    at = "" if D.past else " Точний час є в картці «План на ніч»."
    if p and p.get("early"):
        add("Ляж трохи раніше", ("Минулої ночі сну бракувало" if p.get("why") == "short" else "Відновлення ще не повне") + ", а сон допоможе найбільше." + at)
    elif sp:
        add("Засинай в один час", f"За тиждень ти засинала від {sp[0]} до {sp[1]}. Рівніший графік помітно покращує сон." + at)
    return out[:3]


def advice(app: dict, days: list[dict], past: bool = False) -> dict:
    """Needs build_app() to have run on these days: it puts the recovery into each of them."""
    D = Day(app, days, past)
    mets = []
    for f in METRICS:
        m = f(D)
        if m:
            mets.append({"key": f.__name__, "status": m[0], "now": m[1], "tips": m[2]})
    out = {"date": app["date"], "metrics": mets, "focus": []}
    if D.t.get("recovery") is None or not D.slept:
        return {**out, "headline": "Чекаю на дані про ніч",
                "summary": "Розбір зʼявиться, коли браслет передасть минулу ніч. Відкрий Garmin Connect на телефоні й дочекайся синхронізації."}
    return whole({**out, "headline": _headline(D), "summary": _summary(D), "focus": _focus(D)})
