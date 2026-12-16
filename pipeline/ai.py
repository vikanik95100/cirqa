"""Daily plain-language analysis written by an AI model.

Uses Groq (free tier) when the GitHub secret GROQ_API_KEY is set, or Claude
when ANTHROPIC_API_KEY is set (Claude wins if both are). Runs at most once per
day: the result is kept (encrypted) in state/ai.enc and reused by the hourly
runs. Only numbers go to the API: no name, email or location.
"""
import json
import os

from . import crypto
from .plan import clock

MODEL = "claude-opus-5-5"
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

PROMPT_V = 6  # bump when the prompt or input changes, so today's text is rewritten once

METRIC_KEYS = ["recovery", "sleep", "hrv", "rhr", "stress", "energy", "steps", "activity",
               "vo2", "fit_age", "temp", "cycle", "resp"]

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
        "metrics": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "enum": METRIC_KEYS},
                    "status": {"type": "string", "enum": ["good", "ok", "attention", "unknown"]},
                    "now": {"type": "string"},
                    "tips": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["key", "status", "now", "tips"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["headline", "summary", "focus", "metrics"],
    "additionalProperties": False,
}

SYSTEM = """Ти пишеш щоденний розбір показників здоров'я для однієї жінки, яка носить браслет Garmin Cirqa. \
Вона не лікар і не спортсменка: пиши тільки українською (жодних російських слів), просто й тепло, як розумна подруга, без жаргону. \
Коли без терміна не обійтися (HRV, VO₂ max, Body Battery), поясни його в кількох словах.

Що потрібно:
- headline: одна коротка фраза про те, як вона сьогодні (до 60 символів).
- summary: загальна картина за останні 1–2 тижні, 3–5 речень: що добре, що просідає, як це пов'язано між собою \
(сон, стрес, рух, цикл). Спирайся тільки на дані, які тобі дали.
- focus: 2–3 конкретні дії на сьогодні, від найважливішої. Кожна: короткий заголовок і 1–2 речення, \
що саме зробити і чому, з її цифрами.
- metrics: для кожного показника з даних (пропускай ті, для яких даних немає): статус, речення «now» про те, \
що її цифри означають саме зараз порівняно з її нормою, і 2–3 практичні поради, як цей показник покращити.

Правила:
- Порівнюй з її власною нормою (baseline у даних), а не із середніми по людях, якщо норма є.
- Враховуй фазу циклу: у лютеїновій фазі пульс у спокої трохи вищий, а HRV нижчий, і це нормально; \
у дні менструації енергії буває менше.
- Температура шкіри — відхилення від її норми, не температура тіла. Про овуляцію говори обережно, \
і ніколи не подавай це як контрацепцію.
- Якщо даних мало (браслет новий), так і скажи, без вигаданих висновків.
- Ніяких діагнозів і ліків. Якщо щось виглядає тривожно кілька днів поспіль (дуже високий пульс у спокої, \
різке падіння HRV, температура понад +1 °C), м'яко порадь звернутися до лікаря.
- Без вигуків і без повторення однієї поради в різних місцях.
- Не вставляй англійські назви полів із даних: пиши «відновлення», а не recovery, «сон», а не sleep_score.
- Якщо якогось числа за сьогодні ще немає (ніч не синхронізована), спирайся на вчорашні дані й не пиши, що показник дорівнює 0.
- Текст пишеться зранку, а читається весь день. Кроків, стресу, хвилин активності й енергії за сьогодні в даних навмисно немає: \
день ще триває. Оцінюй їх за вчора й за тиждень, прямо кажи «вчора» або «за тиждень» і не пиши, що сьогодні мало руху.
- Звертайся тільки на «ти» в жіночому роді («ти спала», «спробуй», «твій»). Ніколи не пиши «ви», «ваш», «спробуйте».
- Вона сова: зазвичай засинає пізно, дивись fell_asleep за останні дні (це коли вона заснула, а не порада). Не радь лягати о 22–23. Якщо радиш час сну, \
пиши тільки час із facts «порада на сьогодні: лягти о», інших годин для сну не називай. Про каву нічого не пиши: її час показує окрема картка.
- Якщо радиш дихальну вправу, то лише так: вдих 4 секунди, видих 6 секунд.
- Хвилини інтенсивності: intensity_week — скільки вже набрано цього тижня, intensity_goal — ціль. Якщо набрано \
понад 80% цілі, не кажи, що їх бракує, і не радь додавати інтенсивні тренування. Якщо відновлення сьогодні нижче 67, радь лише легкий рух.
- У metrics обов'язково дай також energy (за bb_wake, це енергія на момент пробудження), steps і activity (за вчора й тиждень).
- Числа пиши з комою (37,4), тривалість сну — годинами й хвилинами (8 г 00 хв), а не хвилинами.
- У полі facts уже пораховані середні й порівняння: бери їх дослівно, сама нічого не усереднюй і не порівнюй навпаки. \
Якщо показник вищий за ціль, так і кажи. Стрес, енергія, сон і відновлення вимірюються в балах, не у відсотках.
- Не вигадуй причин: якщо зв'язок між показниками з даних не видно, не стверджуй його."""


def _hash(obj) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _load(body):
    l = body.get("load") or {}
    return {"now": l.get("acute"), "optimal": [round(l["lo"]), round(l["hi"])] if l.get("lo") and l.get("hi") else None, "balance": l.get("note")} if l else None


def build_input(app: dict, days: list[dict], n: int = 14) -> dict:
    """The numbers the model sees: the last n days plus today's details."""
    recent = []
    for d in days[-n:]:
        s = d.get("sleep") or {}
        recent.append({
            "date": d["date"], "recovery": d.get("recovery"), "garmin_readiness": d.get("readiness"), "sleep_score": s.get("score"),
            "sleep_min": s.get("total"), "deep_min": s.get("deep"), "rem_min": s.get("rem"),
            "fell_asleep": s.get("start"), "hrv": d.get("hrv"), "rhr": d.get("rhr"), "stress": d.get("stress"),
            "steps": d.get("steps"), "bb_wake": d.get("bb_wake"), "skin_temp_dev": d.get("skin_temp"),
            "intensity_min": (d.get("int_mod") or 0) + 2 * (d.get("int_vig") or 0),
            "cycle_day": (d.get("cycle") or {}).get("day"), "cycle_phase": (d.get("cycle") or {}).get("phase"),
            "workouts": [f"{a['type']} {a['min']} хв" for a in d.get("acts") or []],
        })
    if recent and recent[-1]["date"] == app["date"]:  # the day is still going, partial totals mislead
        for k in ("steps", "stress", "intensity_min"):
            recent[-1].pop(k, None)
    t, x, m = app["today"], app.get("extra") or {}, app.get("more") or {}
    full = [d for d in days if d["date"] < app["date"]][-7:]  # finished days only

    def mean7(get):
        v = [get(d) for d in full]
        v = [i for i in v if i is not None]
        return round(sum(v) / len(v)) if v else None

    def hours(mins):
        return f"{int(mins) // 60} г {int(mins) % 60:02d} хв" if mins else None

    y, goal, avg_steps = (full[-1] if full else {}), t.get("step_goal"), mean7(lambda d: d.get("steps"))
    facts = {
        "сон сьогодні": t.get("sleep_total"),
        "сон, середнє за 7 попередніх днів": hours(mean7(lambda d: (d.get("sleep") or {}).get("total"))),
        "відновлення, середнє за 7 попередніх днів": mean7(lambda d: d.get("recovery")),
        "кроки вчора": y.get("steps"), "кроки, середнє за 7 попередніх днів": avg_steps, "ціль кроків на день": goal,
        "середні кроки проти цілі": None if not (avg_steps and goal) else "вище цілі" if avg_steps >= goal else "нижче цілі",
        "стрес учора (0–100, не відсотки)": y.get("stress"),
        "стрес, середнє за 7 попередніх днів": mean7(lambda d: d.get("stress")),
        "дихання уві сні, вдихів за хвилину": (app.get("sleep") or {}).get("resp"),
        "тренувань за 7 попередніх днів": sum(len(d.get("acts") or []) for d in full),
    }
    if app.get("plan"):
        facts["порада на сьогодні: лягти о"] = clock(app["plan"]["bed"])
    sx = (app.get("sleep") or {}).get("x") or {}
    h = (app.get("body") or {}).get("habits")
    return {
        "today": app["date"],
        "days": recent,
        "facts": {k: v for k, v in facts.items() if v is not None},
        "baseline": {"hrv": t.get("hrv_base"), "rhr": t.get("rhr_base")},
        "today_detail": {
            "recovery": t.get("recovery"), "sleep_need_min": sx.get("need"),
            "sleep_parts": [f"{p['name']}: {p['q']}" for p in sx.get("parts", [])],
            "steps_goal": t.get("step_goal"),
            "stress_mix_yesterday_pct": m.get("mix_yday"),
            "intensity_week": m.get("int_week"), "intensity_goal": m.get("int_goal"),
            "garmin_readiness": m.get("g_ready"), "vo2max": x.get("vo2"),
            "fitness_age": m.get("fit_age"), "age": m.get("age"), "achievable_fitness_age": m.get("fit_age_goal"),
            "hrv_status": x.get("hrv_status"), "cycle": x.get("cycle"),
            "temp_note": (x.get("temp") or {}).get("note"), "training_load": _load(app.get("body") or {}),
            "habits_7d": {r["name"]: [d[5:] for d, v in zip(h["days"], r["v"]) if v] for r in h["rows"] if any(r["v"])} if h else None,
        },
    }


def past_texts(state_dir) -> dict:
    """Short versions of earlier days' analyses, by date."""
    try:
        return json.loads(crypto.open_(crypto.state_key(), (state_dir / "ai.enc").read_text())).get("past") or {}
    except Exception:
        return {}


def analysis(app: dict, days: list[dict], state_dir) -> dict | None:
    """Return today's analysis, calling the model only when there is none for today yet."""
    f = state_dir / "ai.enc"
    cached = {}
    if f.exists():
        try:
            cached = json.loads(crypto.open_(crypto.state_key(), f.read_text()))
        except Exception:
            cached = {}
    data = build_input(app, days)
    today = app["date"]
    has_sleep = bool(app["today"].get("sleep_score"))
    if cached.get("date") == today and cached.get("v") == PROMPT_V and (cached.get("had_sleep") or not has_sleep):
        return {**(_clean(cached.get("result")) or {}), "date": today} if cached.get("result") else None
    from datetime import datetime
    from zoneinfo import ZoneInfo
    if not has_sleep and cached.get("result") and datetime.now(ZoneInfo("Europe/Kyiv")).hour < 12:
        return cached.get("result")  # wait for the night's data before rewriting (unless there is nothing to show yet)
    if os.environ.get("ANTHROPIC_API_KEY"):
        result, note = _call_claude(data)
    elif os.environ.get("GROQ_API_KEY"):
        data = build_input(app, days, n=10)  # smaller input fits the free tier's per-minute token limit
        result, note = _call_groq(data)
    else:
        return cached.get("result")
    print(f"AI: {note}")
    result = _clean(result) if result else None
    if not result:
        return cached.get("result")
    result["date"] = today
    past, old = cached.get("past") or {}, cached.get("result")
    if old and cached.get("date") and cached["date"] != today:
        old = _clean(old) or {}
        past[cached["date"]] = {k: old.get(k) for k in ("headline", "summary", "focus", "by")}
    past = {k: past[k] for k in sorted(past)[-30:]}
    state_dir.mkdir(exist_ok=True)
    f.write_text(crypto.seal(crypto.state_key(), json.dumps(
        {"date": today, "v": PROMPT_V, "had_sleep": has_sleep, "input": _hash(data), "result": result, "past": past}, ensure_ascii=False).encode()))
    return result


def _user_msg(data: dict) -> str:
    return "Мої дані (JSON):\n" + json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _plain(text) -> str:
    """Drop raw field names the model sometimes leaks, e.g. "(bb_wake 67)"."""
    import re
    name = r"[a-z]+[0-9]*(?:_[a-z0-9]+)+"
    text = re.sub(r"\s*\(" + name + r"\)", "", str(text or ""))
    text = re.sub(r"\(" + name + r"\s*[:=]?\s*", "(", text)
    return re.sub(r"\s*\b" + name + r"\b", "", text).strip()


def _clean(r: dict) -> dict | None:
    """Keep only well-formed parts, so a sloppy answer cannot break the page."""
    if not isinstance(r, dict) or not isinstance(r.get("summary"), str) or not r["summary"].strip():
        return None
    out = {"headline": _plain(r.get("headline")), "summary": _plain(r["summary"]), "by": r.get("by", "")}
    out["focus"] = [{"title": _plain(x.get("title")), "text": _plain(x.get("text"))}
                    for x in r.get("focus") or [] if isinstance(x, dict) and x.get("text")][:3]
    seen, mets = set(), []
    for m in r.get("metrics") or []:
        if not isinstance(m, dict) or m.get("key") not in METRIC_KEYS or m["key"] in seen:
            continue
        seen.add(m["key"])
        mets.append({"key": m["key"],
                     "status": m.get("status") if m.get("status") in ("good", "ok", "attention", "unknown") else "unknown",
                     "now": _plain(m.get("now")),
                     "tips": [_plain(t) for t in m.get("tips") or [] if str(t).strip()][:4]})
    out["metrics"] = mets
    return out


def _call_claude(data: dict, system: str = SYSTEM, schema: dict = SCHEMA):
    import anthropic

    client = anthropic.Anthropic()
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
            system=system,
            messages=[{"role": "user", "content": _user_msg(data)}],
        )
    except anthropic.AuthenticationError:
        return None, "the ANTHROPIC_API_KEY secret is not valid"
    except anthropic.RateLimitError:
        return None, "Claude rate limited, keeping the previous analysis"
    except anthropic.APIStatusError as e:
        return None, f"Claude API error {e.status_code}"
    except anthropic.APIConnectionError:
        return None, "Claude network error"
    if response.stop_reason in ("refusal", "max_tokens"):
        return None, f"Claude stopped ({response.stop_reason})"
    text = next((b.text for b in response.content if b.type == "text"), None)
    if not text:
        return None, "Claude returned no text"
    result = json.loads(text)
    result["by"] = "Claude"
    return result, f"new Claude analysis ({response.usage.input_tokens} in / {response.usage.output_tokens} out)"


def _call_groq(data: dict, system: str = SYSTEM, schema: dict = SCHEMA, _retry: bool = True, effort: str = "low"):
    """Groq's OpenAI-compatible endpoint, strict JSON-schema output (constrained decoding)."""
    import time
    import urllib.error
    import urllib.request

    body = {
        "model": GROQ_MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": _user_msg(data)}],
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "cirqa_day", "strict": True, "schema": schema}},
        "reasoning_effort": effort,
        "max_completion_tokens": 4000,
    }
    req = urllib.request.Request(GROQ_URL, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": "Bearer " + os.environ["GROQ_API_KEY"],
        "Content-Type": "application/json",
        "User-Agent": "cirqa/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 429 and _retry:
            wait = min(float(e.headers.get("retry-after") or 30), 65)
            time.sleep(wait)
            return _call_groq(data, system, schema, _retry=False, effort=effort)
        if e.code == 401:
            return None, "the GROQ_API_KEY secret is not valid"
        detail = e.read().decode(errors="replace")[:300]
        return None, f"Groq API error {e.code}: {detail}"
    except (urllib.error.URLError, TimeoutError) as e:
        return None, f"Groq network error: {e}"
    choice = (res.get("choices") or [{}])[0]
    if choice.get("finish_reason") != "stop":
        return None, f"Groq stopped ({choice.get('finish_reason')})"
    try:
        result = json.loads(choice["message"]["content"])
    except (KeyError, TypeError, ValueError):
        return None, "Groq returned malformed JSON"
    result["by"] = "Groq"
    u = res.get("usage") or {}
    return result, f"new Groq analysis ({u.get('prompt_tokens')} in / {u.get('completion_tokens')} out)"
