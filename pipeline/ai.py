"""Daily plain-language analysis written by Claude.

Runs only when the GitHub secret ANTHROPIC_API_KEY is set, at most once per
day: the result is kept (encrypted) in state/ai.enc and reused by the hourly
runs. Only numbers go to the API: no name, email or location.
"""
import json
import os

from . import crypto

MODEL = "claude-opus-5-5"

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
Вона не лікар і не спортсменка: пиши українською, просто й тепло, як розумна подруга, без жаргону. \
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
- Без вигуків і без повторення однієї поради в різних місцях."""


def _hash(obj) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def build_input(app: dict, days: list[dict]) -> dict:
    """The numbers Claude sees: last 14 days plus today's details."""
    recent = []
    for d in days[-14:]:
        s = d.get("sleep") or {}
        recent.append({
            "date": d["date"], "recovery": d.get("recovery"), "garmin_readiness": d.get("readiness"), "sleep_score": s.get("score"),
            "sleep_min": s.get("total"), "deep_min": s.get("deep"), "rem_min": s.get("rem"),
            "bedtime": s.get("start"), "hrv": d.get("hrv"), "rhr": d.get("rhr"), "stress": d.get("stress"),
            "steps": d.get("steps"), "bb_wake": d.get("bb_wake"), "skin_temp_dev": d.get("skin_temp"),
            "intensity_min": (d.get("int_mod") or 0) + 2 * (d.get("int_vig") or 0),
            "cycle_day": (d.get("cycle") or {}).get("day"), "cycle_phase": (d.get("cycle") or {}).get("phase"),
            "workouts": [f"{a['type']} {a['min']} хв" for a in d.get("acts") or []],
        })
    t, x, m = app["today"], app.get("extra") or {}, app.get("more") or {}
    sx = (app.get("sleep") or {}).get("x") or {}
    return {
        "today": app["date"],
        "days": recent,
        "baseline": {"hrv": t.get("hrv_base"), "rhr": t.get("rhr_base")},
        "today_detail": {
            "recovery": t.get("recovery"), "sleep_need_min": sx.get("need"),
            "sleep_parts": [f"{p['name']}: {p['q']}" for p in sx.get("parts", [])],
            "energy_now": t.get("energy"), "steps_goal": t.get("step_goal"),
            "stress_mix_yesterday_pct": m.get("mix_yday"),
            "intensity_week": m.get("int_week"), "intensity_goal": m.get("int_goal"),
            "garmin_readiness": m.get("g_ready"), "vo2max": x.get("vo2"),
            "fitness_age": m.get("fit_age"), "age": m.get("age"), "achievable_fitness_age": m.get("fit_age_goal"),
            "hrv_status": x.get("hrv_status"), "cycle": x.get("cycle"),
            "temp_note": (x.get("temp") or {}).get("note"), "resp_sleep": (app.get("sleep") or {}).get("resp"),
        },
    }


def analysis(app: dict, days: list[dict], state_dir) -> dict | None:
    """Return today's analysis, calling Claude only when there is none for today yet."""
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
    if cached.get("date") == today and (cached.get("had_sleep") or not has_sleep):
        return cached.get("result")
    from datetime import datetime
    from zoneinfo import ZoneInfo
    if not has_sleep and datetime.now(ZoneInfo("Europe/Kyiv")).hour < 12:
        return cached.get("result")  # wait for the night's data before writing today's analysis
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return cached.get("result")

    import anthropic

    client = anthropic.Anthropic()
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
            system=SYSTEM,
            messages=[{"role": "user", "content": "Мої дані (JSON):\n" + json.dumps(data, ensure_ascii=False)}],
        )
    except anthropic.AuthenticationError:
        print("AI: the ANTHROPIC_API_KEY secret is not valid")
        return cached.get("result")
    except anthropic.RateLimitError:
        print("AI: rate limited, keeping the previous analysis")
        return cached.get("result")
    except anthropic.APIStatusError as e:
        print(f"AI: API error {e.status_code}")
        return cached.get("result")
    except anthropic.APIConnectionError:
        print("AI: network error")
        return cached.get("result")

    if response.stop_reason in ("refusal", "max_tokens"):
        print(f"AI: stopped ({response.stop_reason})")
        return cached.get("result")
    text = next((b.text for b in response.content if b.type == "text"), None)
    if not text:
        return cached.get("result")
    result = json.loads(text)
    result["date"] = today
    state_dir.mkdir(exist_ok=True)
    f.write_text(crypto.seal(crypto.state_key(), json.dumps(
        {"date": today, "had_sleep": has_sleep, "input": _hash(data), "result": result}, ensure_ascii=False).encode()))
    print(f"AI: new analysis for {today} ({response.usage.input_tokens} in / {response.usage.output_tokens} out)")
    return result
