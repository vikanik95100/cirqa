"""What the app needs for the chat with the AI.

The chat runs on the phone: the app sends her message and this table straight to
Groq and gets the answer in seconds. So the free Groq key travels inside
data.enc, encrypted with the same key as her health data (she agreed to it on
2026-12-22). It must never be printed or written anywhere else.

Her messages and the notes made from them stay on the phone. The app adds the
notes to the texts the cloud wrote, see personalize() in site/index.html.
"""
import os
from datetime import date
from statistics import median

from .ai import GROQ_MODEL, GROQ_URL
from .evening import _hm
from .model import strain, worn
from .plan import asleep_at, clock

DAYS = 21
WD = ["пн", "вт", "ср", "чт", "пт", "сб", "нд"]

# name in the table, how to read it, how to write it, from what difference it stands out from her usual
COLUMNS = (
    ("стрес", lambda d: d.get("stress"), None, 5),
    ("високий стрес", lambda d: (d.get("stress_min") or {}).get("high"), _hm, 30),
    ("відновлення", lambda d: d.get("recovery"), None, 10),
    ("сон", lambda d: d["sleep"].get("total"), _hm, 50),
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
- 2–5 коротких речень українською, просто й тепло, як розумна подруга. Звертайся на «ти» в жіночому роді («ти спала»), ніколи на «ви». \
Без вигуків, списків, заголовків і смайлів.
- Якщо вона розповіла, що було: знайди ці дні в таблиці, назви 2–3 найпомітніші цифри поруч зі звичними і скажи, чи видно в них те, \
про що вона пише. Потім одним реченням: чого чекати далі або що допоможе саме зараз.
- Якщо цифри не підтверджують її пояснення, скажи про це прямо і спокійно.
- Якщо вона питає, відповідай саме на запитання, з її цифр. Якщо в даних відповіді немає, так і скажи.
- Не повчай і не соромь за алкоголь, вечірки, пізній сон чи дні без руху: вона доросла людина.

Як читати таблицю:
- Рядок — один день. Сон, оцінка сну, час засинання, HRV, пульс у спокої, відновлення й енергія вранці — це ніч, яка закінчилася зранку цього дня. \
Тому наслідки вечора видно в рядку наступного дня, а стрес і кроки — того самого дня.
- ↑ і ↓ означають, що число помітно вище або нижче за її звичне. Де стрілки немає, показник звичний. Рядок «звичне» — її власна норма.
- Числа бери з таблиці дослівно. Нічого не усереднюй, не додавай і не рахуй відсотків. Прочерк означає, що даних немає.
- Сьогоднішній день ще триває: його стрес і кроки неповні.
- Стрес, відновлення, енергія й оцінка сну — бали від 0 до 100. Стрес — це напруга тіла за пульсом, а не настрій. HRV — у мілісекундах, що вище, то краще.
- Дати пиши словами («19 грудня», «у суботу»), стрілок і назв стовпців у відповідь не вставляй.

Правила:
- Причини бери з її слів або нотаток. Якщо причини не видно, скажи, що з цифр її не видно, і можеш спитати, що тоді було.
- Можна спиратися на загальновідоме: алкоголь, хвороба, недосип, нерви й важкі тренування підвищують пульс і стрес тіла та знижують HRV, \
зазвичай на 1–3 дні; у другій половині циклу пульс трохи вищий.
- Вона сова і засинає близько другої ночі: не радь лягати о 22–23.
- Ніяких діагнозів, ліків і добавок. Якщо вона пише про біль у грудях, непритомність, задишку в спокої або думки нашкодити собі, \
порадь одразу дзвонити 103 і не залишатися самій.

Поля remember, note, from, to, replaces — памʼять апки:
- remember: true, лише якщо вона сама розповіла про подію чи обставину, яка пояснює її дні (алкоголь, хвороба, подорож, нерви, свято, важка робота). \
Для запитань, подяк і припущень — false, а note, from, to і replaces порожні.
- note: 3–10 слів, що саме було, без оцінок і без звертання до неї: «Алкоголь і відпочинок з друзями, потім похмілля».
- from і to: перший і останній день цієї події, у форматі РРРР-ММ-ДД, не пізніше за сьогодні. Якщо дати неясні («3 дні»), вибери за таблицею дні, \
які найкраще підходять, і назви їх у відповіді, щоб вона могла виправити.
- replaces: якщо вона уточнює або виправляє нотатку, яка вже є, постав її номер; інакше порожньо."""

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

REWRITE = """Тобі дають готовий текст з апки про сон, стрес і відновлення жінки та нотатки, які вона сама написала про ці дні. \
Онови текст, щоб він враховував нотатки.

Правила:
- Якщо нотатка пояснює те, про що йдеться в тексті (стрес, короткий сон, низьке відновлення), назви цю причину один раз, коротко і без осуду, \
замість здогадок і загальних фраз.
- Пораду, яка через нотатку втратила сенс, заміни простою й доречною. Решту порад залиш слово в слово. Кількість порад не міняй.
- Якщо нотатка не стосується тексту, постав changed: false і поверни його без змін.
- Числа залиш як є, нових не додавай і нічого не рахуй. Дат, яких немає в тексті чи нотатках, не пиши.
- Довжина приблизно така сама. Українською, просто й тепло, на «ти» в жіночому роді, без вигуків, без діагнозів, ліків і добавок."""

REWRITTEN = {
    "type": "object",
    "properties": {
        "changed": {"type": "boolean"},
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
    "required": ["changed", "headline", "summary", "focus"],
    "additionalProperties": False,
}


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

    lines = [" | ".join(["дата", *(c[0] for c in COLUMNS), "тренування", "день циклу"])]
    lines.append(" | ".join(["звичне", *("—" if usual[n] is None else (w or (lambda x: str(round(x))))(usual[n]) for n, _, w, _ in COLUMNS), "", ""]))
    for d in days[-DAYS:]:
        wd = WD[date.fromisoformat(d["date"]).weekday()]
        acts = ", ".join(f"{a['type']} {_hm(a['min'])}" for a in d.get("acts") or []) or "—"
        c = d.get("cycle") or {}
        lines.append(" | ".join([f"{d['date']} {wd}" + (" (сьогодні)" if d["date"] == today else ""),
                                 *(cell(*col, d) for col in COLUMNS), acts, str(c.get("day") or "—")]))
    return "\n".join(lines)


def chat(app: dict, days: list[dict]) -> dict | None:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        return None
    return {"key": key, "url": GROQ_URL, "model": GROQ_MODEL, "table": table(app, days),
            "system": SYSTEM, "reply": REPLY, "rewrite": REWRITE, "rewritten": REWRITTEN}
