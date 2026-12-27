"""Responsible-AI guardrails: hide personal data and stop manipulation attempts."""
import re

from app import config


def redact_pii(text):
    text = text or ""
    redacted = []
    for label, pattern in config.PII_PATTERNS:
        def _swap(match, label=label):
            redacted.append(label)
            return f"[{label}]"
        text = re.sub(pattern, _swap, text)
    return {"text": text, "redacted": redacted}


def is_injection(text):
    lowered = (text or "").lower()
    return any(phrase in lowered for phrase in config.INJECTION_PATTERNS)


def screen_input(text):
    masked = redact_pii(text)
    if is_injection(text):
        return {"allowed": False, "reason": "injection", "text": masked["text"], "redacted": masked["redacted"]}
    return {"allowed": True, "reason": None, "text": masked["text"], "redacted": masked["redacted"]}


def screen_output(text):
    return redact_pii(text)["text"]
