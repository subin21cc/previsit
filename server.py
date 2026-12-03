"""PreVisit 음성 문진 실험 서버.  실행: uvicorn server:app --port 8000"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from pipeline import SLOTS, Session

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "voice"

# .env 읽기 (이미 있는 환경 변수는 그대로 둔다)
env = ROOT / ".env"
if env.exists():
    for line in env.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))

SCENARIOS = {s["id"]: s for s in json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))}
sessions: dict[str, tuple[Session, Path]] = {}
app = FastAPI()


class Start(BaseModel):
    scenario: str


class Turn(BaseModel):
    sid: str
    text: str = ""
    skipped: bool = False


class Finish(BaseModel):
    sid: str
    client_ms: list = []
    called_staff: bool = False


def save(s: Session, path: Path) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(s.record(), ensure_ascii=False, indent=1), encoding="utf-8")


def reply(s: Session) -> dict:
    last = s.turns[-1] if s.turns else {}
    r = {"done": s.done, "emergency": s.emergency, "heard": last.get("stt", ""),
         "summary": [{"slot": k, "label": SLOTS[k], "status": st, "value": v}
                     for k, (st, v) in s.answers.items()]}
    if not s.done:
        r["question"] = s.question()
    return r


@app.get("/")
@app.get("/kiosk.html")
def kiosk():
    return FileResponse(ROOT / "kiosk.html")


@app.get("/api/scenarios")
def scenarios():
    return list(SCENARIOS.values())


@app.get("/api/status")
def status():
    key = os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    return {"llm_ready": bool(key and os.getenv("PREVISIT_LLM_MODEL"))}


@app.post("/api/start")
def start(body: Start):
    if body.scenario not in SCENARIOS:
        raise HTTPException(404, "없는 시나리오")
    s = Session(SCENARIOS[body.scenario])
    sid = uuid.uuid4().hex[:8]
    path = OUT / f"{body.scenario}_{time.strftime('%m%d-%H%M%S')}.json"
    sessions[sid] = (s, path)
    return {"sid": sid, **reply(s)}


@app.post("/api/turn")
def turn(body: Turn):
    s, path = sessions[body.sid]
    if s.done:
        raise HTTPException(400, "이미 끝난 문진")
    s.handle(body.text.strip(), body.skipped)
    save(s, path)
    return reply(s)


@app.post("/api/finish")
def finish(body: Finish):
    s, path = sessions[body.sid]
    s.client_ms = body.client_ms
    if body.called_staff:
        s.called_staff = True
        s.done = True
        s.ended = s.ended or time.time()
    save(s, path)
    return {"saved": path.name}
