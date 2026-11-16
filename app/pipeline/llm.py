"""LLM 호출 래퍼.

- API 키와 모델 ID(PREVISIT_LLM_MODEL)가 모두 있어야 켜진다. 모델 ID 는 코드에 적지 않는다.
- 출력은 JSON 스키마로 강제(structured output)하고, 실패하면 None 을 돌려준다.
  호출한 쪽은 None 이면 규칙 모드로 처리한다. 오류 내용은 last_error 로 화면에 보인다.
"""
from __future__ import annotations

import json
import time
from typing import Any

from ..config import PROMPTS, settings

_client = None
state: dict[str, Any] = {"last_error": None, "calls": 0, "failures": 0, "last_ms": None}


def available() -> bool:
    return settings.llm_on


def _get_client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(api_key=settings.api_key, max_retries=2, timeout=40)
    return _client


def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


def call_json(system: str, user: str, schema: dict, max_tokens: int = 2000) -> dict | None:
    if not available():
        return None
    import anthropic

    client = _get_client()
    kwargs: dict[str, Any] = dict(
        model=settings.llm_model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
    )
    t0 = time.time()
    state["calls"] += 1
    try:
        if settings.llm_fallbacks:
            resp = client.beta.messages.create(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
            )
        else:
            resp = client.messages.create(**kwargs)
    except anthropic.APIConnectionError as e:
        return _fail(f"연결 실패: {e}")
    except anthropic.RateLimitError as e:
        return _fail(f"요청 한도 초과(429): {e.message}")
    except anthropic.BadRequestError as e:
        return _fail(f"잘못된 요청(400): {e.message}")
    except anthropic.APIStatusError as e:
        return _fail(f"API 오류({e.status_code}): {e.message}")
    state["last_ms"] = int((time.time() - t0) * 1000)
    if resp.stop_reason == "refusal":
        return _fail("모델이 응답을 거절함")
    if resp.stop_reason == "max_tokens":
        return _fail("출력이 길이 제한에 걸림")
    text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return _fail("JSON 파싱 실패")
    state["last_error"] = None
    return data


def _fail(msg: str) -> None:
    state["failures"] += 1
    state["last_error"] = msg
    return None


def status() -> dict:
    return {
        "key_set": bool(settings.api_key),
        "model_set": bool(settings.llm_model),
        "mode": settings.llm_mode,
        "on": available(),
        "fallbacks": settings.llm_fallbacks,
        **state,
    }


# ---------------- 스키마 ----------------
SLOT_ENUM = [
    "chief", "site", "onset", "character", "severity", "aggravating",
    "associated", "medication", "med_change", "allergy", "wish", "questions",
]

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "emergency": {"type": "boolean"},
        "emergency_reason": {"type": "string"},
        "is_correction": {"type": "boolean"},
        "updates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "slot": {"type": "string", "enum": SLOT_ENUM},
                    "status": {"type": "string", "enum": ["answered", "unknown", "declined", "none"]},
                    "value": {"type": "string"},
                    "quote": {"type": "string"},
                },
                "required": ["slot", "status", "value", "quote"],
                "additionalProperties": False,
            },
        },
        "new_symptom": {"type": "boolean"},
        "track": {"type": "string", "enum": ["symptom", "routine", "keep"]},
    },
    "required": ["emergency", "emergency_reason", "is_correction", "updates", "new_symptom", "track"],
    "additionalProperties": False,
}

DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "sentences": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "slot": {"type": "string", "enum": SLOT_ENUM},
                    "text": {"type": "string"},
                    "uncertain": {"type": "boolean"},
                },
                "required": ["slot", "text", "uncertain"],
                "additionalProperties": False,
            },
        },
        "change_summary": {"type": "string"},
    },
    "required": ["sentences", "change_summary"],
    "additionalProperties": False,
}

GUIDE_SCHEMA = {
    "type": "object",
    "properties": {"plain": {"type": "string"}},
    "required": ["plain"],
    "additionalProperties": False,
}
