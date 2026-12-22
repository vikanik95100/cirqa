"""Calls to the AI model that writes the evening and the weekly text.

Uses Groq (free tier) when the GitHub secret GROQ_API_KEY is set, or Claude
when ANTHROPIC_API_KEY is set (Claude wins if both are). Only numbers go to
the API: no name, email or location. The daily analysis is not here: it is
written by rules in advice.py.
"""
import json
import os

MODEL = "claude-opus-5-5"
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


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
    return out


def _call_claude(data: dict, system: str, schema: dict):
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


def _call_groq(data: dict, system: str, schema: dict, _retry: bool = True, effort: str = "low"):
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
