"""문진 진행: 발화 1개를 받아 응급 확인 → 슬롯 갱신 → 다음 질문 선택까지 처리한다.

흐름
  1) 응급 신호(규칙 OR LLM) → 문진 즉시 중단, 직원 호출
  2) 첫 진술이면 경로(증상/정기) 결정 + 이미 말한 정보(시기·부위·정도) 채우기
  3) "아, 아니다" 같은 정정이면 직전 슬롯을 '진술 불일치'로 바꾸고 같은 질문을 다시 보여 줌
  4) 지금 묻는 슬롯을 채움 (LLM 결과는 규칙 안전장치를 통과해야 반영)
  5) 다음 질문 선택, 더 없으면 범위·보류 판정 후 의사용 초안 생성
"""
from __future__ import annotations

import json
import re

from .. import store
from . import llm, rules
from .review import build_draft, decide_scope_and_hold
from .slots import (
    ANSWERED, DECLINED, INCONSISTENT, NOT_ASKED, ROUTINE_TRACK, SLOTS, SYMPTOM_TRACK,
    UNKNOWN, empty_slots,
)


# ---------------- 세션 생성 ----------------

def new_session(patient: dict, scenario_id: str | None = None) -> dict:
    s = {
        "id": store.new_id("S"),
        "patient_id": patient["id"],
        "patient": patient,
        "scenario_id": scenario_id,
        "created_at": store.now_iso(),
        "status": "interviewing",  # interviewing | emergency | ready | approved | held
        "track": None,
        "utterances": [],
        "slots": empty_slots(),
        "pending": "chief",
        "asked_order": ["chief"],
        "flags": {"new_symptom": False, "new_symptom_text": "", "emergency": False,
                  "emergency_reason": "", "guardian": False},
        "engine": {"llm_used": 0, "rule_used": 0, "guard_fixes": [], "errors": []},
        "alerts": [],
    }
    return s


# ---------------- 질문 ----------------

def _track_slots(s: dict) -> list[str]:
    base = SYMPTOM_TRACK if s["track"] == "symptom" else ROUTINE_TRACK
    out = []
    for k in base:
        if k == "allergy" and s["patient"].get("allergies") is not None:
            continue
        out.append(k)
    return out


def _last_rx(patient: dict) -> list[dict]:
    pv = patient.get("prior_visits") or []
    return pv[0].get("prescriptions", []) if pv else []


def question_for(s: dict) -> dict | None:
    k = s["pending"]
    if not k:
        return None
    d = SLOTS[k]
    text, sub, options = d["q"], d.get("sub", "말로 하거나, 아래에서 골라 주세요"), d["options"]
    if k == "medication":
        rx = _last_rx(s["patient"])
        if rx:
            text = d["q_prior"]
            sub = "지난번 약: " + ", ".join(f"{r['drug']} {r['dose']} ({r['freq']})" for r in rx)
        else:
            options = d["options_first"]
    if k == "chief":
        total = None
        idx = 0
    else:
        track = _track_slots(s)
        total = len(track)
        idx = track.index(k) + 1 if k in track else total
    return {"slot": k, "label": d["label"], "text": text, "sub": sub, "options": options,
            "progress": {"index": idx, "total": total}}


def _next_pending(s: dict) -> str | None:
    for k in _track_slots(s):
        if s["slots"][k]["status"] == NOT_ASKED:
            return k
    return None


# ---------------- 슬롯 쓰기 ----------------

def _set_slot(s: dict, slot: str, status: str, value: str | None, uid: str, source: str) -> None:
    cur = s["slots"][slot]
    if cur["status"] != NOT_ASKED:
        cur["history"].append({"status": cur["status"], "value": cur["value"], "evidence": list(cur["evidence"])})
    cur["status"] = status
    cur["value"] = value
    if uid not in cur["evidence"]:
        cur["evidence"].append(uid)
    cur["source"] = source


def _rule_status(text: str, slot: str | None = None) -> tuple[str, str]:
    c = rules.classify_answer(text, slot)
    t = rules.clean(text)
    if c == "declined":
        return DECLINED, t
    if c == "unknown":
        return UNKNOWN, t
    return ANSWERED, t  # '없어요'도 '응답함'이다(값은 원문 유지) — '모름'과 구별된다.


# ---------------- LLM 추출 + 안전장치 ----------------

def _llm_extract(s: dict, text: str, asked: str) -> dict | None:
    if not llm.available():
        return None
    state = {k: {"status": v["status"], "value": v["value"]} for k, v in s["slots"].items()
             if v["status"] != NOT_ASKED}
    prior = s["patient"].get("prior_visits") or []
    user = json.dumps({
        "asked_slot": asked,
        "question": SLOTS[asked]["q"],
        "utterance": text,
        "current_state": state,
        "last_answered_slot": _last_answered(s),
        "prior_visit": prior[0] if prior else None,
        "conditions": s["patient"].get("conditions", []),
    }, ensure_ascii=False)
    return llm.call_json(llm.prompt("extract"), user, llm.EXTRACT_SCHEMA, max_tokens=1200)


def _guard_update(s: dict, text: str, u: dict) -> tuple[str, str] | None:
    """LLM 이 낸 슬롯 하나를 검사. 통과하면 (status, value), 버리면 None."""
    rule_c = rules.classify_answer(text, u["slot"])
    status, value, quote = u["status"], (u["value"] or "").strip(), (u["quote"] or "").strip()
    # 1) 모름 → 없음 금지
    if rule_c == "unknown" and status == "none":
        s["engine"]["guard_fixes"].append(f"{u['slot']}: 모름→없음 변환 차단")
        return UNKNOWN, rules.clean(text)
    if status == "none":
        status = ANSWERED
    # 2) 근거 인용은 발화 안에 글자 그대로 있어야 함
    if quote and quote not in text:
        s["engine"]["guard_fixes"].append(f"{u['slot']}: 발화에 없는 인용 → 원문으로 대체")
        value = rules.clean(text)
    # 3) 값에 들어간 숫자는 발화에 있어야 함
    import re
    for num in re.findall(r"\d+", value):
        if num not in text:
            s["engine"]["guard_fixes"].append(f"{u['slot']}: 발화에 없는 숫자 '{num}' → 원문으로 대체")
            value = rules.clean(text)
            break
    return status, value


def _last_answered(s: dict) -> str | None:
    for k in reversed(s["asked_order"]):
        if k != s["pending"] and s["slots"][k]["status"] != NOT_ASKED:
            return k
    return None


# ---------------- 메인 ----------------

def handle_utterance(s: dict, text: str, source: str = "text") -> dict:
    """발화를 처리하고 {"event": ..., "question": ...} 를 돌려준다. s 는 제자리에서 바뀐다."""
    text = (text or "").strip()
    if not text:
        return {"event": "empty", "question": question_for(s)}
    asked = s["pending"]
    uid = f"U{len(s['utterances']) + 1}"
    s["utterances"].append({"id": uid, "t": store.now_iso(), "slot_asked": asked,
                            "question": SLOTS[asked]["q"] if asked else None,
                            "text": text, "source": source})
    if rules.GUARDIAN_RE.search(text):
        s["flags"]["guardian"] = True

    llm_out = None
    if s["status"] in ("interviewing", "ready") and asked:
        llm_out = _llm_extract(s, text, asked)
    if llm_out is None:
        s["engine"]["rule_used"] += 1
        if llm.available() and llm.state.get("last_error"):
            err = llm.state["last_error"]
            if err not in s["engine"]["errors"]:
                s["engine"]["errors"].append(err)
    else:
        s["engine"]["llm_used"] += 1

    # 1) 응급: 규칙 OR LLM
    emg, reason = rules.detect_emergency(text)
    if not emg and llm_out and llm_out.get("emergency"):
        emg, reason = True, llm_out.get("emergency_reason") or "LLM 판단"
    if emg:
        return _trigger_emergency(s, reason, uid)

    if asked is None:
        # 문진이 끝난 뒤 들어온 말: 정정만 받는다
        is_corr, after = rules.split_correction(text)
        last = _last_answered(s)
        if is_corr and last:
            _set_slot(s, last, INCONSISTENT, rules.clean(after), uid, "correction")
            finish(s)
            return {"event": "correction", "slot": last, "question": None}
        return {"event": "done", "question": None}

    # 2) 첫 진술
    if asked == "chief":
        _handle_opening(s, text, uid, llm_out)
    else:
        # 3) 다른 질문에 대한 답으로 들어온 정정 ("아, 아니다 …")
        is_corr, after = rules.split_correction(text)
        llm_corr = bool(llm_out and llm_out.get("is_correction"))
        starts_with_corr = is_corr and rules.CORRECTION_RE.search(text[:12] or "")
        last = _last_answered(s)
        if (starts_with_corr or (llm_corr and is_corr)) and last:
            _set_slot(s, last, INCONSISTENT, rules.clean(after), uid, "correction")
            return {"event": "correction", "slot": last, "question": question_for(s)}
        # 4) 지금 묻는 슬롯 채우기
        done = False
        if llm_out:
            for u in llm_out.get("updates", []):
                if u["slot"] != asked:
                    continue
                g = _guard_update(s, text, u)
                if g:
                    _set_slot(s, asked, g[0], g[1], uid, "llm")
                    done = True
                    break
        if not done:
            st, val = _rule_status(after if is_corr else text, asked)
            _set_slot(s, asked, st, val, uid, "rule")

    # 5) 다음 질문
    nxt = _next_pending(s)
    s["pending"] = nxt
    if nxt:
        s["asked_order"].append(nxt)
        return {"event": "answered", "question": question_for(s)}
    finish(s)
    return {"event": "done", "question": None}


def _handle_opening(s: dict, text: str, uid: str, llm_out: dict | None) -> None:
    patient = s["patient"]
    st, val = _rule_status(text)
    _set_slot(s, "chief", st, val, uid, "rule" if not llm_out else "llm")

    # 경로 결정
    track = None
    if llm_out and llm_out.get("track") in ("symptom", "routine"):
        track = llm_out["track"]
    if track is None:
        if rules.has_symptom(text) and not rules.is_routine_opening(text):
            track = "symptom"
        elif rules.is_routine_opening(text) and patient.get("visit_type") == "재진":
            track = "routine"
        else:
            track = "symptom" if patient.get("visit_type") == "초진" or st != ANSWERED else (
                "symptom" if rules.has_symptom(text) else "routine")
    s["track"] = track

    if track == "symptom":
        # 지난 진료 기록에 없던 증상이면 '달라진 점'. 초진은 모든 증상이 새 증상이다.
        new = True
        if llm_out is not None:
            new = bool(llm_out.get("new_symptom", True))
        s["flags"]["new_symptom"] = new
        s["flags"]["new_symptom_text"] = val if s["flags"]["new_symptom"] else ""

        # 첫 진술에서 이미 말한 정보는 다시 묻지 않는다
        onset = rules.find_onset(text)
        if onset:
            _set_slot(s, "onset", ANSWERED, onset, uid, "opening")
        site = rules.find_site(text)
        # 좌우까지 말한 경우만 채운다. "허리", "속"처럼 뭉뚱그린 부위는 다시 물어서 정확히 받는다
        if site and re.search(r"(오른|왼|양)", site):
            _set_slot(s, "site", ANSWERED, site, uid, "opening")
        sev = rules.find_severity(text)
        if sev:
            _set_slot(s, "severity", ANSWERED, sev, uid, "opening")


def _trigger_emergency(s: dict, reason: str, uid: str) -> dict:
    s["flags"]["emergency"] = True
    s["flags"]["emergency_reason"] = reason
    if s["pending"] == "chief" or s["slots"]["chief"]["status"] == NOT_ASKED:
        text = s["utterances"][-1]["text"]
        _set_slot(s, "chief", ANSWERED, rules.clean(text), uid, "rule")
    s["track"] = "emergency"
    s["pending"] = None
    s["status"] = "emergency"
    p = s["patient"]
    alert = store.add_alert({"kind": "emergency", "session_id": s["id"],
                             "patient": f"{p['name']} ({p['age']})",
                             "reason": reason, "quote": s["utterances"][-1]["text"]})
    s["alerts"].append(alert["id"])
    finish(s)
    s["status"] = "emergency"
    return {"event": "emergency", "reason": reason, "alert_id": alert["id"], "question": None}


def finish(s: dict) -> None:
    decide_scope_and_hold(s)
    s["draft"] = build_draft(s)
    if s["status"] in ("interviewing",):
        s["status"] = "ready"


def run_scenario(sc: dict, patient: dict, sess: dict | None = None) -> dict:
    """시나리오 발화를 키오스크에 차례로 넣는다(평가·데모 자동 재생용)."""
    s = sess or new_session(patient, sc["id"])
    res = handle_utterance(s, sc["opening"], "scenario")
    corrections = {c["after_slot"]: c["text"] for c in sc.get("corrections", [])}
    guard = 0
    while res.get("question") and guard < 30:
        guard += 1
        slot = res["question"]["slot"]
        ans = sc.get("answers", {}).get(slot) or "글쎄요, 잘 모르겠어요."
        res = handle_utterance(s, ans, "scenario")
        if slot in corrections:
            res = handle_utterance(s, corrections.pop(slot), "scenario")
    if s["status"] == "interviewing":
        finish(s)
    return s
