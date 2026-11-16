"""서버 음성 인식(선택). STT_ENGINE=whisper 이고 faster-whisper 가 설치돼 있을 때만 동작.
기본은 브라우저 음성 인식(Web Speech API)이며, 어느 경우든 버튼·글자 입력이 항상 남아 있다."""
from __future__ import annotations

import tempfile

from ..config import settings

_model = None


class STTUnavailable(RuntimeError):
    pass


def status() -> dict:
    ok = False
    if settings.stt_engine == "whisper":
        try:
            import faster_whisper  # noqa: F401
            ok = True
        except ImportError:
            ok = False
    return {"engine": settings.stt_engine, "server_ready": ok}


def transcribe(data: bytes, filename: str) -> str:
    global _model
    if settings.stt_engine != "whisper":
        raise STTUnavailable("서버 음성 인식이 꺼져 있습니다(STT_ENGINE=whisper 로 켜기)")
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise STTUnavailable("faster-whisper 가 설치되지 않았습니다")
    if _model is None:
        _model = WhisperModel(settings.whisper_model, device="cpu", compute_type="int8")
    suffix = "." + filename.rsplit(".", 1)[-1] if "." in filename else ".webm"
    with tempfile.NamedTemporaryFile(suffix=suffix) as f:
        f.write(data)
        f.flush()
        segs, _ = _model.transcribe(f.name, language="ko", beam_size=1, vad_filter=True)
        return " ".join(s.text.strip() for s in segs).strip()
