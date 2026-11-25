"""실측 자리를 필요성 근거로도 쓰기 — README "실측을 필요성 근거로도 쓰기" 의 규칙 그대로.

가. 본 것 그대로: 놓여 있는 냉장고 중 문이 끝까지 안 열리는 대수, 닿은 것, 살 때 알았는지
나. 자리 × 제품 DB 의 모든 쌍에서 "폭만 재기" 와 전체 판정을 비교한 표

    python evaluation/width_only.py                  # sites/ 의 실측 자리 전부
    python evaluation/width_only.py --with-example   # _예시 까지 (스크립트 확인용)
    python evaluation/width_only.py --out evaluation/results/폭만재기_20261128.json
"""
import argparse
import collections
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parent
sys.path.insert(0, str(REPO / "src"))

from arfit.evaluate import agreement, load_site, merged
from arfit.judge import judge, normalize

SPOT_WIDTH_TOLERANCE = 20  # 두 사람의 자리 폭이 이보다 크게 다르면 나 계산에서 뺀다 (mm)
FULL_OPEN = "끝까지"
# 전체 판정을 세 칸으로 — "들어감 — 문 제한" 은 문이 끝까지 안 열리므로 실패 쪽에 둔다
LEVEL = {"들어감": "통과", "경계": "경계"}
REASON = [("문 열림", "문"), ("서랍", "문"), ("위 여유", "높이"), ("본체", "본체(폭·깊이)"),
          ("설치 여유", "설치 여유"), ("반입", "반입")]


def level(overall: str) -> str:
    return LEVEL.get(overall, "실패")


def reasons(verdict: dict) -> list[str]:
    """판정기가 실패·제한으로 낸 항목의 종류 (한 쌍에 여럿일 수 있음)"""
    out = []
    for c in verdict["checks"]:
        if c["outcome"] not in ("실패", "제한"):
            continue
        kind = next((k for prefix, k in REASON if c["rule"].startswith(prefix)), c["rule"])
        if kind not in out:
            out.append(kind)
    return out


def spot_width(site: dict, room: dict) -> tuple[float | None, str | None]:
    """냉장고장이 있으면 그 안쪽 폭, 없으면 두 측정자가 적은 spot_width 의 평균"""
    alcoves = room.get("alcoves") or []
    if alcoves:
        return float(alcoves[0]["rect"][2]), None
    vals = [m.get("spot_width") for m in site["measures"]]
    if any(v is None for v in vals):
        return None, "spot_width 를 적지 않은 측정자가 있다"
    if max(vals) - min(vals) > SPOT_WIDTH_TOLERANCE:
        return None, f"두 사람의 자리 폭이 {SPOT_WIDTH_TOLERANCE}mm 넘게 다르다 ({vals})"
    return sum(vals) / len(vals), None


def aligned(placement: dict, w_now: float, w_new: float) -> dict:
    """지금 냉장고와 뒷면·가운데를 맞춰 다른 모델을 놓는다 (뒤쪽 왼쪽 모서리 기준 좌표)"""
    p = dict(placement)
    shift = (w_now - w_new) / 2
    rot = p.get("rotation", 0)
    if rot == 0:
        p["x"] = p["x"] + shift
    elif rot == 180:
        p["x"] = p["x"] - shift
    elif rot == 90:
        p["y"] = p["y"] + shift
    else:
        p["y"] = p["y"] - shift
    return p


def width_only_pass(W: float, product) -> bool:
    return W >= product.width + 2 * (product.side or 0)


def observed(site: dict) -> dict:
    """가. 놓여 있는 냉장고 문 — 첫 측정자 기록 (두 사람 답이 다르면 agreement 에서 이미 빠짐)"""
    doors = site["measures"][0].get("doors", {})
    not_full = {name: d.get("hits") for name, d in doors.items() if d.get("opens") != FULL_OPEN}
    return {"site": site["site"], "문이 끝까지 안 열림": bool(not_full), "닿은 것": not_full,
            "살 때 알았나": site.get("knew_before_buying")}


def run(sites_dir: pathlib.Path, products_dir: pathlib.Path, with_example: bool = False,
        limit: int | None = None) -> dict:
    products = []
    for f in sorted(products_dir.glob("*.json"))[:limit]:
        raw = json.loads(f.read_text(encoding="utf-8"))
        products.append((f.stem, raw, normalize(raw)))

    table = collections.Counter()
    c_reasons = collections.Counter()
    seen, skipped, per_site = [], [], []
    for d in sorted(sites_dir.iterdir()):
        if not d.is_dir() or (d.name.startswith("_") and not with_example):
            continue
        site = load_site(d)
        problems = agreement(site["measures"])
        if problems:
            skipped.append({"site": site["site"], "이유": problems})
            continue
        seen.append(observed(site))
        if not site.get("product"):
            skipped.append({"site": site["site"], "이유": [f"지금 냉장고 도면이 없다 (모델 {site.get('model')})"]})
            continue
        if site.get("width_only_skip"):
            # 자리 폭을 한 대 기준으로 정할 수 없는 자리(예: 냉장고장 하나에 두 대 나란히) — 이유는 로그에 적는다
            skipped.append({"site": site["site"], "이유": [f"폭만 재기에서 뺌: {site['width_only_skip']}"]})
            continue
        m = merged(site["measures"])
        W, why = spot_width(site, m["room"])
        if W is None:
            skipped.append({"site": site["site"], "이유": [why]})
            continue
        now = normalize(json.loads((REPO / site["product"]).read_text(encoding="utf-8")))
        site_rows, door_fail_among_width_ok = [], 0
        for pid, raw, prod in products:
            v = judge(raw, m["room"], aligned(m["placement"], now.width, prod.width))
            wo, lv = width_only_pass(W, prod), level(v["overall"])
            table[(wo, lv)] += 1
            rs = reasons(v)
            if wo and lv == "실패":
                c_reasons.update(rs)
                if "문" in rs:
                    door_fail_among_width_ok += 1
            site_rows.append({"제품": pid, "폭만 재기": "통과" if wo else "실패", "전체 판정": v["overall"], "이유": rs})
        per_site.append({"site": site["site"], "자리 폭": W, "폭은 맞는데 문이 안 열리는 모델 수": door_fail_among_width_ok,
                         "쌍": site_rows})

    summary = {
        "가. 본 것": {
            "자리 수": len(seen),
            "문이 끝까지 안 열리는 냉장고": sum(s["문이 끝까지 안 열림"] for s in seen),
            "그중 살 때 몰랐음": sum(s["문이 끝까지 안 열림"] and s["살 때 알았나"] == "몰랐음" for s in seen),
        },
        "나. 표 (쌍 수)": {
            "폭만 재면 통과": {k: table[(True, k)] for k in ("통과", "경계", "실패")},
            "폭만 재도 실패": {k: table[(False, k)] for k in ("통과", "경계", "실패")},
        },
        "나. c 의 이유 (한 쌍에 여럿이면 모두 셈)": dict(c_reasons),
        "나. 자리 단위": {
            "계산한 자리": len(per_site),
            "폭이 맞는 모델 중 문이 안 열리는 모델이 하나 이상인 자리":
                sum(s["폭은 맞는데 문이 안 열리는 모델 수"] > 0 for s in per_site),
        },
        "제품 수": len(products),
    }
    return {"summary": summary, "observed": seen, "sites": per_site, "skipped": skipped}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="실측 자리에서 '폭만 재기' 와 전체 판정을 비교한다")
    ap.add_argument("--sites", default=str(ROOT / "sites"))
    ap.add_argument("--products", default=str(REPO / "extraction" / "products"))
    ap.add_argument("--with-example", action="store_true", help="_예시 자리도 넣는다 (스크립트 확인용)")
    ap.add_argument("--out", help="결과 JSON 을 저장할 파일")
    a = ap.parse_args()
    res = run(pathlib.Path(a.sites), pathlib.Path(a.products), a.with_example)
    for s in res["skipped"]:
        print(f"## {s['site']} — 뺌: " + " / ".join(s["이유"]))
    print(json.dumps(res["summary"], ensure_ascii=False, indent=1))
    if a.out:
        pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
