import argparse
import json
import pathlib
import sys
from fractions import Fraction

ROOT = pathlib.Path(__file__).resolve().parent

GROUPS = {
    "치수": ["width", "height", "depth_total", "depth_body", "depth_without_door"],
    "문·개폐": [
        "depth_open90",
        "width_open_max",
        "width_open90",
        "open_angle_max",
        "door_thickness",
        "door_side_protrusion_max",
        "side_clearance_open90",
        "depth_open_unspecified",
    ],
    "여유 공간": ["rear_clearance", "top_clearance", "side_clearance", "drawer_pullout"],
}
TOLERANCE_MM = 1.6


def to_mm(x, unit):
    if x is None:
        return None
    if isinstance(x, list):
        return tuple(x)
    if isinstance(x, dict):
        return tuple(x.values())
    if isinstance(x, (int, float)):
        v = float(x)
    else:
        v = float(sum(Fraction(p) for p in str(x).split()))
    return v * 25.4 if unit == "in" else v


def same(a, b):
    if a is None or b is None:
        return a is b
    if isinstance(a, tuple) or isinstance(b, tuple):
        return a == b
    return abs(a - b) <= TOLERANCE_MM


def load_run(run_dir: pathlib.Path) -> dict:
    out = {}
    for p in sorted(run_dir.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out[d["doc"].split("_", 1)[-1]] = d
    return out


def score(run: dict, gold: dict) -> dict:
    result = {}
    for group, fields in GROUPS.items():
        ok = total = misplaced = 0
        errors = []
        for doc, g in gold.items():
            if doc.startswith("_"):
                continue
            r = run.get(doc, {})
            # 사람이 확인을 끝낸(resolved) 칸은 더 이상 불확실하다고 표시하지 않는다
            disputed = {d["field"] if isinstance(d, dict) else d.split(":")[0]
                        for d in g.get("disputed", []) if not (isinstance(d, dict) and d.get("resolved"))}
            unit = g["unit"]
            for f in fields:
                gv, rv = to_mm(g.get(f), unit), to_mm(r.get(f), unit)
                if gv is None and rv is None:
                    continue
                if gv is None:
                    misplaced += 1
                    errors.append(f"{doc}.{f}: 정답에 없는 칸에 값을 넣음")
                    continue
                total += 1
                if same(gv, rv):
                    ok += 1
                else:
                    mark = " (정답 불확실)" if f in disputed else ""
                    errors.append(f"{doc}.{f}: 정답 {gv} / 추출 {rv}{mark}")
        result[group] = {
            "맞음": ok,
            "정답칸": total,
            "엉뚱한칸": misplaced,
            "정확도(%)": round(ok / total * 100, 1) if total else None,
            "오류": errors,
        }
    return result


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="추출 결과를 정답표와 비교해 칸 단위로 채점한다")
    ap.add_argument("run", help="추출 결과 JSON이 들어 있는 폴더 (예: runs/2026-09-28_claude_blind)")
    ap.add_argument("--gold", default=str(ROOT / "fixtures" / "gold.json"))
    a = ap.parse_args()
    gold = json.loads(pathlib.Path(a.gold).read_text(encoding="utf-8"))
    run = load_run(pathlib.Path(a.run))
    print(json.dumps(score(run, gold), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
