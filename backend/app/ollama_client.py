"""
Ollama API client with robust JSON parsing + safer JSON mode (format="json").

Key fixes:
✅ payload["format"] = "json" so Ollama enforces JSON output.
✅ If JSON parse fails and output looks TRUNCATED, retry once with higher num_predict.
✅ Keeps sanitize + repair fallback.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional

import requests

OLLAMA_URL = "http://localhost:11434/api/chat"

# Models
CLEAN_MODEL = "gemma3:1b"
REQ_MODEL = "qwen2.5:3b-instruct"
BACKLOG_MODEL = "qwen2.5:3b-instruct"

# Timeouts
CLEAN_TIMEOUT = 300
ANALYSIS_TIMEOUT = 600

# -----------------------
# Helpers
# -----------------------
_FENCE_RE = re.compile(r"```(?:json)?\s*|\s*```", re.IGNORECASE)
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")
_HALLMARK_LINE_RE = re.compile(r"(?im)^\s*hallmark\s*:\s*.*$", re.MULTILINE)


def _extract_json_block(text: str) -> str:
    if not text:
        return ""
    t = text.strip()
    t = _FENCE_RE.sub("", t).strip()

    start = t.find("{")
    end = t.rfind("}")
    if start != -1 and end != -1 and end > start:
        return t[start:end + 1]

    start = t.find("[")
    end = t.rfind("]")
    if start != -1 and end != -1 and end > start:
        return t[start:end + 1]

    return ""


def _sanitize_almost_json(s: str) -> str:
    if not s:
        return s
    t = s.strip()
    t = _FENCE_RE.sub("", t).strip()
    t = _HALLMARK_LINE_RE.sub("", t)
    t = t.replace("\x00", "")

    # best-effort: if it looks python-ish
    if "'" in t and '"' not in t:
        t = t.replace("'", '"')

    t = _TRAILING_COMMA_RE.sub(r"\1", t)
    return t.strip()


def _looks_truncated_json(raw: str) -> bool:
    """
    Detect common truncation: starts like JSON but missing closing braces/brackets.
    """
    if not raw:
        return False
    t = raw.strip()
    if not (t.startswith("{") or t.startswith("[")):
        return False
    # if it already ends properly, not truncated
    if t.endswith("}") or t.endswith("]"):
        return False

    # crude balance check
    opens = t.count("{") + t.count("[")
    closes = t.count("}") + t.count("]")
    return opens > closes


def call_ollama(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str,
    temperature: float = 0.0,
    num_ctx: int = 2048,
    num_predict: int = 450,
    timeout: int = 600,
    force_json: bool = False,
) -> str:
    payload: Dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "options": {
            "temperature": float(temperature),
            "num_ctx": int(num_ctx),
            "num_predict": int(num_predict),
        },
    }

    if force_json:
        payload["format"] = "json"

    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
    except requests.RequestException as e:
        raise RuntimeError(f"Ollama request failed: {e}")

    if resp.status_code != 200:
        raise RuntimeError(f"Ollama error {resp.status_code}: {resp.text}")

    data = resp.json()
    msg = (data.get("message") or {}).get("content") or ""
    return msg.strip()


def _repair_json_with_model(raw: str) -> Dict[str, Any]:
    system = "You are a JSON repair tool. Output valid JSON only. No markdown."
    user = f"""
Fix this into valid JSON ONLY (no commentary, no code fences).
- Remove any invalid keys like hallmark
- Ensure double quotes
- Ensure proper commas/brackets
- Ensure the JSON is COMPLETE (close strings/arrays/objects)

TEXT:
<<<
{raw[:6000]}
>>>
""".strip()

    fixed = call_ollama(
        system,
        user,
        model=CLEAN_MODEL,
        temperature=0.0,
        num_ctx=2048,
        num_predict=900,
        timeout=CLEAN_TIMEOUT,
        force_json=True,
    )

    block = _extract_json_block(fixed) or fixed
    block = _sanitize_almost_json(block)
    return json.loads(block)


def call_ollama_json(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str,
    temperature: float = 0.0,
    num_ctx: int = 2048,
    num_predict: int = 600,
    timeout: int = 600,
    retry_if_truncated: bool = True,
    retry_num_predict: Optional[int] = None,
) -> Dict[str, Any]:
    raw = call_ollama(
        system_prompt,
        user_prompt,
        model=model,
        temperature=temperature,
        num_ctx=num_ctx,
        num_predict=num_predict,
        timeout=timeout,
        force_json=True,
    )

    # 1) direct parse
    try:
        return json.loads(raw)
    except Exception:
        pass

    # ✅ 1b) retry if it looks truncated
    if retry_if_truncated and _looks_truncated_json(raw):
        raw2 = call_ollama(
            system_prompt,
            user_prompt,
            model=model,
            temperature=temperature,
            num_ctx=num_ctx,
            num_predict=int(retry_num_predict or max(num_predict * 2, 2000)),
            timeout=timeout,
            force_json=True,
        )
        try:
            return json.loads(raw2)
        except Exception:
            raw = raw2  # continue pipeline with latest

    # 2) extract JSON block + sanitize
    block = _extract_json_block(raw)
    block = _sanitize_almost_json(block or raw)

    try:
        return json.loads(block)
    except Exception:
        pass

    # 3) repair using small model
    try:
        return _repair_json_with_model(raw)
    except Exception as e:
        raise RuntimeError(
            "Model did not return valid JSON and repair failed.\n"
            f"Repair error: {e}\n"
            f"Raw output (truncated): {raw[:900]}"
        )
