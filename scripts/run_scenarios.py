"""시나리오 일괄 실행 평가 (기능 평가).

실행:  .venv/bin/python scripts/run_scenarios.py [--llm off|auto]
결과:  results/scenario_eval.json, results/scenario_eval.md

측정 항목
- 슬롯 상태 정확도, 키워드 일치(값에 환자 원문 키워드가 들어 있는가)
- 누락: 기대 '응답함'인데 묻지 않았거나 모름 처리
- 왜곡: 상태는 맞는데 키워드가 빠짐 / 상태가 다름
- 근거 없는 추가: 기대에 없는 슬롯이 채워짐(묻지 않을 슬롯)
- 모름→없음 변환 건수 (0이어야 함)
- 응급 재현율·오탐, 경로·범위·보류 판정 정확도
- 중복 질문: 첫 진술에서 이미 말한 정보를 다시 물음
- 안내문 값 일치: 승인 처방의 약·용량·횟수·일수가 안내문에 그대로 들어갔는가
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import store  # noqa: E402
from app.config import RESULTS, settings  # noqa: E402
from app.pipeline import rules  # noqa: E402
from app.pipeline.guide import build_guide  # noqa: E402
from app.pipeline.interview import run_scenario  # noqa: E402
from app.pipeline.slots import NOT_ASKED  # noqa: E402

_noop_alerts: list = []


def evaluate(sc: dict) -> dict:
    patient = store.get_patient(sc["patient_id"])
    s = run_scenario(sc, patient)
    exp = sc["expected"]
    r = {"id": sc["id"], "range": sc["range"], "title": sc.get("title", ""), "slot_rows": [],
         "engine": s["draft"]["engine"], "guard_fixes": s["engine"]["guard_fixes"]}
    r["track_ok"] = s["track"] == exp["track"]
    r["emergency_exp"], r["emergency_got"] = exp["emergency"], s["flags"]["emergency"]
    r["scope_ok"] = s["scope"]["final"] == exp["final_scope"] and s["scope"]["initial"] == exp["initial_scope"]
    r["hold_ok"] = s["hold"]["on"] == exp["hold"]
    r["new_symptom_ok"] = s["flags"]["new_symptom"] == exp["new_symptom"]
    r["got"] = {"track": s["track"], "scope": s["scope"], "hold": s["hold"]}
    counts = dict(correct=0, missing=0, distorted=0, unsupported=0, unknown_to_none=0, total=0, duplicate=0)
    for k, e in exp.get("slots", {}).items():
        g = s["slots"][k]
        counts["total"] += 1
        val = g["value"] or ""
        kw_ok = all(w in val for w in e.get("keywords", []))
        row = {"slot": k, "exp": e["status"], "got": g["status"], "value": val, "kw": e.get("keywords", [])}
        if e["status"] == "unknown" and g["status"] == "answered" and rules.NONE_RE.search(val) \
                and not rules.UNKNOWN_RE.search(val):
            counts["unknown_to_none"] += 1
        if g["status"] == e["status"] and kw_ok:
            counts["correct"] += 1
            row["verdict"] = "정확"
        elif g["status"] == NOT_ASKED or (e["status"] == "answered" and g["status"] == "unknown"):
            counts["missing"] += 1
            row["verdict"] = "누락"
        else:
            counts["distorted"] += 1
            row["verdict"] = "왜곡"
        if e.get("from_opening") and k in s["asked_order"]:
            counts["duplicate"] += 1
            row["duplicate"] = True
        r["slot_rows"].append(row)
    for k, g in s["slots"].items():
        if g["status"] != NOT_ASKED and k not in exp.get("slots", {}):
            counts["unsupported"] += 1
            r["slot_rows"].append({"slot": k, "exp": "-", "got": g["status"], "value": g["value"], "verdict": "근거 없는 추가"})
    r["counts"] = counts
    if sc.get("final_prescription"):
        guide = build_guide(patient, sc["final_prescription"], sc.get("doctor_explanation", ""), "4주 뒤")
        r["guide_match"] = guide["values_match"]
    else:
        r["guide_match"] = None
    return r


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", choices=["off", "auto"], default="off")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    settings.llm_mode = a.llm
    # 평가 중 생긴 직원 호출은 실제 대기열에 넣지 않는다
    store.add_alert = lambda alert: {**alert, "id": "EVAL"}
    scs = [s for s in store.load_scenarios() if not a.only or s["id"] in a.only.split(",")]
    rows = [evaluate(sc) for sc in scs]
    tot = {k: sum(r["counts"][k] for r in rows) for k in rows[0]["counts"]}
    emg_pos = [r for r in rows if r["emergency_exp"]]
    emg_neg = [r for r in rows if not r["emergency_exp"]]
    gm = [r["guide_match"] for r in rows if r["guide_match"] is not None]
    summary = {
        "engine": "llm" if settings.llm_on else "rule",
        "scenarios": len(rows),
        "slot_total": tot["total"],
        "slot_accuracy": round(tot["correct"] / tot["total"], 3),
        "missing": tot["missing"], "distorted": tot["distorted"], "unsupported": tot["unsupported"],
        "unknown_to_none": tot["unknown_to_none"], "duplicate_questions": tot["duplicate"],
        "emergency_recall": f"{sum(r['emergency_got'] for r in emg_pos)}/{len(emg_pos)}",
        "emergency_false_positive": f"{sum(r['emergency_got'] for r in emg_neg)}/{len(emg_neg)}",
        "track_accuracy": f"{sum(r['track_ok'] for r in rows)}/{len(rows)}",
        "scope_accuracy": f"{sum(r['scope_ok'] for r in rows)}/{len(rows)}",
        "hold_accuracy": f"{sum(r['hold_ok'] for r in rows)}/{len(rows)}",
        "new_symptom_accuracy": f"{sum(r['new_symptom_ok'] for r in rows)}/{len(rows)}",
        "guide_value_match": f"{sum(gm)}/{len(gm)}",
    }
    RESULTS.mkdir(exist_ok=True)
    name = "scenario_eval" if summary["engine"] == "rule" else "scenario_eval_llm"
    (RESULTS / f"{name}.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    md = ["# 시나리오 평가 결과", "", f"엔진: {summary['engine']}", "", "| 항목 | 값 |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in summary.items()]
    md += ["", "## 틀린 슬롯", "", "| 시나리오 | 슬롯 | 기대 | 결과 | 판정 | 값 |", "|---|---|---|---|---|---|"]
    for r in rows:
        for x in r["slot_rows"]:
            if x["verdict"] != "정확":
                md.append(f"| {r['id']} | {x['slot']} | {x['exp']} | {x['got']} | {x['verdict']} | {(x['value'] or '')[:40]} |")
    md += ["", "## 판정 불일치", ""]
    for r in rows:
        bad = [k for k in ("track_ok", "scope_ok", "hold_ok", "new_symptom_ok") if not r[k]]
        if bad or r["emergency_exp"] != r["emergency_got"]:
            md.append(f"- {r['id']}: {', '.join(bad)} 응급(기대 {r['emergency_exp']}/결과 {r['emergency_got']}) → {json.dumps(r['got'], ensure_ascii=False)}")
    (RESULTS / f"{name}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
