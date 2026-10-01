"""반입 경로 — 냉장고를 세워서 옮길 때 현관문·복도·꺾이는 곳·방문을 지나갈 수 있나 (#46).

room.json 의 route 는 지나가는 순서대로 적은 목록이다.
  {"kind": "door",   "name": "현관문",   "width": 900, "height": 2000}   # 문틀 안쪽 폭·높이
  {"kind": "hall",   "name": "복도",     "width": 1000}
  {"kind": "corner", "name": "복도 꺾임", "width_in": 1000, "width_out": 1100}  # 직각으로 꺾이는 곳의 두 복도 폭
"""
from __future__ import annotations

import math

from .model import InputError, _positive

PASS, BORDER, FAIL = "통과", "경계", "실패"
# 손이나 운반 밴드가 들어갈 자리. 제조사 반입 기준이 따로 있으면 그 값이 우선이다
CARRY_MARGIN = 30.0
KINDS = ("door", "hall", "corner")
UNKNOWN_DOORLESS = " (도면에 문 뺀 깊이가 없어, 냉장고 문을 떼고 옮기는 경우는 판단하지 못함)"


def parse_route(raw) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(r, dict) for r in raw):
        raise InputError("route 는 [{...}, ...] 모양이어야 합니다")
    out = []
    for i, r in enumerate(raw):
        kind = r.get("kind")
        if kind not in KINDS:
            raise InputError(f"route[{i}].kind 는 door / hall / corner 중 하나여야 합니다 (받은 값: {kind!r})")
        name = r.get("name") or {"door": "문", "hall": "복도", "corner": "꺾이는 곳"}[kind]
        if kind == "corner":
            a, b = _positive(r.get("width_in"), f"route[{i}].width_in"), _positive(r.get("width_out"), f"route[{i}].width_out")
            if a is None or b is None:
                raise InputError(f"route[{i}] ({name}): 꺾이는 곳은 width_in·width_out 이 있어야 합니다")
            out.append({"kind": kind, "name": name, "width_in": a, "width_out": b})
        else:
            w = _positive(r.get("width"), f"route[{i}].width")
            if w is None:
                raise InputError(f"route[{i}] ({name}): width 가 있어야 합니다")
            out.append({"kind": kind, "name": name, "width": w, "height": _positive(r.get("height"), f"route[{i}].height")})
    return out


def corner_max_length(a: float, b: float, w: float) -> float:
    """폭 a 복도에서 폭 b 복도로 직각으로 꺾을 때, 폭 w 인 긴 상자가 돌 수 있는 최대 길이(위에서 본 평면).

    L(θ) = (a − w·sinθ)/cosθ + (b − w·cosθ)/sinθ 의 최솟값 (θ 는 상자가 첫 복도와 이루는 각).
    """
    if a <= w or b <= w:
        return 0.0
    best = math.inf
    for k in range(1, 900):
        th = math.radians(k / 10)
        s, c = math.sin(th), math.cos(th)
        best = min(best, (a - w * s) / c + (b - w * c) / s)
    return max(best, 0.0)


def _grade(margin: float, err: float) -> str:
    return PASS if margin > err else BORDER if margin >= -err else FAIL


def _passage(width: float, narrow: float, err: float) -> tuple[str, float]:
    margin = width - (narrow + CARRY_MARGIN)
    return _grade(margin, err), margin


def _corner(a: float, b: float, narrow: float, long: float, err: float) -> tuple[str, float]:
    w = narrow + CARRY_MARGIN
    if long <= corner_max_length(a - err, b - err, w):
        return PASS, corner_max_length(a, b, w)
    if long <= corner_max_length(a + err, b + err, w):
        return BORDER, corner_max_length(a, b, w)
    return FAIL, corner_max_length(a, b, w)


def check_route(route: list[dict], width: float, depth: float, depth_without_door: float | None,
                height: float | None, err: float) -> list[dict]:
    """경로의 각 지점을 판정한다. 냉장고 문을 떼면 지나가는 곳은 '경계'로 알린다(설치 기사와 확인)."""
    dims = (min(width, depth), max(width, depth))
    doorless = None
    if depth_without_door is not None and depth_without_door < depth:
        doorless = (min(width, depth_without_door), max(width, depth_without_door))
    checks = []
    for r in route:
        if r["kind"] == "corner":
            outcome, l_max = _corner(r["width_in"], r["width_out"], *dims, err)
            detail = (f"{r['width_in']:.0f}·{r['width_out']:.0f}mm 복도에서 돌 수 있는 길이 약 {l_max:.0f}mm, "
                      f"냉장고 {dims[1]:.0f}mm (폭 {dims[0]:.0f} + 운반 여유 {CARRY_MARGIN:.0f})")
            if outcome != PASS and doorless and _corner(r["width_in"], r["width_out"], *doorless, err)[0] == PASS:
                outcome, detail = BORDER, detail + f" — 냉장고 문을 떼면({doorless[1]:.0f}mm) 돌 수 있음, 설치 기사와 확인"
            elif outcome != PASS and doorless is None:
                detail += UNKNOWN_DOORLESS
        else:
            outcome, margin = _passage(r["width"], dims[0], err)
            detail = f"폭 {r['width']:.0f}mm, 냉장고 좁은 쪽 {dims[0]:.0f} + 운반 여유 {CARRY_MARGIN:.0f} → 여유 {margin:.0f}mm"
            if outcome != PASS and doorless and _passage(r["width"], doorless[0], err)[0] == PASS:
                outcome, detail = BORDER, detail + f" — 냉장고 문을 떼면({doorless[0]:.0f}mm) 지나감, 설치 기사와 확인"
            elif outcome != PASS and doorless is None:
                detail += UNKNOWN_DOORLESS
            if r.get("height") is not None and height is not None:
                h_out = _grade(r["height"] - height, err)
                if h_out != PASS:
                    detail += f" / 높이 {r['height']:.0f}mm 에 냉장고 {height:.0f}mm — 세워서는 {'못 지나감' if h_out == FAIL else '오차 안'}"
                    outcome = FAIL if FAIL in (outcome, h_out) else BORDER
            if outcome == FAIL and "떼면" not in detail and "못 지나감" not in detail and "판단하지 못함" not in detail:
                detail += " — 지나갈 수 없음"
        if outcome == BORDER and "떼면" not in detail and "오차" not in detail:
            detail += f" (측정 오차 {err:.0f}mm 안 — 줄자로 확인)"
        checks.append({"rule": f"반입 — {r['name']}", "outcome": outcome, "detail": detail})
    return checks

