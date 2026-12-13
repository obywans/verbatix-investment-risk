"""Optional AI interpretation. It never produces numbers: the prompt contains only calculated values and asks for a reading of them.

Providers: Anthropic Messages API (needs ANTHROPIC_API_KEY and ANTHROPIC_MODEL) or a local Ollama server (OLLAMA_URL and OLLAMA_MODEL).
With neither configured the feature is off and says so.
"""

import json

import httpx

from app.config import get_settings

LABEL = "AI interpretation (not a calculation)"
SYSTEM = (
    "You are a credit and investment risk analyst. You receive calculated financial ratios and a risk score with their inputs. "
    "Write a short interpretation (at most 180 words) of what the numbers suggest. Use only the supplied figures; do not add any other number, "
    "forecast or fact about the company. Name the missing data and the limits. Do not give investment advice."
)


class AiUnavailable(Exception):
    pass


def status() -> dict:
    s = get_settings()
    if s.anthropic_api_key and s.anthropic_model:
        return {"enabled": True, "provider": "anthropic", "model": s.anthropic_model, "label": LABEL}
    if s.ollama_url and s.ollama_model:
        try:
            r = httpx.get(s.ollama_url.rstrip("/") + "/api/tags", timeout=3)
            names = [m.get("name") for m in r.json().get("models", [])]
            if s.ollama_model in names or any(n and n.split(":")[0] == s.ollama_model for n in names):
                return {"enabled": True, "provider": "ollama", "model": s.ollama_model, "label": LABEL}
            return {"enabled": False, "reason": f"Ollama is reachable but model {s.ollama_model!r} is not installed", "label": LABEL}
        except (httpx.HTTPError, ValueError):
            return {"enabled": False, "reason": "Ollama is configured but not reachable", "label": LABEL}
    return {"enabled": False, "reason": "No provider configured (set ANTHROPIC_API_KEY and ANTHROPIC_MODEL, or OLLAMA_URL and OLLAMA_MODEL)", "label": LABEL}


def build_prompt(analysis: dict, name: str) -> str:
    slim = {
        "company": name, "period_end": analysis["period_end"], "currency": analysis["currency"],
        "score": {k: analysis["score"][k] for k in ("score", "rating", "confidence", "components")},
        "ratios": {k: {"value": r["value"], "unit": r["unit"], "reason": r["reason"]} for k, r in analysis["ratios"].items()},
        "not_computed": analysis["score"]["missing"],
    }
    return json.dumps(slim, default=str)


def summarize(analysis: dict, name: str, transport: httpx.BaseTransport | None = None) -> tuple[str, str, str]:
    st = status()
    if not st["enabled"]:
        raise AiUnavailable(st["reason"])
    s, prompt = get_settings(), build_prompt(analysis, name)
    try:
        with httpx.Client(timeout=120, transport=transport) as c:
            if st["provider"] == "anthropic":
                r = c.post("https://api.anthropic.com/v1/messages", headers={"x-api-key": s.anthropic_api_key, "anthropic-version": "2023-06-01"},
                           json={"model": s.anthropic_model, "max_tokens": 500, "system": SYSTEM, "messages": [{"role": "user", "content": prompt}]})
                r.raise_for_status()
                text = "".join(b.get("text", "") for b in r.json()["content"] if b.get("type") == "text")
            else:
                r = c.post(s.ollama_url.rstrip("/") + "/api/chat", json={"model": s.ollama_model, "stream": False,
                           "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]})
                r.raise_for_status()
                text = r.json()["message"]["content"]
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise AiUnavailable(f"provider call failed: {e.__class__.__name__}") from e
    return st["provider"], st["model"], text.strip()
