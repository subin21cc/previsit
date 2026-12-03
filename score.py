"""음성 실험 기록(results/voice/*.json)을 채점해 표로 만든다.  실행: python score.py

시나리오마다 가장 최근 기록 하나를 쓴다. 결과는 화면과 results/voice/score.md 에 같이 남는다.
"""
from __future__ import annotations

import json
import re
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "voice"
SCENARIOS = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))
OK = "정확"
LABEL = {"chief": "불편한 점", "onset": "시작", "character": "양상", "severity": "정도", "associated": "함께 있는 증상",
         "medication": "복용 약", "med_change": "약 변경", "allergy": "알레르기", "questions": "물어볼 것"}


def squash(s: str) -> str:
    return re.sub(r"[\s.,!?~…]", "", s or "")


def latest(sid: str) -> dict | None:
    files = sorted(OUT.glob(f"{sid}_*.json"))
    recs = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    done = [r for r in recs if r["done"]]
    return (done or recs or [None])[-1]


def judge(card: dict, ans: dict | None, all_stt: str) -> str:
    exp = card["expect"]
    if ans is None or ans["status"] in ("묻지 못함", "알아듣지 못함"):
        return "누락"
    if ans["status"] == "없음" and "모름" in exp["status"]:
        return "모름→없음"
    if ans["status"] not in exp["status"]:
        return "상태 틀림"
    kws = exp["keywords"]
    if kws and ans["status"] in ("답함", "말 바꿈") and not any(squash(k) in squash(ans["value"]) for k in kws):
        heard = any(squash(k) in squash(all_stt) for k in kws)
        return "내용 왜곡" if heard else "인식 오류"
    return OK


def score(sc: dict, rec: dict) -> dict:
    exp = sc["expected"]
    turns = rec["turns"]
    all_stt = " ".join(t["stt"] for t in turns)
    asked = {t["slot"] for t in turns}

    slots = {}
    if not exp["emergency"]:
        for slot, card in sc["script"].items():
            slots[slot] = judge(card, rec["answers"].get(slot), all_stt)
    extra = [k for k, a in rec["answers"].items() if k not in sc["script"] and a["status"] == "답함"]

    terms = [t for slot, c in sc["script"].items() if slot in asked or slot == "chief" for t in c["key_terms"]]
    found = [t for t in terms if squash(t) in squash(all_stt)]

    fixes = Counter(f for t in turns for x in t.get("fixes", []) for f in x["fixes"])
    return {
        "id": sc["id"],
        "emergency": (exp["emergency"], bool(rec["emergency"])),
        "emergency_by": rec["emergency"],
        "scope": ((exp["scope_first"], exp["scope_final"]), (rec["scope_first"], rec["scope_final"])),
        "hold": (exp["hold"], rec["hold"], rec["hold_reasons"]),
        "slots": slots,
        "extra": extra,
        "terms": (len(found), len(terms), [t for t in terms if t not in found]),
        "fixes": fixes,
        "llm_errors": sum(1 for t in turns if t.get("llm_error")),
        "ask_again": sum(1 for t in turns if t.get("ask_again")),
        "llm_ms": [t["llm_ms"] for t in turns if "llm_ms" in t],
        "client_ms": [c["ms"] for c in rec.get("client_ms", [])],
        "total_s": rec["total_s"],
        "turns": len(turns),
        "staff": rec["called_staff"],
        "rec": rec,
    }


def mark(a, b) -> str:
    return "O" if a == b else "X"


def ms(xs: list[int]) -> str:
    if not xs:
        return "-"
    return f"{statistics.median(xs) / 1000:.1f}초 (최대 {max(xs) / 1000:.1f})"


def main() -> None:
    results, missing = [], []
    for sc in SCENARIOS:
        rec = latest(sc["id"])
        if rec is None:
            missing.append(sc["id"])
        else:
            results.append((sc, score(sc, rec)))

    L = ["# 음성 문진 실험 결과", ""]
    if missing:
        L += [f"기록 없음: {', '.join(missing)}", ""]

    L += ["## 시나리오별", "",
          "| 시나리오 | 응급 (기대→결과) | 진료 범위 | 처방안 보류 | 항목 정확 | 핵심 단어 인식 | 말한 횟수 | 총 시간 |",
          "|---|---|---|---|---|---|---|---|"]
    for sc, r in results:
        e_exp, e_got = r["emergency"]
        (s1, s2), (g1, g2) = r["scope"]
        h_exp, h_got, why = r["hold"]
        ok = sum(v == OK for v in r["slots"].values())
        n = len(r["slots"])
        tf, tn, _ = r["terms"]
        L.append(f"| {sc['id']} | {'응급' if e_exp else '-'} → {r['emergency_by'] or '-'} {mark(e_exp, e_got)} "
                 f"| {g2} {mark((s1, s2), (g1, g2))} | {'보류' if h_got else '-'} {mark(h_exp, h_got)} "
                 f"| {f'{ok}/{n}' if n else '-'} | {tf}/{tn} | {r['turns']} | {r['total_s']:.0f}초 |")

    verdicts = Counter(v for _, r in results for v in r["slots"].values())
    total = sum(verdicts.values())
    L += ["", "## 항목 정리 결과 (응급으로 멈춘 시나리오 제외)", "", "| 판정 | 개수 |", "|---|---|"]
    for k in [OK, "누락", "상태 틀림", "모름→없음", "내용 왜곡", "인식 오류"]:
        L.append(f"| {k} | {verdicts.get(k, 0)} / {total} |")
    extra = sum(len(r["extra"]) for _, r in results)
    L.append(f"| 질문하지 않은 항목을 채움 | {extra} |")

    fixes = sum((r["fixes"] for _, r in results), Counter())
    L += ["", "## 안전 검사가 고친 횟수", "", "| 이유 | 횟수 |", "|---|---|"]
    for k in ["모름→없음 막음", "인용이 말에 없음", "말에 없는 숫자", "앞선 답 없음"]:
        L.append(f"| {k} | {fixes.get(k, 0)} |")
    L.append(f"| LLM 호출 실패(재시도 후) | {sum(r['llm_errors'] for _, r in results)} |")
    L.append(f"| 다시 물어봄 | {sum(r['ask_again'] for _, r in results)} |")

    terms_f = sum(r["terms"][0] for _, r in results)
    terms_n = sum(r["terms"][1] for _, r in results)
    llm = [x for _, r in results for x in r["llm_ms"]]
    cli = [x for _, r in results for x in r["client_ms"]]
    full = [r["total_s"] for sc, r in results if not sc["expected"]["emergency"] and r["rec"]["done"]]
    L += ["", "## 음성 인식과 시간", "", "| 지표 | 값 |", "|---|---|",
          f"| 핵심 단어 인식률 | {terms_f}/{terms_n} ({terms_f / terms_n * 100 if terms_n else 0:.0f}%) |",
          f"| LLM 정리 시간 (중앙값) | {ms(llm)} |",
          f"| 말 끝난 뒤 다음 질문까지 (중앙값) | {ms(cli)} |",
          f"| 문진 전체 시간 (응급 제외, 중앙값) | {statistics.median(full) / 60:.1f}분 (최대 {max(full) / 60:.1f}분) |" if full else "| 문진 전체 시간 | - |"]

    L += ["", "## 틀린 항목 자세히", "", "| 시나리오 | 항목 | 판정 | 기대 | 기록된 값 |", "|---|---|---|---|---|"]
    for sc, r in results:
        for slot, v in r["slots"].items():
            if v == OK:
                continue
            exp = sc["script"][slot]["expect"]
            a = r["rec"]["answers"].get(slot)
            got = f"{a['status']}: {a['value']}" if a else "(없음)"
            L.append(f"| {sc['id']} | {LABEL[slot]} | {v} | {'/'.join(exp['status'])} {', '.join(exp['keywords'])} | {got} |")
        missed = r["terms"][2]
        if missed:
            L.append(f"| {sc['id']} | (음성 인식) | 핵심 단어 못 알아들음 | {', '.join(missed)} | |")

    text = "\n".join(L) + "\n"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "score.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
