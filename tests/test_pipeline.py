"""핵심 안전 규칙 테스트: 모름≠없음, 응급 감지, 정정 처리, 안내문 값 복사, 실험 정답표 비공개."""
import os
import tempfile

os.environ["PREVISIT_LLM"] = "off"

import pytest  # noqa: E402

from app import config, store  # noqa: E402
from app.pipeline import rules  # noqa: E402
from app.pipeline.guide import build_guide  # noqa: E402
from app.pipeline.interview import handle_utterance, new_session, run_scenario  # noqa: E402


@pytest.fixture(autouse=True)
def tmp_runtime(monkeypatch):
    d = tempfile.mkdtemp()
    monkeypatch.setattr(store, "RUNTIME", config.Path(d))
    config.settings.llm_mode = "off"


def test_unknown_is_not_none():
    assert rules.classify_answer("글쎄요, 잘 모르겠어요.") == "unknown"
    assert rules.classify_answer("없어요") == "none"
    assert rules.classify_answer("약 이름은 기억이 안 나요, 그냥 혈압약", "medication") == "unknown"


@pytest.mark.parametrize("text,emg", [
    ("가슴이 답답하고 식은땀이 나요", True),
    ("갑자기 머리가 깨질 듯이 아파요", True),
    ("가슴은 안 아파요", False),
    ("무릎이 시큰거려요", False),
])
def test_emergency(text, emg):
    assert rules.detect_emergency(text)[0] is emg


def test_correction_marks_inconsistent():
    p = store.get_patient("P02")
    s = new_session(p)
    handle_utterance(s, "어지러워요")
    first = s["pending"]
    handle_utterance(s, "머리요")
    handle_utterance(s, "아, 아니다. 어지러운 거예요")
    assert s["slots"][first]["status"] == "inconsistent"
    assert s["slots"][first]["history"]


def test_emergency_stops_interview():
    sc = store.get_scenario("C01")
    s = run_scenario(sc, store.get_patient(sc["patient_id"]))
    assert s["status"] == "emergency" and s["pending"] is None and s["scope"]["final"] == "C"


def test_guide_copies_prescription_verbatim():
    rx = [{"drug": "암로디핀", "dose": "2.5mg", "freq": "1일 1회 아침", "days": 28}]
    g = build_guide(store.get_patient("P02"), rx, "용량을 감량했습니다.", "4주 뒤")
    assert g["values_match"] and g["meds"][0]["dose"] == "2.5mg"


def test_api_does_not_leak_answer_key():
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    plan = c.get("/api/experiment/plan/P1").json()
    text = str(plan)
    assert "answer_key" not in text and "marked" not in text
    assert len(plan["blocks"]) == 2 and all(len(b["cases"]) == 4 for b in plan["blocks"])


def test_demo_participant_plan_and_plain_guide():
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    assert c.get("/api/experiment/plan/DEMO").status_code == 200
    rx = [{"drug": "암로디핀", "dose": "2.5mg", "freq": "1일 1회 아침", "days": 28}]
    g = build_guide(store.get_patient("P02"), rx, "용량을 감량했습니다. 4주 뒤 내원하세요.", "4주 뒤")
    assert g["explanation_plain"] == "약의 양을 줄였습니다. 4주 뒤 병원에 오세요."
