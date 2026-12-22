"""Evening summary: how the day went and what to do before bed.

Written by rules, like the morning analysis (advice.py): the AI called a day with
5 765 steps "busy" and told her how she had felt. From FROM o'clock it is made
again by every run, so it follows the newest numbers; earlier days get it from
their full day.
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .advice import Day, avg3, level, num
from .model import hm, plural, whole
from .plan import clock
from .verdict import CALM

KYIV = ZoneInfo("Europe/Kyiv")
FROM = 22  # she goes to bed about 2, so there is time left to act on it
SYNCED_AFTER = 19

IDEAS = [  # one per evening in turn
    ("Приглуши світло", "За годину до сну зроби світло слабшим: у напівтемряві тіло легше налаштовується на сон."),
    ("Теплий душ", "Прийми його за годину-півтори до сну: потім тіло охолоджується, і засинати легше."),
    ("М'яка розтяжка", "Вистачить 5–10 хвилин, щоб зняти напругу в м'язах після дня."),
    ("Відклади телефон", "Зроби це за 30 хвилин до сну, щоб голова встигла заспокоїтися."),
    ("Провітри спальню", "Відчини вікно на 10 хвилин: у прохолодній кімнаті легше заснути."),
    ("Подихай повільно", "П'ять хвилин: вдих 4 секунди, видих 6 секунд. Довгий видих заспокоює пульс."),
    ("Запиши справи на завтра", "Занотуй їх на папері, щоб не крутити в голові вже в ліжку."),
    ("Книжка замість екрана", "Почитай або ввімкни спокійну музику: так легше перемкнутися з дня на сон."),
    ("Легка вечеря", "Не їж важкого за дві години до сну, щоб тілу було легше відпочивати."),
]


def tips(app: dict) -> list[dict]:
    """Tonight's two tips: one idea and the bedtime from the sleep plan, with its real reason."""
    title, text = IDEAS[date.fromisoformat(app["date"]).toordinal() % len(IDEAS)]
    out, p = [{"title": title, "text": text}], app.get("plan")
    if p:
        rec = app["today"].get("recovery")
        why = ("Минулої ночі сну бракувало, тому сьогодні варто лягти трохи раніше, ніж зазвичай." if p.get("why") == "short"
               else f"Відновлення вранці було {rec} зі 100, тому сьогодні варто лягти трохи раніше, ніж зазвичай." if p.get("why") == "rec"
               else "Так тобі вистачить часу виспатися до звичного підйому.")
        out.append({"title": f"Лягай о {clock(p['bed'])}", "text": why})
    return out


def _headline(steps, goal, stress, trained) -> str:
    done, still = steps >= goal, steps < 0.4 * goal
    if stress is not None and stress > 50:
        return "Рухливий, але напружений день" if done else "Тихий день, але тіло напружене" if still else "Напружений день"
    if trained:
        return "Рухливий день із тренуванням" if done else "День із тренуванням"
    return "Дуже рухливий день" if steps >= 1.5 * goal else "Рухливий день" if done else "Тихий день" if still else "Звичайний день"


def _moved(D, steps, goal) -> str:
    n, was = f"{num(steps)} {plural(round(steps), 'крок', 'кроки', 'кроків')}", D.day.get("active_min")
    active = f" і була в русі {hm(was)}" if was else ""
    if steps >= goal:
        return f"Ти пройшла {n}, це {'значно ' if steps >= 1.5 * goal else ''}більше за ціль ({num(goal)}),{active}." if active else f"Ти пройшла {n}, це більше за ціль ({num(goal)})."
    if steps >= 0.4 * goal:
        return f"Ти пройшла {n} із {num(goal)}{active}."
    return f"Руху було небагато: {n}."


def _trained(acts) -> str:
    real, calm = [a for a in acts if a.get("key") not in CALM], [a for a in acts if a.get("key") in CALM]
    out = []
    if len(real) == 1:
        a = real[0]
        kind = a["name"] if a["type"] == "Секундомір" and a.get("name") else a["type"]
        out.append(f"Тренування: {kind.removesuffix(' тренування').lower()}, {hm(a['min'])}.")
    elif real:
        out.append(f"Тренувань було {len(real)}, разом {hm(sum(a['min'] for a in real))}.")
    if calm:
        out.append(f"Була й пауза на спокійне дихання, {hm(sum(a['min'] for a in calm))}.")
    return " ".join(out)


def _stressed(D) -> str:
    v = D.day.get("stress")
    if v is None:
        return ""
    usual, high = avg3(d.get("stress") for d in D.week), (D.day.get("stress_min") or {}).get("high") or 0
    vs = "" if usual is None else ", як і зазвичай" if abs(v - usual) < 5 else f", це {'вище' if v > usual else 'нижче'}, ніж зазвичай ({round(usual)})"
    return f"Стрес тіла тримався на {level(v)} рівні ({round(v)}){vs}." + (f" Високий стрес тривав {hm(high)}." if v > 50 and high >= 60 else "")


def _energy(D) -> str:
    v = D.day.get("bb_now")
    if v is None:
        return ""
    v = round(v)
    if D.past:
        return f"До ночі сили майже вичерпалися: лишилося {v} зі 100." if v < 15 else f"Наприкінці дня енергії лишалося {v} зі 100."
    return (f"Сили майже вичерпалися: енергії лишилося {v} зі 100." if v < 15 else
            f"Енергії на вечір лишилося {v} зі 100" + (", це ще добрий запас." if v >= 45 else "."))


def review(app: dict, days: list[dict], past: bool = False) -> dict | None:
    """Needs build_app() to have run on these days, and the sleep plan in app["plan"]."""
    D = Day(app, days, past)
    steps, goal, acts = D.day.get("steps"), D.day.get("step_goal") or D.t.get("step_goal"), D.day.get("acts") or []
    if not steps or not goal:
        return None
    trained = any(a.get("key") not in CALM for a in acts)
    parts = (_moved(D, steps, goal), _trained(acts), _stressed(D), _energy(D))
    return whole({"headline": _headline(steps, goal, D.day.get("stress"), trained), "summary": " ".join(p for p in parts if p), "focus": tips(app)})


def synced_at(app: dict):
    try:
        return datetime.fromisoformat(app["synced"]).replace(tzinfo=timezone.utc).astimezone(KYIV)
    except (TypeError, ValueError, KeyError):
        return None


def evening(app: dict, days: list[dict], now: datetime) -> dict | None:
    """Tonight's summary, {"wait": true} when the band has not synced yet, or None before the evening."""
    shown, now = date.fromisoformat(app["date"]), now.astimezone(KYIV)
    if not ((now.date() == shown and now.hour >= FROM) or (now.date() == shown + timedelta(days=1) and now.hour < 6)):
        return None
    at = synced_at(app)
    if not at or at < datetime(shown.year, shown.month, shown.day, SYNCED_AFTER, tzinfo=KYIV):
        return {"wait": True}
    text = review(app, days)
    return text and {**text, "at": at.strftime("%H:%M")}
