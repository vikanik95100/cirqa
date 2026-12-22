"""A short human conclusion for every workout: how it went, in three or four sentences.

Written by rules, not by the AI: the free model's Ukrainian was clumsy here, and
every sentence follows directly from the numbers anyway.
"""
WALKS = ("walking", "casual_walking", "speed_walking", "indoor_walking", "hiking")
CALM = ("breathwork", "meditation")


def hm(m) -> str:
    m = round(m)
    return f"{m} хв" if m < 60 else f"{m // 60} г {m % 60} хв" if m % 60 else f"{m // 60} г"


def effort(a):
    """0 light, 1 medium, 2 hard: from the time spent in the heart-rate zones."""
    z = a.get("zsec")
    if not z or not sum(z):
        return None
    total = max(sum(z), (a["min"] - late_rest(a)) * 60)
    top, mid = z[3] + z[4], z[2] + z[3] + z[4]
    return 2 if top >= 600 or top >= 0.15 * total else 1 if mid >= 0.2 * total or top >= 0.05 * total else 0


def late_rest(a) -> int:
    """Minutes without exercises at the very end: the recording was probably left running."""
    s = a.get("set_list") or []
    m, hr = round((s[-1].get("rest") or 0) / 60) if s else 0, (a.get("line") or {}).get("hr") or []
    if m < 15 or m >= a["min"] or not hr:
        return 0
    cut = len(hr) - round(len(hr) * m / a["min"])  # a calm pulse confirms it: the band also misses real sets
    work, tail = ([v for v in part if v] for part in (hr[:cut], hr[cut:]))
    return m if work and tail and sum(tail) / len(tail) <= sum(work) / len(work) - 10 else 0


def _against(a, before):
    """Compared with up to five earlier workouts of the same kind."""
    same = [b for b in before if b["key"] == a["key"] and b.get("name") == a.get("name") and b.get("load")][-5:]
    if len(same) < 2 or not a.get("load"):
        return None
    load, long = (sum(b[k] for b in same) / len(same) for k in ("load", "min"))
    if a["load"] > 1.3 * load:
        return "Вийшло важче, ніж зазвичай на таких тренуваннях" + (", хоч і коротше." if a["min"] < 0.8 * long else ".")
    if a["load"] < 0.7 * load:
        return "Вийшло легше, ніж зазвичай на таких тренуваннях" + (", хоч і довше." if a["min"] > 1.2 * long else ".")
    return ""


def _from(n) -> str:
    return f"{'зі' if 100 <= n < 200 else 'з'} {n}"


def _calm(a) -> dict:
    s, h = a.get("stress") or [None, None], a.get("halves")
    if None in s[:2]:
        return {"headline": "Коротка пауза", "text": f"{hm(a['min'])} спокійного дихання: добрий спосіб перепочити серед дня."}
    if s[1] <= s[0] - 10:
        slower = f" Пульс теж сповільнився: {_from(h[0])} до {h[1]}." if h and h[1] <= h[0] - 5 else ""
        return {"headline": "Вдалося заспокоїтися", "text": f"За {hm(a['min'])} стрес тіла знизився {_from(s[0])} до {s[1]}.{slower} Така пауза добре працює, коли день напружений."}
    return {"headline": "Коротка пауза", "text": f"Стрес тіла майже не змінився: {s[0]} на початку і {s[1]} наприкінці. Так буває, особливо якщо день напружений."}


def conclusion(a: dict, before: list[dict]) -> dict:
    if a["key"] in CALM:
        return _calm(a)
    e, walk, hr, top = effort(a), a["key"] in WALKS, a.get("hr"), a.get("hr_max")
    if walk:
        head = ("Спокійна прогулянка", "Бадьора прогулянка", "Прогулянка з навантаженням")[e or 0]
    elif e == 2 and a["min"] < 30:
        head = "Коротко, але інтенсивно"
    else:
        head = ("Легке тренування", "Помірне тренування", "Важке тренування")[e] if e is not None else "Тренування записано"
    out = []
    if walk and a.get("km"):
        sky = a.get("sky") or {}
        t, word = sky.get("t"), sky.get("sky") or ""
        extra = (", та ще й у сніг" if "ніг" in word else ", та ще й під дощем" if "ощ" in word else ", попри мороз" if t is not None and t <= -3 else ", попри спеку" if t is not None and t >= 28 else "")
        out.append(f"Ти пройшла {a['km']:.1f} км за {hm(a['min'])}{extra}.".replace(".", ",", 1) if a["km"] % 1 else f"Ти пройшла {a['km']:.0f} км за {hm(a['min'])}{extra}.")
        if hr and e is not None:
            out.append((f"Пульс майже весь час був спокійний, у середньому {hr}.", f"Пульс у середньому {hr}, з кількома відчутними підйомами.", f"Серце добре попрацювало: пульс у середньому {hr}.")[e])
    elif hr and e is not None:
        out.append((f"Пульс майже весь час був спокійний, у середньому {hr}.", f"Пульс у середньому {hr}, з кількома відчутними підйомами.",
                    f"Пульс чимало часу тримався високо, у середньому {hr}.")[e])
    elif hr:
        out.append(f"Пульс у середньому {hr}.")
    if hr and top and top - hr >= 25 and a.get("peak_min"):
        out.append(f"Найвищим він був на {a['peak_min']}-й хвилині: {top}.")
    late, versus, h = late_rest(a), _against(a, before), a.get("halves")
    if late:
        out.append(f"Останні {late} хв вправ уже не було: схоже, запис зупинено не одразу, тому середні цифри занижені.")
    elif versus:
        out.append(versus)
    elif h and abs(h[1] - h[0]) >= 8:
        out.append("Друга половина вийшла інтенсивнішою за першу." if h[1] > h[0] else "Перша половина була інтенсивнішою, далі темп спав.")
    elif versus == "":
        out.append("Навантаження таке, як зазвичай на таких тренуваннях.")
    if a.get("te") is not None:
        te = max(a["te"], a.get("te_ana") or 0)
        out.append("Для тіла це радше розминка, ніж навантаження." if te < 1 else "Це трохи підтримало форму." if te < 2 else "Цього досить, щоб підтримувати форму." if te < 3
                   else "Таке навантаження вже покращує форму." if te < 4 else "Таке навантаження помітно покращує форму." if te < 5
                   else "Навантаження дуже велике, тому наступний день варто зробити легким.")
    return {"headline": head, "text": " ".join(out) or f"Тривалість {hm(a['min'])}."}


def verdicts(days: list[dict]) -> None:
    """Put a conclusion ("sum") into every workout; records saved by an older version have no key yet."""
    acts = sorted((a for d in days for a in d.get("acts") or [] if a.get("key")), key=lambda a: (a["date"], a["time"]))
    for i, a in enumerate(acts):
        a["sum"] = conclusion(a, acts[:i])
