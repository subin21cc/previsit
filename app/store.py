"""JSON 파일 저장소. 데모·실험용이라 DB 없이 data/runtime/ 아래 파일로 저장한다."""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import DATA, RUNTIME

_lock = threading.RLock()


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}{datetime.now().strftime('%H%M%S')}{uuid.uuid4().hex[:4]}"


def _read(p: Path, default: Any) -> Any:
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def _write(p: Path, obj: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


# ---------- 고정 데이터 ----------

def load_patients() -> list[dict]:
    return _read(DATA / "patients.json", [])


def get_patient(pid: str) -> dict | None:
    return next((p for p in load_patients() if p["id"] == pid), None)


def load_scenarios() -> list[dict]:
    return _read(DATA / "scenarios.json", [])


def get_scenario(sid: str) -> dict | None:
    return next((s for s in load_scenarios() if s["id"] == sid), None)


# ---------- 세션 ----------

def save_session(s: dict) -> None:
    with _lock:
        s["updated_at"] = now_iso()
        _write(RUNTIME / "sessions" / f"{s['id']}.json", s)


def get_session(sid: str) -> dict | None:
    with _lock:
        return _read(RUNTIME / "sessions" / f"{sid}.json", None)


def list_sessions() -> list[dict]:
    d = RUNTIME / "sessions"
    if not d.exists():
        return []
    with _lock:
        out = [_read(p, None) for p in d.glob("*.json")]
    out = [s for s in out if s]
    out.sort(key=lambda s: s.get("created_at", ""), reverse=True)
    return out


# ---------- 직원 호출 ----------

def list_alerts() -> list[dict]:
    with _lock:
        return _read(RUNTIME / "alerts.json", [])


def add_alert(alert: dict) -> dict:
    with _lock:
        alerts = list_alerts()
        alert.setdefault("id", new_id("AL"))
        alert.setdefault("created_at", now_iso())
        alert.setdefault("acked_at", None)
        alerts.insert(0, alert)
        _write(RUNTIME / "alerts.json", alerts)
        return alert


def ack_alert(aid: str, by: str = "직원") -> dict | None:
    with _lock:
        alerts = list_alerts()
        for a in alerts:
            if a["id"] == aid:
                a["acked_at"] = a["acked_at"] or now_iso()
                a["acked_by"] = by
                _write(RUNTIME / "alerts.json", alerts)
                return a
    return None


# ---------- 실험 로그 ----------

def append_log(participant: str, event: dict) -> None:
    with _lock:
        p = RUNTIME / "experiment" / f"{participant}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        event = {"t": now_iso(), **event}
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    _sheets_backup(participant, event)


def _sheets_backup(participant: str, event: dict) -> None:
    """무료 서버는 재시작하면 파일이 지워지므로, 설정돼 있으면 구글 시트에도 한 줄씩 남긴다."""
    from .config import settings
    if not settings.sheets_webhook:
        return

    def post() -> None:
        import httpx
        try:
            httpx.post(settings.sheets_webhook, json={"participant": participant, "event": event},
                       timeout=10, follow_redirects=True)
        except httpx.HTTPError as e:
            print("시트 백업 실패:", e)

    threading.Thread(target=post, daemon=True).start()


def import_events(participant: str, events: list[dict]) -> int:
    """참가자가 받은 기록 파일이나 시트 내보내기를 다시 넣는다(중복 이벤트는 건너뜀)."""
    with _lock:
        p = RUNTIME / "experiment" / f"{participant}.jsonl"
        have = set()
        if p.exists():
            have = {l.strip() for l in p.read_text(encoding="utf-8").splitlines() if l.strip()}
        p.parent.mkdir(parents=True, exist_ok=True)
        n = 0
        with p.open("a", encoding="utf-8") as f:
            for ev in events:
                line = json.dumps(ev, ensure_ascii=False)
                if line in have:
                    continue
                f.write(line + "\n")
                have.add(line)
                n += 1
        return n


def read_logs(participant: str | None = None) -> dict[str, list[dict]]:
    d = RUNTIME / "experiment"
    out: dict[str, list[dict]] = {}
    if not d.exists():
        return out
    for p in sorted(d.glob("*.jsonl")):
        if participant and p.stem != participant:
            continue
        rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
        out[p.stem] = rows
    return out


def reset_runtime(keep_experiment: bool = True) -> None:
    import shutil
    with _lock:
        for name in ("sessions", "alerts.json"):
            p = RUNTIME / name
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()
        if not keep_experiment and (RUNTIME / "experiment").exists():
            shutil.rmtree(RUNTIME / "experiment")
