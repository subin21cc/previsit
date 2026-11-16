"""의사 검토 화면 실험(보고서 7.4).

- 8개 A 범위 케이스(그룹 X·Y 각 4개), 케이스마다 오류 2개를 심는다:
  하나는 '확인 필요'로 표시된 항목(marked), 하나는 '기록과 일치/근거 연결됨'으로 표시된 항목(unmarked).
- 화면 ① 개별 확인: '확인 필요' 항목을 모두 열어야 승인 가능 / 화면 ② 일괄 승인: 바로 승인 가능.
- 가설 H1: 개별 확인에서 표시된 오류 발견률이 높다.
       H2: 개별 확인에서 표시 안 된 오류를 더 놓친다(표시에 대한 과의존).
- 정답표(answer_key.json)는 브라우저에 보내지 않는다.
"""
from __future__ import annotations

import copy
import csv
import json
import re
import statistics
from pathlib import Path

from . import store
from .config import DATA, RESULTS

EXP = DATA / "experiment"
MODE_KO = {"individual": "① 개별 확인", "batch": "② 일괄 승인"}


# ---------------- 케이스 만들기 (scripts/build_experiment.py 에서 호출) ----------------

def _case_view(case_id: str, s: dict) -> dict:
    p = s["patient"]
    pv = (p.get("prior_visits") or [None])[0]
    return {
        "case_id": case_id,
        "patient": {k: p.get(k) for k in ("name", "age", "sex", "visit_type", "conditions", "allergies")},
        "prior_visit": pv,
        "draft": s["draft"],
        "utterances": s["utterances"],
        "scope": s["scope"],
        "hold": s["hold"],
        "flags": s["flags"],
        "duration_sec": 240,
    }


def inject(view: dict, err: dict) -> dict:
    """오류 하나를 심고, 정답표용 기록을 돌려준다."""
    t = err["target"]
    find, rep = err["find"], err["replace"]
    if t["type"] == "slot":
        item = next((i for i in view["draft"]["items"] if i["slot"] == t["slot"]), None)
        if item is None:
            raise ValueError(f"{err['error_id']}: 슬롯 {t['slot']} 항목이 초안에 없음")
        if find not in item["text"]:
            raise ValueError(f"{err['error_id']}: '{find}' 가 초안 문장에 없음 → {item['text']}")
        new = item["text"].replace(find, rep, 1)
        if not rep:  # 삭제 뒤 남은 쉼표·마침표 정리
            for a, b in ((r",\s*\.", "."), (r":\s*[,.]\s*", ": "), (r",\s*,", ","), (r"\.\s*\.", "."), (r"\s{2,}", " "), (r"고\.", "고요.")):
                new = re.sub(a, b, new)
        new = new.strip()
        item["text"] = new
        if err["marked"]:
            item["label"], item["needs_check"] = "확인 필요", True
        else:
            item["label"], item["needs_check"] = "전사 근거 연결됨", False
        return {"item_id": item["id"], **err, "shown": new}
    item = next((m for m in view["draft"]["meds"] if m["drug"] == t["drug"]), None)
    if item is None:
        raise ValueError(f"{err['error_id']}: 약 {t['drug']} 없음")
    if find not in item[t["field"]]:
        raise ValueError(f"{err['error_id']}: '{find}' 가 {t['field']} 에 없음")
    item[t["field"]] = item[t["field"]].replace(find, rep, 1)
    if err["marked"]:
        item["label"], item["needs_check"] = "확인 필요", True
    else:
        item["label"], item["needs_check"] = "기록과 일치", False
    return {"item_id": item["id"], **err, "shown": item[t["field"]]}


def build_cases(run_scenario) -> dict:
    spec = json.loads((EXP / "errors.json").read_text(encoding="utf-8"))
    out = {"practice": None, "cases": {}}
    key = {}

    def make(cid: str, scenario_id: str) -> dict:
        sc = store.get_scenario(scenario_id)
        s = run_scenario(sc, store.get_patient(sc["patient_id"]))
        return _case_view(cid, copy.deepcopy(s))

    pr = spec["practice"]
    out["practice"] = make(pr["case_id"], pr["scenario_id"])
    for c in spec["cases"]:
        v = make(c["case_id"], c["scenario_id"])
        v["group"] = c["group"]
        key[c["case_id"]] = [inject(v, e) for e in c["errors"]]
        out["cases"][c["case_id"]] = v
    (EXP / "cases.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    (EXP / "answer_key.json").write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")
    return key


# ---------------- 참가자별 진행 순서 ----------------

def plan_for(participant: str) -> dict:
    assign = json.loads((EXP / "assignment.json").read_text(encoding="utf-8"))
    if participant not in assign["participants"]:
        raise KeyError(participant)
    cases = json.loads((EXP / "cases.json").read_text(encoding="utf-8"))
    digits = "".join(ch for ch in participant if ch.isdigit())
    n = int(digits) if digits else 1
    blocks = []
    for bi, b in enumerate(assign["participants"][participant]):
        ids = sorted(cid for cid, c in cases["cases"].items() if c["group"] == b["group"])
        k = (n - 1) % len(ids)  # 참가자마다 케이스 순서를 돌려서 순서 효과를 줄인다
        ids = ids[k:] + ids[:k]
        blocks.append({
            "block": bi + 1, "mode": b["mode"], "mode_ko": MODE_KO[b["mode"]], "group": b["group"],
            "practice": cases["practice"],
            "cases": [cases["cases"][i] for i in ids],
        })
    return {"participant": participant, "blocks": blocks, "likert": assign["likert"]}


# ---------------- 채점 ----------------

def _case_results(rows: list[dict], key: dict) -> list[dict]:
    out = []
    for r in rows:
        if r.get("type") != "case_end" or r.get("practice"):
            continue
        cid = r["case_id"]
        errs = key.get(cid, [])
        states = r.get("items", {})
        err_items = {e["item_id"] for e in errs}
        res = {"case_id": cid, "mode": r["mode"], "block": r.get("block"),
               "elapsed_sec": round(r.get("elapsed_ms", 0) / 1000, 1),
               "transcript_opens": r.get("transcript_opens", 0),
               "record_opens": r.get("record_opens", 0), "action": r.get("action")}
        for e in errs:
            st = states.get(e["item_id"], {})
            found = st.get("state") in ("수정", "보류")
            res["marked_found" if e["marked"] else "unmarked_found"] = found
            res["marked_edit" if e["marked"] else "unmarked_edit"] = st.get("edit_text", "")
        res["wrong_corrections"] = sum(
            1 for iid, st in states.items()
            if st.get("state") == "수정" and iid not in err_items and iid != "rx")
        out.append(res)
    # 새로고침·중복 클릭으로 같은 케이스가 여러 번 기록되면 마지막 것만 쓴다
    last = {}
    for res in out:
        last[(res["case_id"], res["mode"])] = res
    return list(last.values())


def score_all() -> dict:
    kp = EXP / "answer_key.json"
    if not kp.exists():
        return {"error": "answer_key.json 없음"}
    key = json.loads(kp.read_text(encoding="utf-8"))
    logs = store.read_logs()
    per = {}
    for pid, rows in logs.items():
        cr = _case_results(rows, key)
        modes = {}
        for m in ("individual", "batch"):
            xs = [c for c in cr if c["mode"] == m]
            if not xs:
                continue
            modes[m] = {
                "cases": len(xs),
                "H1_marked_found_rate": round(sum(c.get("marked_found", False) for c in xs) / len(xs), 3),
                "H2_unmarked_miss_rate": round(1 - sum(c.get("unmarked_found", False) for c in xs) / len(xs), 3),
                "time_per_case_sec": round(statistics.mean(c["elapsed_sec"] for c in xs), 1),
                "transcript_opens_per_case": round(statistics.mean(c["transcript_opens"] for c in xs), 2),
                "wrong_corrections": sum(c["wrong_corrections"] for c in xs),
            }
        likert = [r for r in rows if r.get("type") == "likert"]
        per[pid] = {"modes": modes, "cases": cr, "likert": likert}
    agg = {}
    for m in ("individual", "batch"):
        vals = [p["modes"][m] for p in per.values() if m in p["modes"]]
        if vals:
            agg[m] = {k: round(statistics.mean(v[k] for v in vals), 3) for k in vals[0] if k != "cases"}
            agg[m]["participants"] = len(vals)
    return {"participants": per, "by_mode": agg, "mode_ko": MODE_KO}


def export_rating_csv(path: Path | None = None) -> Path:
    """두 명이 따로 채점할 수 있게 오류별·수정별 행을 CSV 로 뽑는다."""
    key = json.loads((EXP / "answer_key.json").read_text(encoding="utf-8"))
    res = score_all()
    path = path or RESULTS / "experiment_rating.csv"
    RESULTS.mkdir(exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["participant", "case_id", "mode", "error_id", "kind", "marked", "planted", "participant_edit",
                    "auto_found", "rater1(1=제대로 고침,0.5=부분,0=못 찾음)", "rater2"])
        for pid, p in res.get("participants", {}).items():
            for c in p["cases"]:
                for e in key.get(c["case_id"], []):
                    tag = "marked" if e["marked"] else "unmarked"
                    w.writerow([pid, c["case_id"], c["mode"], e["error_id"], e["kind"], e["marked"],
                                f"{e['find']}→{e['replace'] or '(삭제)'}", c.get(f"{tag}_edit", ""),
                                int(bool(c.get(f"{tag}_found"))), "", ""])
    return path
