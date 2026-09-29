from __future__ import annotations

import json
import pathlib

from .judge import judge

# 문이 실제로 어디까지 열렸는지 — 실측 기록에 쓰는 세 가지 답. 숫자가 클수록 잘 열린다
DOOR_TRUTH = {"끝까지": 2, "90도 넘게": 1, "90도 못 감": 0}
DRAWER_TRUTH = {"끝까지": 1, "못 뺌": 0}
# 판정기의 답을 같은 눈금으로. 경계는 눈금에 없다(따로 센다)
DOOR_JUDGED = {"통과": 2, "제한": 1, "실패": 0}
DRAWER_JUDGED = {"통과": 1, "실패": 0}

# 두 사람이 잰 값이 이보다 많이 다르면 그 자리는 정답으로 쓰지 않는다
AGREE_MM = 20.0


def load_site(site_dir: pathlib.Path) -> dict:
    site = json.loads((site_dir / "site.json").read_text(encoding="utf-8"))
    site["measures"] = [json.loads(p.read_text(encoding="utf-8"))
                        for p in sorted(site_dir.glob("*.json")) if p.name != "site.json"]
    site["dir"] = site_dir
    return site


def _points(m: dict) -> list[tuple[str, float, float]]:
    room = m["room"]
    pts = [(f"벽 {i + 1}번째 점", x, y) for i, (x, y) in enumerate(room["walls"])]
    for o in room.get("obstacles", []):
        x, y, w, h = o["rect"]
        pts += [(f"{o['name']} 위치", x, y), (f"{o['name']} 크기", w, h)]
    p = m["placement"]
    pts.append(("냉장고 위치", p["x"], p["y"]))
    return pts


def agreement(measures: list[dict]) -> list[str]:
    """두 사람 기록이 정답으로 쓸 만큼 같은지 본다. 다른 점을 문장으로 돌려준다(비어 있으면 합격)."""
    if len(measures) < 2:
        return [f"측정이 {len(measures)}명뿐 — 두 사람이 각자 재야 한다"]
    a, b = measures[0], measures[1]
    who = f"{a.get('measurer', '1번')}·{b.get('measurer', '2번')}"
    problems = []
    pa, pb = _points(a), _points(b)
    if [n for n, *_ in pa] != [n for n, *_ in pb]:
        return [f"{who}: 벽 점 수나 가구 목록(이름·순서)이 다르다"]
    for (name, ax, ay), (_, bx, by) in zip(pa, pb):
        d = max(abs(ax - bx), abs(ay - by))
        if d > AGREE_MM:
            problems.append(f"{who}: {name} 이(가) {d:.0f}mm 다르다 (허용 {AGREE_MM:.0f}mm)")
    if a["placement"].get("rotation", 0) != b["placement"].get("rotation", 0):
        problems.append(f"{who}: 냉장고 방향(rotation)이 다르다")
    for kind in ("doors", "drawers"):
        ta, tb = a.get(kind, {}), b.get(kind, {})
        if set(ta) != set(tb):
            problems.append(f"{who}: 기록한 {kind} 이름이 다르다")
            continue
        for name in ta:
            if ta[name]["opens"] != tb[name]["opens"]:
                problems.append(f"{who}: '{name}' 이 열리는 정도가 다르다 ({ta[name]['opens']} / {tb[name]['opens']})")
    return problems


def merged(measures: list[dict]) -> dict:
    """두 사람 값의 평균으로 방·위치를 만든다. 문 답은 두 사람이 같을 때만 여기까지 온다."""
    a, b = measures[0], measures[1]
    room = json.loads(json.dumps(a["room"]))
    room["walls"] = [[(x1 + x2) / 2, (y1 + y2) / 2] for (x1, y1), (x2, y2) in zip(a["room"]["walls"], b["room"]["walls"])]
    for oa, ob, o in zip(a["room"].get("obstacles", []), b["room"].get("obstacles", []), room.get("obstacles", [])):
        o["rect"] = [(p + q) / 2 for p, q in zip(oa["rect"], ob["rect"])]
        for k in ("height", "bottom"):
            if oa.get(k) is not None and ob.get(k) is not None:
                o[k] = (oa[k] + ob[k]) / 2
    placement = {
        "x": (a["placement"]["x"] + b["placement"]["x"]) / 2,
        "y": (a["placement"]["y"] + b["placement"]["y"]) / 2,
        "rotation": a["placement"].get("rotation", 0),
    }
    return {"room": room, "placement": placement, "doors": a.get("doors", {}), "drawers": a.get("drawers", {})}


def _compare(truth_level: int, outcome: str, judged_scale: dict) -> str:
    if outcome == "경계":
        return "경계"
    level = judged_scale[outcome]
    if level == truth_level:
        return "일치"
    # 판정이 실제보다 좋게 말했다 = 틀린 "열립니다". 가장 나쁜 오류(반증 조건 4)
    return "위험 오류" if level > truth_level else "보수 오류"


def score_site(site: dict, product: dict) -> dict:
    m = merged(site["measures"])
    v = judge(product, m["room"], m["placement"])
    checks = {c["rule"]: c for c in v["checks"]}
    rows = []

    body = checks["본체"]
    rows.append({"항목": "본체", "실제": "들어감", "판정": body["outcome"],
                 "결과": "경계" if body["outcome"] == "경계" else ("일치" if body["outcome"] == "통과" else "보수 오류")})

    for name, t in m["doors"].items():
        rule = f"문 열림 — {name}"
        if rule not in checks:
            names = [r.split("— ", 1)[1] for r in checks if r.startswith("문 열림")]
            raise ValueError(f"{site['site']}: 문 '{name}' 이 제품에 없다. 제품의 문 이름: {names}")
        c = checks[rule]
        rows.append({"항목": rule, "실제": t["opens"], "판정": c["outcome"],
                     "결과": _compare(DOOR_TRUTH[t["opens"]], c["outcome"], DOOR_JUDGED), "이유": c["detail"]})

    for name, t in m["drawers"].items():
        rule = f"서랍 — {name}"
        if rule not in checks:
            raise ValueError(f"{site['site']}: 서랍 '{name}' 이 제품에 없다")
        c = checks[rule]
        rows.append({"항목": rule, "실제": t["opens"], "판정": c["outcome"],
                     "결과": _compare(DRAWER_TRUTH[t["opens"]], c["outcome"], DRAWER_JUDGED), "이유": c["detail"]})

    return {"site": site["site"], "overall": v["overall"], "rows": rows,
            "설치 여유": checks["설치 여유"]["outcome"]}


def summarize(results: list[dict]) -> dict:
    rows = [r for s in results for r in s["rows"]]
    n = len(rows)
    count = {k: sum(r["결과"] == k for r in rows) for k in ("일치", "경계", "보수 오류", "위험 오류")}
    decided = n - count["경계"]
    agree = count["일치"] / decided * 100 if decided else None
    border = count["경계"] / n * 100 if n else None
    return {
        "자리 수": len(results),
        "판정 수": n,
        **count,
        "일치율(%)": None if agree is None else round(agree, 1),
        "경계 비율(%)": None if border is None else round(border, 1),
        "반증 조건": {
            "2. 일치율 90% 이상": None if agree is None else agree >= 90,
            "3. 경계 20% 이하": None if border is None else border <= 20,
            "4. 위험 오류 0건": count["위험 오류"] == 0,
        },
    }
