"""실험 로그 채점. 실행: .venv/bin/python scripts/score_experiment.py [--kappa 채점완료.csv]
- results/experiment_scores.json : 참가자·화면별 H1/H2·시간·전사문 열람·잘못된 수정
- results/experiment_rating.csv  : 두 명이 따로 채점할 표(rater1, rater2 칸을 채운다)
- --import : 참가자가 받은 기록 파일이나 구글 시트 CSV 를 합친 뒤 채점
- --kappa : 채운 CSV 로 두 채점자 일치도(Cohen's kappa) 계산
"""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import experiment  # noqa: E402
from app.config import RESULTS  # noqa: E402


def kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(a) | set(b)) / (n * n)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


ap = argparse.ArgumentParser()
ap.add_argument("--kappa", default="")
ap.add_argument("--import", dest="imports", nargs="*", default=[],
                help="참가자 기록 파일(previsit-P1.json) 또는 시트 CSV 를 로컬 로그로 합친다")
a = ap.parse_args()
from app import store  # noqa: E402

for path in a.imports:
    if path.endswith(".csv"):
        with open(path, encoding="utf-8-sig") as f:
            by: dict[str, list] = {}
            for r in csv.DictReader(f):
                by.setdefault(r["participant"], []).append(json.loads(r["event_json"]))
        for pid, evs in by.items():
            print(path, pid, "추가", store.import_events(pid, evs))
    else:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        print(path, d["participant"], "추가", store.import_events(d["participant"], d["events"]))
res = experiment.score_all()
RESULTS.mkdir(exist_ok=True)
(RESULTS / "experiment_scores.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(res.get("by_mode", {}), ensure_ascii=False, indent=1))
for pid, p in res.get("participants", {}).items():
    print(pid, json.dumps(p["modes"], ensure_ascii=False))
print("채점표:", experiment.export_rating_csv())
if a.kappa:
    with open(a.kappa, encoding="utf-8-sig") as f:
        rows = [r for r in csv.reader(f)][1:]
    pairs = [(r[9].strip(), r[10].strip()) for r in rows if r[9].strip() and r[10].strip()]
    if pairs:
        print(f"Cohen's kappa ({len(pairs)}건):", round(kappa([x for x, _ in pairs], [y for _, y in pairs]), 3))
