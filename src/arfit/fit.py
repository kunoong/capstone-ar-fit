"""자리부터 찾기 — 방과 자리 하나를 주면, 제품마다 그 자리에 놓아 판정한 결과를 모은다.

판정은 judge() 가 그대로 한다. 여기서는 제품을 자리에 놓는 위치를 정하고, 결과를 목록에 쓸 만큼만 추린다.

자리(spot)는 {"x", "y", "rotation"} — **자리 뒷면의 가운데 점**과 놓는 방향(placement 의 rotation 과 같은 뜻, 0 이면 문이 y+ 쪽).
제품은 뒷면 가운데를 그 점에 맞춘 뒤, 화면의 clampInRoom(web/placement-data.js)과 같은 규칙으로 방 안에 밀어 넣는다
(자리가 냉장고장 안이고 제품이 그 폭에 들어가면 냉장고장 안으로). 그래서 구석에 찍은 자리에서도 벽을 뚫고 놓이지 않는다.

설치 기사가 놓듯이 놓는다: 자리의 뒷선에서 **제조사가 띄우라는 뒤 여유 + 재는 오차**만큼 앞으로 내고, 옆 벽과도
옆 여유 + 재는 오차만큼은 띄운다. 벽에 바짝 붙여 놓으면 어느 제품이든 "설치 여유가 모자람"이 되어 목록이 쓸모없어진다.
자리가 좁아 그만큼 띄울 수 없으면 한쪽에 붙여 놓고, 들어가는지는 판정기가 말한다.
"""
from __future__ import annotations

import math
import time

from shapely.geometry import Point

from .judge import ALCOVE_GAP, MAX_ROUTE, PASS, ROTATIONS, judge, load_room
from .model import InputError, normalize
from .route import parse_route

LEVEL = {"통과": "pass", "제한": "warn", "경계": "warn", "실패": "fail"}
LEVEL_ORDER = {"pass": 0, "warn": 1, "fail": 2}
SEVERITY = ["통과", "제한", "경계", "실패"]
# 목록 카드에 쓰는 짧은 말 — 화면(web/result-text.js 의 SHORT)과 같은 낱말
HEADLINE = {
    "들어감": "들어가고 문도 끝까지 열려요",
    "들어감 — 문 제한": "들어가지만 문이 끝까지 안 열려요",
    "놓을 수는 있지만 쓸 수 없음": "놓을 수는 있지만 쓰기 불편해요",
    "안 들어감": "들어가지 않아요",
    "경계": "거의 맞아요 — 줄자로 확인이 필요해요",
}
# 뒷면을 따라가는 방향(제품의 왼쪽 → 오른쪽) — geometry.place 의 회전과 같다
ALONG = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}
# 앞면이 보는 쪽
FRONT = {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}
GAP_EXTRA = 1.0    # 판정기는 여유가 오차보다 "커야" 통과 — 딱 오차만큼이면 경계라 1mm 더 띄운다
SPOT_TOL = 1.0     # 벽선 위에 찍은 자리도 방 안으로 본다


class SpotError(ValueError):
    """자리(spot)가 잘못됨 — API 는 422 로 답한다"""


def load_spot(raw, room_raw: dict) -> dict:
    """자리를 읽고 방(냉장고장 포함) 안에 있는지 본다. 방이 잘못됐으면 load_room 의 오류가 그대로 나간다."""
    if not isinstance(raw, dict):
        raise SpotError("spot 은 {\"x\": .., \"y\": .., \"rotation\": ..} 모양이어야 합니다")
    out = {}
    for key in ("x", "y"):
        v = raw.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise SpotError(f"spot.{key} 는 숫자여야 합니다 (받은 값: {v!r})")
        out[key] = float(v)
    rot = raw.get("rotation", 0)
    if isinstance(rot, bool) or rot not in ROTATIONS:
        raise SpotError(f"spot.rotation 은 0, 90, 180, 270 중 하나여야 합니다 (받은 값: {rot!r})")
    out["rotation"] = int(rot)
    room = load_room(room_raw)[0]
    # 들어오는 길도 여기서 한 번 본다 — 방 입력 오류를 제품마다 되풀이해 만나지 않게
    if isinstance(room_raw.get("route"), list) and len(room_raw["route"]) > MAX_ROUTE:
        raise InputError(f"route 는 {MAX_ROUTE}곳까지입니다")
    parse_route(room_raw.get("route"))
    if room.distance(Point(out["x"], out["y"])) > SPOT_TOL:
        raise SpotError(f"자리 ({out['x']:g}, {out['y']:g}) 가 방 밖에 있습니다")
    return out


def _footprint(x: float, y: float, rot: int, w: float, d: float) -> tuple[float, float, float, float]:
    return {0: (x, y, x + w, y + d), 90: (x - d, y, x, y + w), 180: (x - w, y - d, x, y), 270: (x, y - w, x + d, y)}[rot]


def _shift(a: float, b: float, lo: float, hi: float) -> float:
    # 화면의 clampInRoom 과 같다: 범위보다 크면 앞쪽(lo)에 붙이고, 넘친 쪽만 밀어 넣는다
    if a < lo or b - a > hi - lo:
        return lo - a
    return hi - b if b > hi else 0.0


def place_at_spot(spot: dict, width: float, depth: float, room_raw: dict, rear_gap: float = 0.0, side_gap: float = 0.0) -> dict:
    """제품(폭 width × 깊이 depth)을 자리에 놓는 placement {x, y, rotation} — x, y 는 제품 뒷면 왼쪽 모서리.
    rear_gap: 자리 뒷선에서 앞으로 내는 거리, side_gap: 옆 벽(냉장고장 옆 벽)에서 띄우는 거리."""
    rot = spot["rotation"]
    ux, uy = ALONG[rot]
    fx, fy = FRONT[rot]
    x, y = spot["x"] - ux * width / 2 + fx * rear_gap, spot["y"] - uy * width / 2 + fy * rear_gap
    x0, y0, x1, y1 = _footprint(x, y, rot, width, depth)
    xs = [p[0] for p in room_raw["walls"]]
    ys = [p[1] for p in room_raw["walls"]]
    bx0, by0, bx1, by1 = min(xs), min(ys), max(xs), max(ys)
    bounds = ((bx0, bx1), (by0, by1))
    for a in room_raw.get("alcoves") or []:
        rx, ry, rw, rd = a["rect"]
        if not (rx - SPOT_TOL <= spot["x"] <= rx + rw + SPOT_TOL and ry - SPOT_TOL <= spot["y"] <= ry + rd + SPOT_TOL):
            continue
        # 냉장고장이 방의 어느 쪽에 붙었나 — 그 벽을 따라서는 냉장고장 폭 안, 벽에 수직으로는 냉장고장 안쪽 벽 ~ 방 반대쪽 벽
        if ry + rd <= by0 + ALCOVE_GAP and x1 - x0 <= rw:
            bounds = ((rx, rx + rw), (ry, by1))
        elif ry >= by1 - ALCOVE_GAP and x1 - x0 <= rw:
            bounds = ((rx, rx + rw), (by0, ry + rd))
        elif rx + rw <= bx0 + ALCOVE_GAP and y1 - y0 <= rd:
            bounds = ((rx, bx1), (ry, ry + rd))
        elif rx >= bx1 - ALCOVE_GAP and y1 - y0 <= rd:
            bounds = ((bx0, rx + rw), (ry, ry + rd))
        else:
            continue
        break
    # 벽을 따라서는 양쪽으로 side_gap, 벽에 수직으로는 뒤쪽만 rear_gap 만큼 안쪽에서 가둔다
    bounds = [list(bounds[0]), list(bounds[1])]
    along = 0 if rot in (0, 180) else 1
    bounds[along][0] += side_gap
    bounds[along][1] -= side_gap
    bounds[1 - along][0 if (fx + fy) > 0 else 1] += (fx + fy) * rear_gap
    x += _shift(x0, x1, *bounds[0])
    y += _shift(y0, y1, *bounds[1])
    return {"x": round(x, 1), "y": round(y, 1), "rotation": rot}


def _worst(checks: list[dict]) -> dict | None:
    return max(checks, key=lambda c: SEVERITY.index(c["outcome"]), default=None)


def alcove_too_narrow(spot: dict, width: float, room_raw: dict) -> dict | None:
    """자리가 냉장고장 안인데 제품 폭이 장 폭(여는 쪽)보다 넓으면 그 냉장고장, 아니면 None."""
    for a in room_raw.get("alcoves") or []:
        rx, ry, rw, rd = a["rect"]
        if rx - SPOT_TOL <= spot["x"] <= rx + rw + SPOT_TOL and ry - SPOT_TOL <= spot["y"] <= ry + rd + SPOT_TOL:
            return a if width > (rw if spot["rotation"] in (0, 180) else rd) else None
    return None


def alcove_protrusion(spot: dict, placement: dict, width: float, depth: float, room_raw: dict) -> float | None:
    """자리가 냉장고장 안이면, 놓인 제품의 앞면이 장 입구(방 벽선)보다 얼마나 앞으로 나오는지(mm, + 면 장 밖으로 나옴).
    냉장고장 자리가 아니면 None. 장 깊이가 560 인데 제품 깊이가 700 이면 판정은 "통과"여도 14cm 가 장 밖으로 나온다(#81 리뷰)."""
    for a in room_raw.get("alcoves") or []:
        rx, ry, rw, rd = a["rect"]
        if not (rx - SPOT_TOL <= spot["x"] <= rx + rw + SPOT_TOL and ry - SPOT_TOL <= spot["y"] <= ry + rd + SPOT_TOL):
            continue
        x0, y0, x1, y1 = _footprint(placement["x"], placement["y"], placement["rotation"], width, depth)
        xs = [p[0] for p in room_raw["walls"]]
        ys = [p[1] for p in room_raw["walls"]]
        rot = placement["rotation"]
        # 장이 방의 어느 벽 뒤에 붙었나에 따라 입구 선이 정해진다. 제품 앞면이 그 입구를 향할 때만 잰다
        if ry + rd <= min(ys) + ALCOVE_GAP and rot == 0:
            return round(y1 - (ry + rd), 1)
        if ry >= max(ys) - ALCOVE_GAP and rot == 180:
            return round(ry - y0, 1)
        if rx + rw <= min(xs) + ALCOVE_GAP and rot == 270:
            return round(x1 - (rx + rw), 1)
        if rx >= max(xs) - ALCOVE_GAP and rot == 90:
            return round(rx - x0, 1)
        return None
    return None


def fit_one(pid: str, product: dict, room_raw: dict, spot: dict) -> dict:
    """제품 하나를 자리에 놓아 판정한 결과 — 목록 카드 한 장에 쓸 만큼."""
    p = normalize(product)
    err = float(room_raw.get("measure_error", 30))
    placement = place_at_spot(spot, p.width, p.depth_total, room_raw,
                              rear_gap=p.rear + err + GAP_EXTRA, side_gap=max(p.side, p.side_hinge_extra) + err + GAP_EXTRA)
    verdict = judge(product, room_raw, placement)
    checks = verdict["checks"]
    worst = _worst(checks)
    passed = sum(c["outcome"] == PASS for c in checks)
    level = LEVEL[worst["outcome"]] if worst else "pass"
    overall, headline = verdict["overall"], HEADLINE.get(verdict["overall"], verdict["overall"])
    reason = f"{worst['rule']}: {worst['detail']}" if worst and worst["outcome"] != PASS else f"{passed}개 항목 모두 통과"
    narrow = alcove_too_narrow(spot, p.width, room_raw)
    if narrow:
        # place_at_spot 은 장보다 넓은 제품을 장 밖(방 안)에 놓는다 — 사람이 물은 건 "이 장에 들어가나"라 그 판정은 쓰지 않는다
        span = narrow["rect"][2] if spot["rotation"] in (0, 180) else narrow["rect"][3]
        level, overall = "fail", "안 들어감"
        headline = f"{narrow.get('name') or '냉장고장'}보다 넓어서 들어가지 않아요"
        reason = f"냉장고장 폭: 제품 폭 {p.width:g}mm 가 장 폭 {span:g}mm 보다 넓음"
    return {
        "id": pid,
        "maker": product.get("maker") or "",
        "model": p.model,
        "size": verdict["meta"]["product_size"],
        "human_checked": (product.get("provenance") or {}).get("human_checked") is True,
        "level": level,
        "overall": overall,
        "headline": headline,
        # 가장 나쁜 항목의 이유(판정기 원문). 다 통과면 통과 수
        "reason": reason,
        "passed": passed,
        "total": len(checks),
        "placement": placement,
        # 냉장고장 자리면 앞면이 장 입구보다 나오는 길이(mm, + 면 밖으로). 장보다 넓어 못 들어가면 의미가 없어 None
        "protrude_mm": None if narrow else alcove_protrusion(spot, placement, p.width, p.depth_total, room_raw),
        # 화면이 결과 화면과 같은 말로 풀어 쓰도록 — 도형은 뺀 항목과 문 각도
        "checks": checks,
        "angles": verdict["meta"]["achievable_angles"],
    }


def fit_all(products: list[tuple[str, dict]], room_raw: dict, spot_raw) -> dict:
    """products = [(id, product.json), …]. 통과 → 확인 → 실패 순, 같은 등급 안에서는 모델명 순."""
    started = time.perf_counter()
    spot = load_spot(spot_raw, room_raw)
    found, skipped = [], []
    for pid, product in products:
        try:
            found.append(fit_one(pid, product, room_raw, spot))
        except (KeyError, ValueError, TypeError, OverflowError) as e:
            # 방은 위에서 이미 봤다 — 여기서 걸리는 것은 그 제품의 문제라 그 제품만 건너뛴다
            skipped.append({"id": pid, "reason": str(e)})
    found.sort(key=lambda r: (LEVEL_ORDER[r["level"]], r["model"], r["id"]))
    counts = {k: sum(r["level"] == k for r in found) for k in LEVEL_ORDER}
    return {"spot": spot, "counts": counts, "products": found, "skipped": skipped,
            "elapsed_ms": round((time.perf_counter() - started) * 1000)}
