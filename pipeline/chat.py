"""What the app needs for the chat with the AI.

The chat runs on the phone: the app sends her message and this table straight to
Groq and gets the answer in seconds. So the free Groq key travels inside
data.enc, encrypted with the same key as her health data (she agreed to it on
2026-12-22). It must never be printed or written anywhere else.

Her messages and the notes made from them stay on the phone. The app shows a note
word for word next to its own days. The AI does not rewrite the ready texts: it
once explained last night with notes about other days.
"""
import os
from datetime import date, timedelta
from statistics import median

from .model import MONTHS, hm, strain, worn
from .plan import asleep_at, clock

GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

DAYS = 16  # with the periods below it, enough for a month's talk and small enough for the free per-minute limit
WD = ["пн", "вт", "ср", "чт", "пт", "сб", "нд"]

# name in the table, how to read it, how to write it, from what difference it stands out from her usual
COLUMNS = (
    ("стрес", lambda d: d.get("stress"), None, 5),
    ("високий стрес", lambda d: (d.get("stress_min") or {}).get("high"), hm, 30),
    ("відновлення", lambda d: d.get("recovery"), None, 10),
    ("сон", lambda d: d["sleep"].get("total"), hm, 50),
    ("оцінка сну", lambda d: d["sleep"].get("score"), None, 8),
    ("заснула", asleep_at, clock, 60),
    ("HRV", lambda d: d.get("hrv"), None, 5),
    ("пульс у спокої", lambda d: d.get("rhr"), None, 3),
    ("енергія вранці", lambda d: d.get("bb_wake"), None, 12),
    ("кроки", lambda d: d.get("steps") or None, None, 2500),
    ("навантаження", strain, None, 20),
)
STILL_GOING = {"стрес", "високий стрес", "кроки", "навантаження"}  # partial until the day is over

SYSTEM = """Ти відповідаєш у чаті апки Cirqa жінці, яка носить браслет Garmin. Вона не лікарка і не спортсменка. \
Вона або розповідає, що в неї було і чому цифри такі, або питає про свої показники.

Поле reply, твоя відповідь:
- 2–4 короткі речення українською, просто й тепло, як розумна подруга. Звертайся на «ти» в жіночому роді («ти спала»), ніколи на «ви». \
Без вигуків, списків і смайлів. Не переказуй її слів і не пиши «це відповідає», «це свідчить».
- Якщо вона розповіла, що було: назви 2–3 найпомітніші цифри цих днів поруч зі звичними і скажи, чи видно в них те, про що вона пише. \
Потім скажи, як справи зараз. Якщо цифри вже звичні, порад не давай: найважче позаду. Якщо цифри не підтверджують її слів, скажи про це прямо і спокійно.
- Якщо вона питає «чому»: назви цифри і причину, тільки якщо вона є в її словах, нотатках чи відмічених звичках (попереднього дня і вечора). Інакше чесно напиши, що з цифр причини не видно, \
і спитай, що було напередодні. Здогадок не пиши. \
Нотатка пояснює лише ті дні, які в ній названі: не переноси її причину на інші ночі.
- Якщо вона питає, що робити: дай 1–2 прості поради під її сьогоднішні цифри.
- Не повчай, не соромь і не радь уникати алкоголю, вечірок чи пізнього сну: вона доросла людина.

Приклади (стиль, не зміст; числа бери лише з її таблиці):
Вона: «ті два дні я хворіла». Відповідь: «Так, по 3–4 листопада це добре видно: стрес піднявся до 51 за звичних 30, а HRV упав до 22. \
Тіло витрачало сили на одужання, тому й відновлення було низьким. Уже 5 листопада стрес був 31, тож найважче позаду.»
Вона: «чому я погано спала 8 листопада?». Відповідь: «Тієї ночі ти спала 5 годин 10 хвилин, а заснула аж о 04:20, це набагато пізніше, ніж зазвичай. \
Чому так вийшло, з цифр не видно. Що було ввечері 7 листопада?»

Як читати таблицю:
- Рядок — один день. Сон, оцінка сну, час засинання, HRV, пульс у спокої, відновлення й енергія вранці — це ніч, яка закінчилася зранку цього дня. \
На неї впливає лише попередній день і вечір, а не тренування чи стрес цього самого дня.
- ↑ і ↓ означають, що число помітно вище або нижче за її звичне; без стрілки показник звичний. Рядок «звичне» — її власна норма.
- Числа бери дослівно. Нічого не усереднюй, не додавай і не рахуй відсотків. Прочерк означає, що даних немає.
- «Відмічені звички» — те, що вона сама відмітила в Garmin Connect за той день і вечір.
- Сьогоднішній день ще триває: його стрес і кроки неповні.
- Стрес, відновлення, енергія й оцінка сну — бали від 0 до 100. Стрес — це напруга тіла за пульсом, а не настрій. HRV — у мілісекундах, що вище, то краще.
- Дати пиши словами («19 грудня», «у суботу»). Стрілок і знака ≈ у відповідь не вставляй.

Правила:
- Можна спиратися на загальновідоме: алкоголь, хвороба, недосип, нерви й важкі тренування підвищують пульс і стрес тіла та знижують HRV, \
зазвичай на 1–3 дні; у другій половині циклу пульс трохи вищий.
- Вона сова і засинає близько другої ночі: не радь лягати о 22–23.
- Ніяких діагнозів, ліків і добавок. Якщо вона пише про біль у грудях, непритомність, задишку в спокої або думки нашкодити собі, \
порадь одразу дзвонити 103 і не залишатися самій.

Поля remember, note, from, to, replaces — памʼять апки:
- remember: true, лише якщо вона сама розповіла про подію чи обставину, яка пояснює її дні (алкоголь, хвороба, подорож, нерви, свято, важка робота). \
Для запитань, подяк і припущень — false, а note, from, to і replaces порожні.
- note: 3–10 слів, що саме було, без оцінок, без дат і без звертання до неї: «Алкоголь і відпочинок з друзями, потім похмілля». \
Лише українською: не «хенговер», а «похмілля».
- from і to: перший і останній день, на які це вплинуло, у форматі РРРР-ММ-ДД, не пізніше за сьогодні. Якщо вона не називає дат («3 дні», «останнім часом»), \
це завжди перший, найновіший із «Незвичних періодів»: візьми його from і to. Назви ці дні у відповіді, щоб вона могла виправити.
- replaces: якщо вже є нотатка про ту саму подію, а вона її уточнює або виправляє, обов'язково постав номер тієї нотатки, наприклад 1. Інакше порожньо."""

REPLY = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "remember": {"type": "boolean"},
        "note": {"type": "string"},
        "from": {"type": "string"},
        "to": {"type": "string"},
        "replaces": {"type": "string"},
    },
    "required": ["reply", "remember", "note", "from", "to", "replaces"],
    "additionalProperties": False,
}

def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]}"


def periods(rows: list[str]) -> str:
    """Runs of unusual days (high stress or low recovery), newest first, already put into words:
    left to itself the model picks the wrong days and does not notice that the numbers are back."""
    cells = {r[:10]: r.split(" | ") for r in rows}
    odd = [d for d, c in cells.items() if c[1].endswith("↑") or c[3].endswith("↓")]
    runs = []
    for d in odd:
        if runs and date.fromisoformat(d) - date.fromisoformat(runs[-1][-1]) == timedelta(days=1):
            runs[-1].append(d)
        else:
            runs.append([d])
    num = lambda v: int(v.strip("↑↓")) if v.strip("↑↓").isdigit() else None

    def extreme(run, i, pick):
        v = [(num(cells[d][i]), d) for d in run if num(cells[d][i]) is not None]
        return pick(v) if v else None

    out = []
    for run in reversed(runs[-3:]):
        a, b = date.fromisoformat(run[0]), date.fromisoformat(run[-1])
        name = _day(run[0]) if a == b else f"{a.day}–{_day(run[-1])}" if a.month == b.month else f"{_day(run[0])} – {_day(run[-1])}"
        facts = [f"{what} {x[0]} ({_day(x[1])})" for what, x in (
            ("найвищий стрес", extreme(run, 1, max)), ("найнижче відновлення", extreme(run, 3, min)), ("найнижчий HRV", extreme(run, 7, min))) if x]
        line = f"- {name} (from {run[0]}, to {run[-1]}): {', '.join(facts)}."
        after = (b + timedelta(days=1)).isoformat()
        if after in cells:
            c = cells[after]
            line += f" Уже наступного дня, {_day(after)}, цифри повернулися до звичних: стрес {c[1].strip('↑↓')}, відновлення {c[3].strip('↑↓')}."
        else:
            line += " Цей період ще триває."
        out.append(line)
    return "Незвичні періоди, від найновішого:\n" + ("\n".join(out) or "не було")


def missed(days: list[dict]) -> str:
    """Nights the band has probably recorded only in part, so that the model does not call them short."""
    whole_night = lambda d, p: (f"- {_day(d['date'])}: спала двічі, з {p['from']} до {p['to']} і з {d['sleep']['start']} до {d['sleep']['end']}, разом близько "
                                f"{hm(p['min'] + d['sleep']['total'])}. Garmin зберіг лише другу частину, тож не називай цю ніч короткою.")
    out = [whole_night(d, d["sleep"]["split"]) if d["sleep"].get("split") else f"- {_day(d['date'])}: записано {hm(d['sleep']['total'])}, але вже з {d['sleep']['quiet']} вона майже не рухалася, а заряд тіла ріс. "
           "Сну могло бути більше, тож не називай цю ніч короткою." for d in days if d["sleep"].get("quiet")]
    return "\n\nНочі, які браслет, мабуть, записав не повністю:\n" + "\n".join(out) if out else ""


def analyses(app: dict) -> str:
    """Garmin's own states of today, already explained."""
    names = (("hrv_state", "Стан HRV"), ("align", "Вікно сну"), ("health", "Стан здоров’я"), ("train", "Тренувальний статус"), ("load", "Тренувальне навантаження"))
    got = [(n, (app.get("states") or {}).get(k) or {}) for k, n in names]
    out = [f"- {n}: {s['word'].lower()}. {s['now']}" for n, s in got if s.get("now")]
    return "\n\nАналізи Garmin на сьогодні:\n" + "\n".join(out) if out else ""


def habits(marks: dict | None) -> str:
    """What she ticked in Garmin Connect that day. The marks made in Cirqa itself stay on the phone."""
    return ", ".join(n for n, v in (marks or {}).items() if v and "тренування" not in n) or "—"


def table(app: dict, days: list[dict]) -> str:
    """The last days as text, one line each, with her usual values on top."""
    days = [d for d in days if worn(d) or d["date"] == app["date"]]
    today, done = app["date"], [d for d in days if d["date"] < app["date"]]
    usual = {}
    for name, get, _, _ in COLUMNS:
        v = [x for x in map(get, done[-28:]) if x is not None]
        usual[name] = median(v) if len(v) >= 5 else None

    def cell(name, get, write, tol, d):
        v = get(d)
        if v is None:
            return "—"
        out, base = (write or (lambda x: str(round(x))))(v), usual[name]
        if base is None or abs(v - base) < tol or (d["date"] == today and name in STILL_GOING):
            return out
        return out + ("↑" if v > base else "↓")

    head = [" | ".join(["дата", *(c[0] for c in COLUMNS), "тренування", "відмічені звички", "день циклу"])]
    head.append(" | ".join(["звичне", *("—" if usual[n] is None else (w or (lambda x: str(round(x))))(usual[n]) for n, _, w, _ in COLUMNS), "", "", ""]))
    log, lines = (app.get("body") or {}).get("habit_log") or {}, []
    for d in days[-DAYS:]:
        wd = WD[date.fromisoformat(d["date"]).weekday()]
        acts = ", ".join(f"{a['type']} {hm(a['min'])}" for a in d.get("acts") or []) or "—"
        c = d.get("cycle") or {}
        lines.append(" | ".join([f"{d['date']} {wd}" + (" (сьогодні)" if d["date"] == today else ""),
                                 *(cell(*col, d) for col in COLUMNS), acts, habits(log.get(d["date"])), str(c.get("day") or "—")]))
    return "\n".join(head + lines) + "\n\n" + periods(lines) + missed(days[-DAYS:]) + analyses(app)


def chat(app: dict, days: list[dict]) -> dict | None:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        return None
    return {"key": key, "url": GROQ_URL, "model": GROQ_MODEL, "table": table(app, days),
            "system": SYSTEM, "reply": REPLY}
