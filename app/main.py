"""PreVisit 서버. 실행: .venv/bin/uvicorn app.main:app --port 8000"""
from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import experiment, store
from .config import RESULTS, WEB, settings
from .pipeline import llm, stt
from .pipeline.guide import build_guide, dur_check
from .pipeline.interview import handle_utterance, new_session, question_for, run_scenario

app = FastAPI(title="PreVisit")


def _admin(key: str | None) -> None:
    if settings.admin_key and key != settings.admin_key:
        raise HTTPException(403, "관리자 키가 필요합니다")


# ---------------- 상태 ----------------

@app.get("/api/status")
def status() -> dict:
    return {"llm": llm.status(), "stt": stt.status(), "today": settings.today.isoformat(),
            "staff_ack_timeout": settings.staff_ack_timeout}


class SettingsIn(BaseModel):
    llm_mode: str


@app.post("/api/settings")
def set_settings(body: SettingsIn, key: str | None = None) -> dict:
    _admin(key)
    if body.llm_mode not in ("auto", "off"):
        raise HTTPException(400, "llm_mode 는 auto 또는 off")
    settings.llm_mode = body.llm_mode
    return status()


@app.get("/api/patients")
def patients() -> list[dict]:
    return store.load_patients()


@app.get("/api/scenarios")
def scenarios() -> list[dict]:
    return [{k: s[k] for k in ("id", "patient_id", "range", "title", "tags", "opening")}
            for s in store.load_scenarios()]


@app.get("/api/scenarios/{sid}")
def scenario(sid: str) -> dict:
    s = store.get_scenario(sid)
    if not s:
        raise HTTPException(404)
    return s


# ---------------- 문진 세션 ----------------

class SessionIn(BaseModel):
    patient_id: str
    scenario_id: str | None = None


def _get(sid: str) -> dict:
    s = store.get_session(sid)
    if not s:
        raise HTTPException(404, "세션 없음")
    return s


@app.post("/api/sessions")
def create_session(body: SessionIn) -> dict:
    p = store.get_patient(body.patient_id)
    if not p:
        raise HTTPException(404, "환자 없음")
    s = new_session(p, body.scenario_id)
    store.save_session(s)
    return {"session": _public(s), "question": question_for(s)}


@app.get("/api/sessions")
def sessions() -> list[dict]:
    out = []
    for s in store.list_sessions():
        p = s["patient"]
        out.append({"id": s["id"], "patient": f"{p['name']} ({p['age']})", "patient_id": p["id"],
                    "status": s["status"], "scope": s.get("scope"), "hold": s.get("hold"),
                    "created_at": s["created_at"], "scenario_id": s.get("scenario_id"),
                    "conditions": p.get("conditions", []), "visit_type": p.get("visit_type"),
                    "change": (s.get("draft") or {}).get("change", "")})
    return out


@app.get("/api/sessions/{sid}")
def get_session(sid: str) -> dict:
    s = _get(sid)
    return {"session": _public(s), "question": question_for(s)}


class UtteranceIn(BaseModel):
    text: str
    source: str = "text"  # voice | button | text | scenario


@app.post("/api/sessions/{sid}/utterance")
def utterance(sid: str, body: UtteranceIn) -> dict:
    s = _get(sid)
    if s["status"] in ("approved", "held"):
        raise HTTPException(409, "이미 진료가 끝난 문진")
    res = handle_utterance(s, body.text, body.source)
    store.save_session(s)
    return {**res, "session": _public(s)}


class CallIn(BaseModel):
    reason: str = "환자가 직원 호출 버튼을 누름"


@app.post("/api/sessions/{sid}/call-staff")
def call_staff(sid: str, body: CallIn) -> dict:
    s = _get(sid)
    p = s["patient"]
    a = store.add_alert({"kind": "call", "session_id": sid, "patient": f"{p['name']} ({p['age']})",
                         "reason": body.reason, "quote": ""})
    s["alerts"].append(a["id"])
    store.save_session(s)
    return a


class ReviewIn(BaseModel):
    action: str  # approve | hold
    items: dict[str, dict] = {}  # item_id -> {state: 확인|수정|보류, edit_text, edit_kind, reason}
    prescription: list[dict] = []
    explanation: str = ""
    next_visit: str = ""
    release_hold: bool = False
    release_reason: str = ""
    elapsed_sec: float | None = None


@app.post("/api/sessions/{sid}/review")
def review(sid: str, body: ReviewIn) -> dict:
    s = _get(sid)
    if s["status"] not in ("ready", "held", "emergency"):
        raise HTTPException(409, f"검토할 수 없는 상태: {s['status']}")
    if body.action == "approve" and s["hold"]["on"] and s["scope"]["final"] == "A" and not body.release_hold:
        raise HTTPException(409, "처방 연결 보류 중입니다. 보류를 풀려면 의사가 사유를 남겨야 합니다.")
    if body.action == "approve" and s["scope"]["final"] == "C" and body.prescription and not body.release_hold:
        raise HTTPException(409, "처방 지원 보류(C) 범위입니다. 의사가 직접 범위를 넓혀야 합니다.")
    s["review"] = {"action": body.action, "items": body.items, "prescription": body.prescription,
                   "explanation": body.explanation, "next_visit": body.next_visit,
                   "release_hold": body.release_hold, "release_reason": body.release_reason,
                   "elapsed_sec": body.elapsed_sec, "at": store.now_iso()}
    if body.action == "approve":
        s["status"] = "approved"
        s["dur"] = dur_check(s["patient"], body.prescription)
        s["guide"] = build_guide(s["patient"], body.prescription, body.explanation, body.next_visit)
    else:
        s["status"] = "held"
    store.save_session(s)
    return {"session": _public(s)}


@app.get("/api/sessions/{sid}/guide")
def guide(sid: str) -> dict:
    s = _get(sid)
    if not s.get("guide"):
        raise HTTPException(404, "아직 승인되지 않았습니다")
    return s["guide"]


def _public(s: dict) -> dict:
    return s


# ---------------- 시뮬레이션(데모 대기열 채우기) ----------------

class SimIn(BaseModel):
    scenario_ids: list[str]


@app.post("/api/simulate")
def simulate(body: SimIn) -> list[dict]:
    out = []
    for sid in body.scenario_ids:
        sc = store.get_scenario(sid)
        if not sc:
            raise HTTPException(404, f"시나리오 없음: {sid}")
        s = run_scenario(sc, store.get_patient(sc["patient_id"]))
        store.save_session(s)
        out.append({"scenario": sid, "session_id": s["id"], "status": s["status"]})
    return out


@app.post("/api/reset")
def reset(key: str | None = None) -> dict:
    _admin(key)
    store.reset_runtime(keep_experiment=True)
    return {"ok": True}


# ---------------- 직원 ----------------

@app.get("/api/alerts")
def alerts() -> list[dict]:
    return store.list_alerts()


@app.post("/api/alerts/{aid}/ack")
def ack(aid: str) -> dict:
    a = store.ack_alert(aid)
    if not a:
        raise HTTPException(404)
    return a


# ---------------- 음성 인식(서버 Whisper, 선택) ----------------

@app.post("/api/stt")
async def stt_endpoint(audio: UploadFile = File(...)) -> dict:
    data = await audio.read()
    try:
        return {"text": stt.transcribe(data, audio.filename or "audio.webm")}
    except stt.STTUnavailable as e:
        raise HTTPException(501, str(e))


# ---------------- 실험 ----------------

@app.get("/api/experiment/plan/{participant}")
def exp_plan(participant: str) -> dict:
    try:
        return experiment.plan_for(participant)
    except KeyError:
        raise HTTPException(404, "참가자 번호 없음")
    except FileNotFoundError:
        raise HTTPException(500, "실험 케이스가 없습니다. scripts/build_experiment.py 를 먼저 실행하세요.")


class LogIn(BaseModel):
    participant: str
    event: dict[str, Any]


@app.post("/api/experiment/log")
def exp_log(body: LogIn) -> dict:
    store.append_log(body.participant, body.event)
    return {"ok": True}


@app.get("/api/experiment/results")
def exp_results(key: str | None = None) -> dict:
    _admin(key)
    return experiment.score_all()


@app.get("/api/experiment/logs")
def exp_logs(key: str | None = None) -> dict:
    _admin(key)
    return store.read_logs()


@app.get("/api/eval/scenarios")
def eval_scenarios() -> dict:
    out = {}
    for name in ("scenario_eval", "scenario_eval_llm"):
        p = RESULTS / f"{name}.json"
        if p.exists():
            out[name] = json.loads(p.read_text(encoding="utf-8"))
    return out


@app.get("/")
def root() -> RedirectResponse:
    return RedirectResponse("/index.html")


app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
