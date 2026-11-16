"""환자 안내문. 약 이름·용량·횟수·일수·다음 방문일은 승인된 처방에서 글자 그대로 복사하고,
LLM 은 의사 설명을 쉬운 말로 바꾸는 일만 한다. 바꾼 문장에 새 숫자·약 이름이 들어가면 원문을 쓴다."""
from __future__ import annotations

import json
import re

from . import llm

PLAIN_WORDS = {
    "용량을 감량했습니다": "약의 양을 줄였습니다",
    "용량을 증량했습니다": "약의 양을 늘렸습니다",
    "감량했습니다": "줄였습니다",
    "증량했습니다": "늘렸습니다",
    "내원하세요": "병원에 오세요",
    "내원해 주세요": "병원에 와 주세요",
    "복용하세요": "드세요",
    "기립성 저혈압": "일어날 때 혈압이 떨어져 어지러운 것",
    "기상 시": "아침에 일어날 때",
    "감량": "양을 줄임",
    "증량": "양을 늘림",
    "용량": "약의 양",
    "복용": "드시기",
    "처방했습니다": "드렸습니다",
    "투약": "약 드시기",
    "이상반응": "부작용",
    "경과 관찰": "지켜보기",
    "내원": "병원에 오기",
    "상기도 감염": "목·코 감기",
    "소염진통제": "염증과 통증을 줄이는 약",
}

DUR_RULES = [
    ({"페니실린"}, {"아목시실린", "아목시실린클라불란산", "페니실린"}, "페니실린 알레르기 기록이 있는데 페니실린 계열 약이 들어 있어요."),
    ({"아스피린"}, {"아스피린"}, "아스피린 부작용 기록이 있는 환자예요."),
]


def rule_plain(text: str) -> str:
    out = text
    for k in sorted(PLAIN_WORDS, key=len, reverse=True):
        out = out.replace(k, PLAIN_WORDS[k])
    return out


def _numbers_ok(src: str, out: str, drugs: list[str]) -> bool:
    for n in re.findall(r"\d+", out):
        if n not in src:
            return False
    for d in drugs:
        if d in out and d not in src:
            return False
    return True


def dur_check(patient: dict, prescription: list[dict]) -> list[str]:
    allergies = " ".join(patient.get("allergies") or [])
    names = {r["drug"] for r in prescription}
    warns = []
    for allergy, drugs, msg in DUR_RULES:
        if any(a in allergies for a in allergy) and names & drugs:
            warns.append(msg)
    seen = set()
    for r in prescription:
        if r["drug"] in seen:
            warns.append(f"{r['drug']} 이(가) 두 번 들어 있어요.")
        seen.add(r["drug"])
    return warns


def build_guide(patient: dict, prescription: list[dict], explanation: str, next_visit: str) -> dict:
    meds = [{"drug": r["drug"], "dose": r["dose"], "freq": r["freq"], "days": r.get("days")}
            for r in prescription]
    plain, engine, note = rule_plain(explanation), "rule", ""
    if explanation.strip() and llm.available():
        out = llm.call_json(llm.prompt("guide"),
                            json.dumps({"doctor_explanation": explanation}, ensure_ascii=False),
                            llm.GUIDE_SCHEMA, max_tokens=800)
        if out and out.get("plain"):
            if _numbers_ok(explanation, out["plain"], [m["drug"] for m in meds]):
                plain, engine = out["plain"], "llm"
            else:
                note = "쉬운 말 변환에 원문에 없는 숫자·약 이름이 들어가 원문 설명을 그대로 썼어요."
    return {
        "patient": f"{patient['name']} 님",
        "meds": meds,
        "explanation_plain": plain,
        "explanation_original": explanation,
        "next_visit": next_visit,
        "engine": engine,
        "note": note,
        "values_match": verify_guide(meds, prescription),
    }


def verify_guide(meds: list[dict], prescription: list[dict]) -> bool:
    if len(meds) != len(prescription):
        return False
    for a, b in zip(meds, prescription):
        for k in ("drug", "dose", "freq"):
            if a[k] != b[k]:
                return False
        if a.get("days") != b.get("days"):
            return False
    return True
