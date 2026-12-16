"""Evening summary: how the day went and what to do before bed.

Written once per day, by the first run after FROM o'clock that has data synced
after SYNCED_AFTER. Kept (encrypted) in state/evening.enc as {date: text}, so
earlier days show theirs too. All arithmetic is done here: the free model gets
numbers wrong when it has to average or compare.
"""
import json
import os
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import crypto
from .ai import _call_claude, _call_groq, _clean
from .model import strain
from .plan import clock

KYIV = ZoneInfo("Europe/Kyiv")
FROM = 22  # she goes to bed about 2, so there is time left to act on it
SYNCED_AFTER = 19
KEEP = 30

# The two tips are written here, not by the model: it kept inventing reasons for them
# ("air the room to lower stress", "you slept too little" after a full night).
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
V = 4  # bump when the prompt or facts change, so tonight's text is rewritten once

SHORT = {  # only the words about the day; the tips come from tips()
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "summary": {"type": "string"},
    },
    "required": ["headline", "summary"],
    "additionalProperties": False,
}

SYSTEM = """Ти пишеш короткий вечірній підсумок дня для жінки, яка носить браслет Garmin. Вона не лікар і не спортсменка. \
Пиши тільки українською (жодних російських чи англійських слів), просто й тепло, як розумна подруга. \
Звертайся на «ти» в жіночому роді («ти пройшла», «ти спала»), ніколи на «ви».

Що потрібно:
- headline: одна фраза про те, яким був увесь день, а не вечір (до 50 символів).
- summary: 2–3 короткі речення: що сьогодні вдалося і що забрало сили. Назви 2–3 найважливіші цифри, не всі підряд.

Правила:
- Усі числа й порівняння вже пораховані: бери їх дослівно, нічого не рахуй і не порівнюй сама.
- Не давай порад і не згадуй, о котрій лягати: поради стоять окремо під текстом.
- Мало кроків чи слабкий день — не привід соромити: скажи спокійно. Але якщо ціль не досягнута, не називай кроки досягненням.
- Стрес і енергія вимірюються в балах від 0 до 100, не у відсотках. Це стрес тіла за пульсом, а не настрій.
- Характер дня бери з поля «яким був день». Якщо в даних є тренування, обов'язково згадай його в summary; якщо немає, нічого про це не пиши.
- Не став чисел у дужках: або впиши число в речення, або не згадуй його.
- Не вигадуй причин і подій, яких немає в даних. Ніяких діагнозів, ліків і добавок. Без вигуків.

Приклад гарного summary (стиль, не зміст; числа бери лише зі своїх даних): «День був неквапливий: 3100 кроків і 40 хвилин у русі. Стрес тримався на звичному рівні, 28 балів, а енергії на вечір лишилося 45 зі 100. Минулої ночі ти спала 8 годин 10 хвилин, цього вистачило.»
Перед відповіддю перечитай кожне речення: воно має звучати так, як сказала б жива людина."""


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


def _hm(m) -> str:
    return f"{int(m) // 60} г {int(m) % 60:02d} хв" if m >= 60 else f"{int(m)} хв"


def _vs(v, base, tol=0.1) -> str:
    return "майже як зазвичай" if abs(v - base) <= tol * base else "більше, ніж зазвичай" if v > base else "менше, ніж зазвичай"


def facts(app: dict, days: list[dict]) -> dict:
    day, before = days[-1], days[:-1][-7:]

    def mean7(get):
        v = [x for x in (get(d) for d in before) if x is not None]
        return round(sum(v) / len(v)) if v else None

    t, load = app["today"], strain(day) or 0
    out = {"яким був день": "насичений, багато руху" if load >= 60 else "помірно активний" if load >= 35 else "спокійний, руху небагато"}
    steps, goal, avg = day.get("steps"), t.get("step_goal"), mean7(lambda d: d.get("steps"))
    if steps is not None:
        out["кроки сьогодні"] = int(steps)
        out["ціль кроків"] = f"{int(goal)}, " + ("досягнута" if steps >= goal else "не досягнута")
        if avg:
            out["кроки проти середнього за 7 днів"] = f"{_vs(steps, avg)} (зазвичай {avg})"
    if day.get("active_min"):
        out["активний час сьогодні"] = _hm(day["active_min"])
    acts = [f"{a['type']}, {_hm(a['min'])}" for a in day.get("acts") or []]
    if acts:
        out["тренування сьогодні"] = acts
    st, sa = day.get("stress"), mean7(lambda d: d.get("stress"))
    if st is not None:
        out["середній стрес сьогодні"] = int(st)
        if sa:
            out["стрес проти середнього за 7 днів"] = f"{_vs(st, sa, 0.15)} (зазвичай {sa})"
    sm = day.get("stress_min") or {}
    if sm:
        out["час високого стресу"] = _hm(sm.get("high") or 0)
    if day.get("bb_wake") and day.get("bb_now") is not None:
        bb = int(day["bb_now"])
        out["енергія вранці"] = int(day["bb_wake"])
        out["енергія зараз"] = f"{bb}, " + ("майже вичерпана" if bb < 20 else "звичайна для вечора" if bb < 45 else "ще є запас")
    s = day["sleep"]
    if s.get("total"):
        out["сон минулої ночі"] = f"{_hm(s['total'])}, оцінка {int(s['score'])}" if s.get("score") else _hm(s["total"])
    need = ((app.get("sleep") or {}).get("x") or {}).get("need")
    if s.get("total") and need:
        out["сон проти потреби"] = "вистачило" if s["total"] >= need else f"бракувало {_hm(need - s['total'])}"
    if t.get("recovery") is not None:
        out["відновлення вранці"] = f"{t['recovery']} зі 100"
    c = (app.get("extra") or {}).get("cycle") or {}
    if c.get("day"):
        out["цикл"] = f"день {c['day']}" + (f", {c['phase']}" if c.get("phase") else "")
    return out


def synced_at(app: dict):
    try:
        return datetime.fromisoformat(app["synced"]).replace(tzinfo=timezone.utc).astimezone(KYIV)
    except (TypeError, ValueError, KeyError):
        return None


def load_evenings(state_dir) -> dict:
    try:
        return json.loads(crypto.open_(crypto.state_key(), (state_dir / "evening.enc").read_text()))
    except Exception:
        return {}


def evening(app: dict, days: list[dict], state_dir, now: datetime) -> dict | None:
    """Tonight's summary, {"wait": true} when the band has not synced yet, or None."""
    saved, shown = load_evenings(state_dir), date.fromisoformat(app["date"])
    old = saved.get(app["date"])
    if old and old.get("v") == V:
        return old
    now = now.astimezone(KYIV)
    tonight = (now.date() == shown and now.hour >= FROM) or (now.date() == shown + timedelta(days=1) and now.hour < 6)
    if not tonight:
        return old
    at = synced_at(app)
    if not at or at < datetime(shown.year, shown.month, shown.day, SYNCED_AFTER, tzinfo=KYIV):
        return old or {"wait": True}
    result = write(app, days)
    if not result:
        return old
    result.update(at=at.strftime("%H:%M"), v=V)
    saved[app["date"]] = result
    saved = {k: saved[k] for k in sorted(saved)[-KEEP:]}
    state_dir.mkdir(exist_ok=True)
    (state_dir / "evening.enc").write_text(crypto.seal(crypto.state_key(), json.dumps(saved, ensure_ascii=False).encode()))
    return result


def write(app: dict, days: list[dict]) -> dict | None:
    data = facts(app, days)
    if os.environ.get("ANTHROPIC_API_KEY"):
        result, note = _call_claude(data, SYSTEM, SHORT)
    elif os.environ.get("GROQ_API_KEY"):
        result, note = _call_groq(data, SYSTEM, SHORT, effort="medium")  # "low" writes clumsy Ukrainian
    else:
        return None
    print(f"Evening: {note}")
    result = _clean(result) if result else None
    return {"headline": result["headline"], "summary": result["summary"], "focus": tips(app), "by": result["by"]} if result else None
