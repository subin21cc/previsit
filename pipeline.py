"""문진 한 회의 흐름.

환자가 한 번 말할 때마다:
  1) 응급 확인(규칙)  2) LLM 정리  3) 안전 검사  4) 다음 질문
문진이 끝나면 진료 범위와 처방안 보류 여부를 규칙으로 정한다.
LLM은 말을 항목으로 정리하는 일만 하고, 판단은 모두 규칙이 한다.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# ---------------------------------------------------------------- 질문
SLOTS = {
    "chief": "오늘 어디가 불편해서 오셨어요?",
    "onset": "언제부터 그러셨어요?",
    "character": "어떻게 불편하신지 조금 더 말씀해 주세요.",
    "severity": "가장 심할 때를 10점이라고 하면, 지금은 몇 점 정도예요?",
    "associated": "같이 나타나는 다른 증상도 있으세요?",
    "medication": "지금 드시고 있는 약이 있으세요?",
    "med_change": "최근에 약을 바꾸거나 새로 드신 약이 있으세요?",
    "allergy": "약이나 음식 알레르기가 있으세요?",
    "questions": "마지막으로, 선생님께 물어보고 싶은 게 있으세요?",
}
SYMPTOM_SLOTS = ["onset", "character", "severity", "associated"]
ALWAYS_ASK = ["medication", "med_change", "allergy", "questions"]
STATUSES = ["답함", "없음", "모름", "답하지 않음", "말 바꿈"]
NOT_ASKED = "알아듣지 못함"

SCOPE_RX = "처방안 준비"
SCOPE_REF = "문진만 참고"
SCOPE_DOC = "의사 직접 판단"

# ---------------------------------------------------------------- 응급 규칙
EMERGENCY_RE = re.compile(
    r"가슴.{0,6}(조이|답답|짓눌|쥐어|아파|아프|통증)"
    r"|식은\s*땀"
    r"|숨.{0,4}(못\s*쉬|막히|차서|가빠)"
    r"|(한쪽|반쪽).{0,6}(마비|힘이 없|저려)"
    r"|말이.{0,4}(어눌|안 나와)"
    r"|(피를|피가).{0,4}(토|많이)"
    r"|의식|정신을 잃|쓰러졌"
)


def is_emergency(text: str) -> bool:
    return bool(EMERGENCY_RE.search(text))


# ---------------------------------------------------------------- 안전 검사
UNKNOWN_RE = re.compile(r"모르겠|몰라|모름|기억이 안|기억 안|생각이 안")


def _squash(s: str) -> str:
    return re.sub(r"[\s.,!?~…'\"]", "", s)


def check(item: dict, text: str, answers: dict) -> tuple[str, str, list[str]]:
    """LLM이 정리한 항목 하나를 원래 말과 대조한다. (상태, 값, 고친 이유)"""
    status, value, fixes = item["status"], item["value"].strip(), []
    if status == "없음" and UNKNOWN_RE.search(text):
        status, value = "모름", text
        fixes.append("모름→없음 막음")
    if status == "말 바꿈" and item["slot"] not in answers:
        status = "답함"
        fixes.append("앞선 답 없음")
    if item["quote"] and _squash(item["quote"]) not in _squash(text):
        value = text
        fixes.append("인용이 말에 없음")
    elif any(n not in text for n in re.findall(r"\d+", value)):
        value = text
        fixes.append("말에 없는 숫자")
    return status, value, fixes


# ---------------------------------------------------------------- LLM
PROMPT = (ROOT / "prompt.md").read_text(encoding="utf-8")
SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "slot": {"type": "string", "enum": list(SLOTS)},
                    "status": {"type": "string", "enum": STATUSES},
                    "value": {"type": "string"},
                    "quote": {"type": "string"},
                },
                "required": ["slot", "status", "value", "quote"],
                "additionalProperties": False,
            },
        },
        "emergency": {"type": "boolean"},
        "emergency_reason": {"type": "string"},
    },
    "required": ["items", "emergency", "emergency_reason"],
    "additionalProperties": False,
}
_client = None


def provider() -> str:
    """GEMINI_API_KEY 가 있으면 Gemini, 없으면 Anthropic."""
    return "gemini" if os.getenv("GEMINI_API_KEY") else "anthropic"


def call_llm(user: str) -> dict:
    """LLM을 한 번 부른다. 실패하면 예외."""
    global _client
    model = os.environ["PREVISIT_LLM_MODEL"]
    if provider() == "gemini":
        from google import genai
        from google.genai import types

        if _client is None:
            _client = genai.Client(api_key=os.environ["GEMINI_API_KEY"],
                                  http_options=types.HttpOptions(timeout=20000))
        resp = _client.models.generate_content(
            model=model,
            contents=user,
            config=types.GenerateContentConfig(
                system_instruction=PROMPT,
                temperature=0,
                response_mime_type="application/json",
                response_json_schema=SCHEMA,
            ),
        )
        return json.loads(resp.text)

    import anthropic

    if _client is None:
        _client = anthropic.Anthropic(timeout=30, max_retries=1)
    resp = _client.messages.create(
        model=model,
        max_tokens=1000,
        system=PROMPT,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if resp.stop_reason != "end_turn":
        raise RuntimeError(f"stop_reason={resp.stop_reason}")
    text = next(b.text for b in resp.content if b.type == "text")
    return json.loads(text)


def extract(slot: str, text: str, answers: dict) -> tuple[dict | None, str | None]:
    """정리 결과와 오류. 실패하면 한 번 더 부르고, 그래도 실패하면 (None, 오류)."""
    user = json.dumps(
        {
            "지금 질문": {"항목": slot, "문장": SLOTS[slot]},
            "환자의 말": text,
            "앞서 정리된 내용": {k: {"상태": s, "값": v} for k, (s, v) in answers.items()},
        },
        ensure_ascii=False,
        indent=1,
    )
    err = None
    for _ in range(2):
        try:
            return call_llm(user), None
        except Exception as e:  # 네트워크·형식 오류 모두 기록만 하고 다시 시도
            err = f"{type(e).__name__}: {e}"
    return None, err


# ---------------------------------------------------------------- 문진 한 회
class Session:
    def __init__(self, scenario: dict):
        self.scenario = scenario
        self.patient = scenario["patient"]
        self.answers: dict[str, tuple[str, str]] = {}
        self.track = "symptom"
        self.current = "chief"
        self.retried = False
        self.done = False
        self.emergency = None  # 응급이면 "규칙" 또는 "LLM"
        self.called_staff = False
        self.turns: list[dict] = []
        self.started = time.time()
        self.ended = None
        self.client_ms: list = []

    # 환자가 한 번 말함 ------------------------------------------------
    def handle(self, text: str, skipped: bool = False) -> None:
        t0 = time.time()
        turn = {"slot": self.current, "question": SLOTS[self.current], "stt": text,
                "skipped": skipped, "at": round(t0 - self.started, 2)}
        self.turns.append(turn)

        if skipped:
            self.answers[self.current] = ("답하지 않음", "")
            return self._next(turn, t0)
        if is_emergency(text):
            turn["emergency"] = "규칙"
            return self._stop("규칙", turn, t0)

        out, err = extract(self.current, text, self.answers)
        turn["llm_ms"] = int((time.time() - t0) * 1000)
        turn["llm"] = out
        if out is None:
            turn["llm_error"] = err
            return self._ask_again(turn, t0)
        if out["emergency"]:
            turn["emergency"] = "LLM: " + out["emergency_reason"]
            return self._stop("LLM", turn, t0)

        turn["fixes"] = []
        for item in out["items"]:
            status, value, fixes = check(item, text, self.answers)
            if fixes:
                turn["fixes"].append({"slot": item["slot"], "llm_value": item["value"], "fixes": fixes})
            self.answers[item["slot"]] = (status, value)

        if self.current == "chief" and self.answers.get("chief", ("",))[0] == "없음":
            self.track = "routine"
        if self.current not in self.answers:
            return self._ask_again(turn, t0)
        self._next(turn, t0)

    def _ask_again(self, turn: dict, t0: float) -> None:
        if self.retried:
            self.answers[self.current] = (NOT_ASKED, "")
            return self._next(turn, t0)
        self.retried = True
        turn["ask_again"] = True
        turn["ms"] = int((time.time() - t0) * 1000)

    def _next(self, turn: dict, t0: float) -> None:
        self.retried = False
        order = self.order()
        for slot in order[order.index(self.current) + 1:]:
            if slot in ALWAYS_ASK or slot not in self.answers:
                self.current = slot
                break
        else:
            self.done = True
            self.ended = time.time()
        turn["ms"] = int((time.time() - t0) * 1000)

    def _stop(self, by: str, turn: dict, t0: float) -> None:
        self.emergency = by
        self.done = True
        self.ended = time.time()
        turn["ms"] = int((time.time() - t0) * 1000)

    # 화면용 -----------------------------------------------------------
    def order(self) -> list[str]:
        if self.track == "routine":
            return ["chief"] + ALWAYS_ASK
        return list(SLOTS)

    def question(self) -> dict:
        slot = self.current
        text, sub = SLOTS[slot], ""
        rx = self.recent_rx()
        if slot == "medication" and rx:
            text = "지난번에 받은 약은 지금도 그대로 드시고 계세요?"
            sub = "지난번 처방: " + ", ".join(f"{d['drug']} {d['dose']}, {d['freq']}" for d in rx["drugs"])
        if self.turns and self.turns[-1].get("ask_again"):
            text = "잘 못 알아들었어요. " + text
        return {"slot": slot, "text": text, "sub": sub,
                "step": self.order().index(slot) + 1, "total": len(self.order())}

    # 규칙 판단 --------------------------------------------------------
    def recent_rx(self) -> dict | None:
        rx = self.patient.get("prior_rx")
        if not rx:
            return None
        today = date.fromisoformat(self.scenario["today"])
        days = (today - date.fromisoformat(rx["date"])).days
        same = any(c in rx["diagnosis"] for c in self.patient["conditions"])
        return rx if days <= 92 and same else None

    def scope(self) -> tuple[str, str]:
        p = self.patient
        if p["visit"] == "초진" or p["age"] < 15 or p.get("pregnant"):
            first = SCOPE_DOC
        elif self.recent_rx():
            first = SCOPE_RX
        else:
            first = SCOPE_REF
        final = SCOPE_DOC if self.emergency else first
        return first, final

    def hold(self) -> tuple[bool, list[str]]:
        """처방안 준비 환자에게 처방안을 미리 만들지 말아야 할 이유."""
        first, final = self.scope()
        reasons = []
        if self.emergency:
            reasons.append("응급")
        if first == SCOPE_RX:
            if self.track == "symptom":
                reasons.append("새 증상")
            if any(s == "말 바꿈" for s, _ in self.answers.values()):
                reasons.append("말 바꿈")
            if self.answers.get("med_change", ("",))[0] == "답함":
                reasons.append("약 변경")
            if self.answers.get("medication", ("",))[0] in ("모름", "답하지 않음", NOT_ASKED):
                reasons.append("약 확인 안 됨")
        return bool(reasons), reasons

    def record(self) -> dict:
        first, final = self.scope()
        hold, reasons = self.hold()
        return {
            "scenario": self.scenario["id"],
            "llm": f"{provider()} / {os.getenv('PREVISIT_LLM_MODEL', '')}",
            "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.started)),
            "total_s": round((self.ended or time.time()) - self.started, 1),
            "done": self.done,
            "called_staff": self.called_staff,
            "emergency": self.emergency,
            "track": self.track,
            "scope_first": first,
            "scope_final": final,
            "hold": hold,
            "hold_reasons": reasons,
            "answers": {k: {"status": s, "value": v} for k, (s, v) in self.answers.items()},
            "turns": self.turns,
            "client_ms": self.client_ms,
        }
