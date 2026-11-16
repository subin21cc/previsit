"""범위(A/B/C)·보류 판정, 이전 처방 대조, 의사용 초안 생성.

라벨은 LLM 이 정하지 않는다. 슬롯 상태와 기록 대조 결과로 코드가 정한다.
LLM 은 문장만 다듬고, 숫자·'없음' 표현이 근거와 어긋나면 템플릿 문장으로 되돌린다.
"""
from __future__ import annotations

import json
import re
from datetime import date

from ..config import settings
from . import llm, rules
from .slots import ANSWERED, DECLINED, INCONSISTENT, NOT_ASKED, SLOT_KEYS, SLOTS, STATUS_KO, UNKNOWN

SCOPE_KO = {"A": "반복 처방 검토", "B": "참고 자료 검토", "C": "처방 지원 보류"}
SERIOUS_RE = re.compile(r"(체중이?\s?(많이\s?)?(빠|줄)|살이\s?(많이\s?)?빠|혈변|피가\s?섞인|검은\s?변|멍울|혹이\s?(만져|생겼))")

LABEL_EVIDENCE = "전사 근거 연결됨"
LABEL_MATCH = "기록과 일치"
LABEL_MISMATCH = "진술·기록 불일치"
LABEL_UNVERIFIED = "정보 미확인"
LABEL_CHECK = "확인 필요"


# ---------------- 범위·보류 ----------------

def initial_scope(patient: dict) -> tuple[str, list[str]]:
    reasons = []
    if patient.get("visit_type") == "초진":
        reasons.append("초진")
    if patient.get("age", 99) < 15:
        reasons.append("소아")
    if patient.get("pregnant"):
        reasons.append("임신 중")
    if reasons:
        return "C", reasons
    pv = patient.get("prior_visits") or []
    if pv and pv[0].get("prescriptions") and patient.get("conditions"):
        days = (settings.today - date.fromisoformat(pv[0]["date"])).days
        diag = pv[0].get("diagnosis", "")
        if days <= 92 and any(c in diag or diag in c for c in patient["conditions"]):
            return "A", [f"만성질환({pv[0]['diagnosis']}) 재진, 최근 처방 {days}일 전"]
        return "B", [f"마지막 진료 {days}일 전 또는 다른 질환" ]
    return "B", ["반복 처방 기록 없음"]


def decide_scope_and_hold(s: dict) -> None:
    init, reasons = initial_scope(s["patient"])
    final = init
    all_text = " ".join(u["text"] for u in s["utterances"])
    if s["flags"]["emergency"]:
        final = "C"
        reasons = reasons + [f"응급 신호: {s['flags']['emergency_reason']}"]
    elif SERIOUS_RE.search(all_text):
        final = "C"
        reasons = reasons + ["중증 의심 표현"]
    hold = []
    if s["flags"]["emergency"]:
        hold.append("응급 신호로 문진 중단")
    elif init == "A":
        if s["flags"]["new_symptom"]:
            hold.append("새로 생긴 증상")
        for k, v in s["slots"].items():
            if v["status"] == INCONSISTENT:
                hold.append(f"진술 불일치: {SLOTS[k]['label']}")
        med = med_rows(s)
        if any(r["label"] in (LABEL_UNVERIFIED, LABEL_MISMATCH) for r in med):
            hold.append("복용 약 정보 불확실")
        mc = s["slots"]["med_change"]
        if mc["status"] == ANSWERED and rules.med_changed(mc["value"] or ""):
            hold.append("최근 약 변경 있음")
        if final == "C":
            hold.append("중증 의심")
    s["scope"] = {"initial": init, "final": final, "label": SCOPE_KO[final], "reasons": reasons}
    s["hold"] = {"on": bool(hold), "reasons": hold}


# ---------------- 이전 처방 대조 ----------------

def med_rows(s: dict) -> list[dict]:
    pv = s["patient"].get("prior_visits") or []
    if not pv:
        return []
    rx = pv[0].get("prescriptions", [])
    m = s["slots"]["medication"]
    text = m["value"] or ""
    rows = []
    for i, r in enumerate(rx):
        if m["status"] in (NOT_ASKED,):
            label, stmt = LABEL_UNVERIFIED, "묻지 않음"
        elif m["status"] in (UNKNOWN, DECLINED):
            label, stmt = LABEL_UNVERIFIED, f"{STATUS_KO[m['status']]}: “{text}”"
        elif m["status"] == INCONSISTENT:
            label, stmt = LABEL_MISMATCH, f"말을 바꿈: “{text}”"
        elif rules.STOPPED_RE.search(text) or rules.MISSED_RE.search(text):
            label, stmt = LABEL_MISMATCH, f"“{text}”"
        elif r["drug"] in text or rules.ADHERENCE_RE.search(text) or "약" in text:
            label, stmt = LABEL_MATCH, f"“{text}”"
        else:
            label, stmt = LABEL_UNVERIFIED, f"“{text}”"
        rows.append({
            "id": f"med-{i}", "kind": "med", "drug": r["drug"], "dose": r["dose"], "freq": r["freq"],
            "days": r.get("days"), "statement": stmt, "label": label,
            "needs_check": label != LABEL_MATCH, "evidence": list(m["evidence"]),
            "record_date": pv[0]["date"],
        })
    return rows


# ---------------- 초안 ----------------

def _template_sentence(k: str, v: dict) -> str:
    lab = SLOTS[k]["label"]
    val = v["value"] or ""
    if v["status"] == UNKNOWN:
        return f"{lab}: 모른다고 답함 (“{val}”)"
    if v["status"] == DECLINED:
        return f"{lab}: 답하지 않음"
    if v["status"] == INCONSISTENT:
        prev = v["history"][-1]["value"] if v["history"] else ""
        return f"{lab}: {val} — 처음에는 “{prev}”라고 했다가 고침"
    return f"{lab}: {val}"


def _llm_sentences(s: dict) -> dict | None:
    if not llm.available():
        return None
    payload = {k: {"status": v["status"], "value": v["value"],
                   "previous": v["history"][-1]["value"] if v["history"] else None,
                   "quotes": [u["text"] for u in s["utterances"] if u["id"] in v["evidence"]]}
               for k, v in s["slots"].items() if v["status"] != NOT_ASKED}
    out = llm.call_json(llm.prompt("draft"), json.dumps(payload, ensure_ascii=False), llm.DRAFT_SCHEMA)
    return out


def _sentence_ok(sentence: str, v: dict, quotes: str) -> tuple[bool, str]:
    if v["status"] == UNKNOWN and re.search(r"없(음|다|었)", sentence) and "모른" not in sentence:
        return False, "모름을 없음으로 씀"
    for num in re.findall(r"\d+", sentence):
        if num not in quotes:
            return False, f"근거에 없는 숫자 {num}"
    return True, ""


def build_draft(s: dict) -> dict:
    llm_out = None if s["flags"]["emergency"] else _llm_sentences(s)
    llm_map = {x["slot"]: x for x in (llm_out or {}).get("sentences", [])}
    items = []
    for k in SLOT_KEYS:
        v = s["slots"][k]
        if v["status"] == NOT_ASKED:
            continue
        quotes = " ".join(u["text"] for u in s["utterances"] if u["id"] in v["evidence"])
        text, source, uncertain = _template_sentence(k, v), "template", False
        if k in llm_map:
            ok, why = _sentence_ok(llm_map[k]["text"], v, quotes)
            if ok:
                text, source, uncertain = llm_map[k]["text"], "llm", llm_map[k]["uncertain"]
            else:
                s["engine"]["guard_fixes"].append(f"초안 {SLOTS[k]['label']}: {why} → 템플릿 문장 사용")
        if v["status"] == ANSWERED:
            label = LABEL_EVIDENCE
        elif v["status"] == INCONSISTENT:
            label = "진술 불일치"
        else:
            label = LABEL_UNVERIFIED if v["status"] == UNKNOWN else "답하지 않음"
        needs = v["status"] != ANSWERED or uncertain
        if k == "chief" and s["flags"]["new_symptom"]:
            needs = True
        items.append({
            "id": f"hpi-{k}", "kind": "hpi", "slot": k, "slot_label": SLOTS[k]["label"],
            "text": text, "status": v["status"], "status_ko": STATUS_KO[v["status"]],
            "label": label, "needs_check": needs, "evidence": list(v["evidence"]),
            "history": v["history"], "source": source,
        })
    meds = med_rows(s)
    rx_item = None
    if s["scope"]["initial"] == "A" and meds:
        rx_item = {
            "id": "rx", "kind": "rx_decision",
            "text": "이전 처방을 그대로 연결할까요?" if not s["hold"]["on"] else "용량·약을 그대로 둘까요?",
            "label": LABEL_CHECK if s["hold"]["on"] else "자동 연결 가능",
            "needs_check": s["hold"]["on"], "evidence": [], "reasons": s["hold"]["reasons"],
        }
    q = s["slots"]["questions"]
    patient_questions = []
    if q["status"] == ANSWERED and rules.classify_answer(q["value"] or "") == "answered":
        patient_questions.append({"text": q["value"], "evidence": q["evidence"],
                                  "needs_doctor": True})
    change = (llm_out or {}).get("change_summary") or ""
    if not change and s["flags"]["new_symptom"]:
        onset = s["slots"]["onset"]["value"]
        change = f"{s['flags']['new_symptom_text']}" + (f" — 새로 생김, {onset}" if onset else " — 새로 생김")
    not_asked = [SLOTS[k]["label"] for k in SLOT_KEYS
                 if s["slots"][k]["status"] == NOT_ASKED and k in _asked_track(s)]
    return {
        "items": items, "meds": meds, "rx": rx_item, "patient_questions": patient_questions,
        "change": change, "not_asked": not_asked,
        "engine": "llm" if llm_out else "rule",
        "duration_sec": _duration(s),
    }


def _asked_track(s: dict) -> list[str]:
    from .interview import _track_slots
    if s["track"] in ("symptom", "routine"):
        return _track_slots(s)
    return []


def _duration(s: dict) -> int:
    from datetime import datetime
    us = s["utterances"]
    if len(us) < 2:
        return 0
    a = datetime.fromisoformat(s["created_at"])
    b = datetime.fromisoformat(us[-1]["t"])
    return max(0, int((b - a).total_seconds()))
