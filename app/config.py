"""환경 설정. .env 파일이 있으면 읽어서 환경 변수로 넣는다(이미 있는 값은 덮어쓰지 않음)."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RUNTIME = DATA / "runtime"
WEB = ROOT / "web"
PROMPTS = Path(__file__).resolve().parent / "prompts"
RESULTS = ROOT / "results"


def _load_env() -> None:
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()


class Settings:
    api_key: str = os.getenv("ANTHROPIC_API_KEY", "").strip()
    llm_model: str = os.getenv("PREVISIT_LLM_MODEL", "").strip()
    llm_fallbacks: bool = os.getenv("PREVISIT_LLM_FALLBACKS", "1").strip() == "1"
    llm_mode: str = os.getenv("PREVISIT_LLM", "auto").strip() or "auto"  # auto | off
    stt_engine: str = os.getenv("STT_ENGINE", "browser").strip() or "browser"
    whisper_model: str = os.getenv("WHISPER_MODEL", "small").strip() or "small"
    staff_ack_timeout: int = int(os.getenv("STAFF_ACK_TIMEOUT", "30") or 30)
    today_str: str = os.getenv("PREVISIT_TODAY", "").strip()
    # 공개 링크로 배포할 때: 결과 보기·로그 받기·초기화에 필요한 키 (비우면 키 없이 허용)
    admin_key: str = os.getenv("PREVISIT_ADMIN_KEY", "").strip()
    # 실험 로그를 구글 시트에도 남길 Apps Script 웹 앱 주소 (비우면 끔)
    sheets_webhook: str = os.getenv("SHEETS_WEBHOOK_URL", "").strip()

    @property
    def today(self) -> date:
        if self.today_str:
            return date.fromisoformat(self.today_str)
        return date.today()

    @property
    def llm_ready(self) -> bool:
        return bool(self.api_key and self.llm_model)

    @property
    def llm_on(self) -> bool:
        return self.llm_mode != "off" and self.llm_ready


settings = Settings()
