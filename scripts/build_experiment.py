"""실험 케이스 생성: 시나리오를 규칙 모드로 돌려 초안을 고정하고, errors.json 대로 오류를 심는다.
결과: data/experiment/cases.json(화면용), data/experiment/answer_key.json(채점용, 브라우저에 안 보냄)
실행: .venv/bin/python scripts/build_experiment.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import experiment, store  # noqa: E402
from app.config import settings  # noqa: E402
from app.pipeline.interview import run_scenario  # noqa: E402

settings.llm_mode = "off"  # 실험 자극은 고정이어야 하므로 항상 규칙 모드로 만든다
store.add_alert = lambda a: {**a, "id": "EXP"}
key = experiment.build_cases(run_scenario)
for cid, errs in key.items():
    for e in errs:
        print(cid, e["error_id"], "표시됨" if e["marked"] else "표시 안 됨", e["kind"], e["item_id"], "→", e["shown"][:50])
