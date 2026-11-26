"""냉장고장 시뮬레이션 — 실측이 아니라 계산이다. 발표·보고서에는 반드시 "시뮬레이션"이라고 적는다.

가로 3,000 × 세로 3,000 주방의 한 벽(y=0)에 폭 W × 깊이 D 냉장고장을 파고, 제품 DB 의 모든 냉장고를
fit_all(자리부터 찾기와 같은 판정기·같은 놓는 규칙)로 그 장 안에 놓아 본다. 칸마다 센다:

- 판정 등급(통과 / 확인 / 실패)과 실패 이유
- 앞면이 벽선보다 얼마나 튀어나오는지(mm, + 면 튀어나옴) — "줄 맞춤"
- 문이 끝까지 열리는지 — 장 옆벽에 문이 닿는지

한계: 제품 값은 도면 자동 추출이고 사람 확인 전(human_checked=false)이다. 방은 사각형 하나, 장 위(top)는 기본으로 없음.
실제 집의 W·D 분포는 이 스크립트가 모른다 — 평면도·실측으로 채울 몫이다.

    uv run python evaluation/alcove_sim.py                          # 기본 격자
    uv run python evaluation/alcove_sim.py --widths 900 950 --depths 650 700 --top 1850
    uv run python evaluation/alcove_sim.py --out evaluation/results/냉장고장시뮬_20261116.json
"""
import argparse
import collections
import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from arfit.fit import fit_all  # noqa: E402

ROOM_W, ROOM_D, ALCOVE_X = 3000, 3000, 1000
MEASURE_ERROR = 10  # 줄자로 쟀다고 본다 (docs/02_설계.md: 직접 줄자 10)


def room_with_alcove(W: float, D: float, top: float | None) -> dict:
    alcove = {"name": "냉장고장", "rect": [ALCOVE_X, -D, W, D]}
    if top is not None:
        alcove["top"] = top
    return {"walls": [[0, 0], [ROOM_W, 0], [ROOM_W, ROOM_D], [0, ROOM_D]], "obstacles": [],
            "alcoves": [alcove], "measure_error": MEASURE_ERROR, "source": "시뮬레이션 — evaluation/alcove_sim.py"}


def door_blocked(r: dict) -> bool:
    return any(c["rule"].startswith("문 열림") and c["outcome"] != "통과" for c in r["checks"])


def cell(products: list[tuple[str, dict]], W: float, D: float, top: float | None) -> dict:
    out = fit_all(products, room_with_alcove(W, D, top), {"x": ALCOVE_X + W / 2, "y": -D, "rotation": 0})
    rows, reasons = [], collections.Counter()
    for r in out["products"]:
        protrude = r["placement"]["y"] + r["size"]["depth"]  # 벽선 y=0 기준, 앞면 위치
        # fit_all 은 장보다 넓은 제품을 장 밖(방 안)에 놓고 판정한다 — 여기서 묻는 건 "이 장 안에 넣을 수 있나"라 실패로 센다
        if r["placement"]["y"] >= 0:
            rows.append({"id": r["id"], "model": r["model"], "level": "fail", "overall": "장에 안 들어감",
                         "protrude_mm": None, "door_blocked": False})
            reasons["장 폭보다 넓음"] += 1
            continue
        rows.append({"id": r["id"], "model": r["model"], "level": r["level"], "overall": r["overall"],
                     "protrude_mm": round(protrude), "door_blocked": door_blocked(r)})
        for c in r["checks"]:
            if c["outcome"] != "통과":
                reasons[c["rule"].split(" — ")[0]] += 1
    prot = sorted(x["protrude_mm"] for x in rows if x["protrude_mm"] is not None)
    counts = {k: sum(x["level"] == k for x in rows) for k in ("pass", "warn", "fail")}
    return {"W": W, "D": D, "top": top, "counts": counts, "skipped": out["skipped"],
            "door_blocked": sum(x["door_blocked"] for x in rows), "reasons": dict(reasons),
            "protrude_min": prot[0] if prot else None, "protrude_max": prot[-1] if prot else None,
            "flush_10mm": sum(abs(p) <= 10 for p in prot), "products": rows}


def load_products(d: pathlib.Path) -> list[tuple[str, dict]]:
    return [(f.stem, json.loads(f.read_text(encoding="utf-8"))) for f in sorted(d.glob("*.json"))]


def markdown(cells: list[dict], n: int) -> str:
    lines = ["| 장 폭 W | 장 깊이 D | 통과 | 확인 | 실패 | 문이 장에 닿음 | 튀어나옴 최소~최대(mm) | 벽선과 ±10mm |",
             "|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for c in cells:
        k = c["counts"]
        lines.append(f"| {c['W']:g} | {c['D']:g} | {k['pass']} | {k['warn']} | {k['fail']} | {c['door_blocked']} "
                     f"| {c['protrude_min']}~{c['protrude_max']} | {c['flush_10mm']} |")
    return f"제품 {n}개, 시뮬레이션(실측 아님), 제품 값은 사람 확인 전.\n\n" + "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--widths", type=float, nargs="+", default=[850, 900, 920, 950, 1000])
    ap.add_argument("--depths", type=float, nargs="+", default=[600, 650, 700, 750, 800])
    ap.add_argument("--top", type=float, default=None, help="장 위 막힌 높이(mm). 없으면 안 봄")
    ap.add_argument("--products", type=pathlib.Path, default=REPO / "extraction" / "products")
    ap.add_argument("--out", type=pathlib.Path, default=None)
    a = ap.parse_args()
    products = load_products(a.products)
    cells = []
    for W in a.widths:
        for D in a.depths:
            cells.append(cell(products, W, D, a.top))
            print(f"W={W:g} D={D:g} {cells[-1]['counts']}", file=sys.stderr, flush=True)
    md = markdown(cells, len(products))
    print(md)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({"note": "시뮬레이션 — 실측 아님. 제품 값은 사람 확인 전",
                                     "measure_error": MEASURE_ERROR, "cells": cells}, ensure_ascii=False, indent=1),
                         encoding="utf-8")
        a.out.with_suffix(".md").write_text(md + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
