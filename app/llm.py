"""Optional AI writing through any OpenAI-compatible chat API.

OFF by default. Turned on only when LLM_API_KEY, LLM_BASE_URL and LLM_MODEL are
set as environment variables on the server (never in the code or on GitHub).
When it is off or a call fails, callers fall back to rule-based text.
"""
import json
import math
import time
import urllib.request

from app import config
from app.db.repository import now_iso


def enabled():
    return bool(config.LLM_API_KEY and config.LLM_BASE_URL and config.LLM_MODEL)


def call_model(prompt, purpose, call_log):
    """Return the reply text, or None when AI is off or the call fails."""
    if not enabled():
        return None
    body = json.dumps({"model": config.LLM_MODEL, "temperature": 0,
                       "messages": [{"role": "user", "content": prompt}], "max_tokens": 400}).encode()
    request = urllib.request.Request(config.LLM_BASE_URL.rstrip("/") + "/chat/completions", data=body,
                                     headers={"Content-Type": "application/json",
                                              "Authorization": f"Bearer {config.LLM_API_KEY}"})
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=config.LLM_TIMEOUT_SECONDS) as response:
            reply = json.loads(response.read())["choices"][0]["message"]["content"].strip()
    except Exception:  # noqa: BLE001 - any failure falls back to rule-based text
        return None
    call_log.append({"purpose": purpose, "prompt_characters": len(prompt), "reply_characters": len(reply),
                     "estimated_tokens": math.ceil((len(prompt) + len(reply)) / 4),
                     "seconds": round(time.time() - started, 3), "called_at": now_iso()})
    return reply
