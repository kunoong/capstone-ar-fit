from __future__ import annotations

import math

from shapely import affinity
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

from . import geometry as g
from .model import InputError, _num, _positive, normalize
from .route import CARRY_MARGIN, check_route, parse_route

PASS, BORDER, LIMITED, FAIL = "통과", "경계", "제한", "실패"

OVERALL_ORDER = [
    ("안 들어감", "body"),
    ("놓을 수는 있지만 쓸 수 없음", "use"),
    ("경계", "border"),
    ("들어감 — 문 제한", "limited"),
    ("들어감", "ok"),
]


ROTATIONS = (0, 90, 180, 270)
# 공개 주소에서 요청 하나가 서버를 오래 붙잡지 않게(PR #48 리뷰: 장애물 5,000개면 28초). 실제 방은 수십 개다
MAX_WALL_POINTS = 200
MAX_OBSTACLES = 200
MAX_ROUTE = 50
MAX_ALCOVES = 10
ALCOVE_GAP = 20.0
MOVE_STEP = 10.0
MOVE_MAX = 3000.0


def _point(p, name):
    if not isinstance(p, (list, tuple)) or len(p) != 2:
        raise InputError(f"{name} 은(는) [x, y] 두 숫자여야 합니다 (받은 값: {p!r})")
    return (_num(p[0], name), _num(p[1], name))


def load_room(raw: dict):
    if not isinstance(raw, dict):
        raise InputError("room 은 {...} 모양이어야 합니다")
    walls = raw.get("walls")
    if not isinstance(walls, list) or len(walls) < 3:
        raise InputError("walls 는 점 3개 이상의 목록이어야 합니다")
    if len(walls) > MAX_WALL_POINTS:
        raise InputError(f"walls 는 점 {MAX_WALL_POINTS}개까지입니다 (받은 개수: {len(walls)})")
    room = Polygon([_point(p, f"walls[{i}]") for i, p in enumerate(walls)])
    if not room.is_valid or room.area <= 0:
        raise ValueError("walls 가 올바른 다각형이 아닙니다")
    items = []
    obstacles = raw.get("obstacles", [])
    if not isinstance(obstacles, list) or not all(isinstance(o, dict) for o in obstacles):
        raise InputError("obstacles 는 [{...}, ...] 모양이어야 합니다")
    if len(obstacles) > MAX_OBSTACLES:
        raise InputError(f"obstacles 는 {MAX_OBSTACLES}개까지입니다 (받은 개수: {len(obstacles)})")
    for i, o in enumerate(obstacles):
        rect = o.get("rect")
        if not isinstance(rect, (list, tuple)) or len(rect) != 4:
            raise InputError(f"obstacles[{i}].rect 는 [x, y, 폭, 깊이] 네 숫자여야 합니다")
        x, y = _num(rect[0], f"obstacles[{i}].rect"), _num(rect[1], f"obstacles[{i}].rect")
        w, h = _positive(rect[2], f"obstacles[{i}] 폭"), _positive(rect[3], f"obstacles[{i}] 깊이")
        bottom = _num(o.get("bottom", 0) or 0, f"obstacles[{i}].bottom")
        top = o.get("height")
        top = math.inf if top is None else _num(top, f"obstacles[{i}].height")
        if top <= bottom:
            raise ValueError(f"{o.get('name', '가구')}: height 가 bottom 보다 커야 합니다")
        items.append({"poly": box(x, y, x + w, y + h), "name": o.get("name", "가구"), "bottom": bottom, "top": top,
                      "err": _item_err(o, f"obstacles[{i}]")})
    err = _num(raw.get("measure_error", 30), "measure_error")
    if err < 0:
        raise InputError("measure_error 는 0 이상이어야 합니다")
    cells = []
    room = add_alcoves(room, items, raw.get("alcoves"), cells)
    for it in items:
        it["err"] = err if it["err"] is None else it["err"]
    ceiling = _positive(raw.get("ceiling"), "ceiling")
    return room, items, err, ceiling, Space(room, cells, err)


def _item_err(raw: dict, name: str) -> float | None:
    """가구·냉장고장마다 따로 준 측정 오차. 줄자로 다시 잰 것만 작게 준다 (#65 질문). 없으면 방 전체 값."""
    v = raw.get("measure_error")
    if v is None:
        return None
    v = _num(v, f"{name}.measure_error")
    if v < 0:
        raise InputError(f"{name}.measure_error 는 0 이상이어야 합니다")
    return v


class Space:
    """방 경계를 측정 오차만큼 줄인 것(inner)과 늘린 것(outer). 판정마다 다시 만들지 않는다.

    냉장고장 벽은 그 자리의 오차로 본다 — 스캔으로 잰 방 벽(err)과 줄자로 잰 냉장고장 벽(e)이 섞여 있다.
    냉장고장 오차는 방 전체 오차보다 크게 잡지 않는다(줄자가 스캔보다 부정확할 일은 없다).
    """

    def __init__(self, room, cells, err):
        self.room = room
        inner = [room.buffer(-err, join_style="mitre")]
        rest = room.difference(unary_union([c for c, _ in cells])) if cells else room
        outer = [rest.buffer(err, join_style="mitre")]
        for cell, e in cells:
            e = min(err, e)
            # 입구 쪽은 방과 이어져 있어 칸만 줄이면 입구 모서리에 틈이 생긴다 — 칸 둘레 err 안의 방까지 함께 줄인다
            inner.append(room.intersection(cell.buffer(err, join_style="mitre")).buffer(-e, join_style="mitre"))
            outer.append(cell.buffer(e, join_style="mitre"))
        self.inner = unary_union(inner).intersection(room)
        self.outer = unary_union(outer)


def add_alcoves(room: Polygon, items: list, raw, cells: list | None = None) -> Polygon:
    """움푹한 자리(냉장고장 등)를 방에 붙인다 (#52).

    스캔은 벽선 뒤로 들어간 냉장고장 안을 못 본다(지금 냉장고 앞면만 잡힌다). 줄자로 잰 자리를
    {"name": "냉장고장", "rect": [x, y, 폭, 깊이], "top": 위 장 아랫면 높이} 로 주면 그 칸을 놓을 수 있는 곳으로 넓히고,
    top 이 있으면 그 위를 바닥에서 top 높이부터 막힌 장으로 본다(위 여유 판정에 쓰인다).
    """
    if raw is None:
        return room
    if not isinstance(raw, list) or not all(isinstance(a, dict) for a in raw):
        raise InputError("alcoves 는 [{...}, ...] 모양이어야 합니다")
    if len(raw) > MAX_ALCOVES:
        raise InputError(f"alcoves 는 {MAX_ALCOVES}곳까지입니다")
    for i, a in enumerate(raw):
        name = a.get("name") or f"움푹한 자리 {i + 1}"
        rect = a.get("rect")
        if not isinstance(rect, (list, tuple)) or len(rect) != 4:
            raise InputError(f"alcoves[{i}].rect 는 [x, y, 폭, 깊이] 네 숫자여야 합니다")
        x, y = _num(rect[0], f"alcoves[{i}].rect"), _num(rect[1], f"alcoves[{i}].rect")
        w, h = _positive(rect[2], f"alcoves[{i}] 폭"), _positive(rect[3], f"alcoves[{i}] 깊이")
        cell = box(x, y, x + w, y + h)
        gap = cell.distance(room)
        if gap > ALCOVE_GAP:
            raise InputError(f"{name}: 방 둘레에서 {gap:.0f}mm 떨어져 있습니다 — 방에 붙은 자리여야 합니다")
        # 스캔 벽선이 몇 mm 기울어 자리와 방 사이에 틈이 있으면, 둘 다에 가까운 틈만 메운다(자리를 키우지 않는다)
        bridge = cell.buffer(ALCOVE_GAP).intersection(room.buffer(ALCOVE_GAP)) if gap > 0 else Polygon()
        joined = unary_union([room, cell, bridge]).buffer(0)
        if joined.geom_type != "Polygon":
            raise InputError(f"{name}: 방과 이어지지 않습니다")
        room = joined
        e = _item_err(a, f"alcoves[{i}]")
        if cells is not None and e is not None:
            cells.append((unary_union([cell, bridge]), e))
        top = _positive(a.get("top"), f"alcoves[{i}].top")
        if top is not None:
            items.append({"poly": cell, "name": f"{name} 위 장", "bottom": top, "top": math.inf, "err": e})
    return room


def blocking(items, up_to: float | None, side: int = 0):
    """up_to 높이 아래로 내려온 가구. side=-1 이면 그 가구의 오차만큼 낮춰(확실히 막음), +1 이면 높여(막을 수도 있음) 본다."""
    chosen = [it for it in items if up_to is None or it["bottom"] < up_to + side * it["err"]]
    return [it["poly"] for it in chosen], [it["name"] for it in chosen], [it["err"] for it in chosen]


def blocking_tiers(items, up_to: float | None):
    """(확실히 막는 가구, 막을 수도 있는 가구). 아랫면 높이가 up_to 와 측정 오차 안이면 뒤쪽에만 든다.

    높이 판정(위 여유)은 오차를 보는데 평면 판정이 안 보면, 같은 상부장을 두고
    위 여유는 경계·본체는 실패로 갈린다 (PR #55 리뷰).
    """
    if up_to is None:
        both = blocking(items, None)
        return both, both
    return blocking(items, up_to, -1), blocking(items, up_to, +1)


def classify_tiers(geom, space, tiers):
    """확실한 가구만으로 실패면 실패, 막을 수도 있는 가구까지 넣어도 통과면 통과, 그 사이는 경계.

    돌려주는 (가구, 이름)은 설명에 쓸 쪽 — 실패면 확실한 쪽, 아니면 막을 수도 있는 쪽.
    """
    sure, maybe = tiers
    c = classify(geom, space, sure[0], sure[2])
    if c == FAIL or len(maybe[0]) == len(sure[0]):
        return c, sure
    return (PASS if classify(geom, space, maybe[0], maybe[2]) == PASS else BORDER), maybe


def classify(geom, space, obstacles, errs) -> str:
    """가구마다 자기 오차(errs)로 키우고 줄인다. 방 경계는 Space 가 미리 만들어 둔 것."""
    grown_obs = [o.buffer(e, join_style="mitre") for o, e in zip(obstacles, errs)]
    if not g.collides(geom, space.inner, grown_obs):
        return PASS
    shrunk_obs = [s for s in (o.buffer(-e, join_style="mitre") for o, e in zip(obstacles, errs)) if not s.is_empty]
    if not g.collides(geom, space.outer, shrunk_obs):
        return BORDER
    return FAIL


def nearest_name(geom, room, obstacles, names) -> str:
    overlaps = [(geom.difference(room).area, "벽")] + [
        (geom.intersection(o).area, n) for o, n in zip(obstacles, names)
    ]
    area, who = max(overlaps, key=lambda t: t[0])
    if area > g.AREA_EPS:
        return who
    best, best_d = "벽", room.exterior.distance(geom)
    for o, n in zip(obstacles, names):
        d = o.distance(geom)
        if d < best_d:
            best, best_d = n, d
    return best


def achievable_angle(door, product, place, room, obstacles) -> int:
    swept = place(g.door_at(door, product, 0))
    if g.collides(swept, room, obstacles):
        return 0
    last = 0
    for a in range(1, int(door.max_angle) + 1):
        swept = unary_union([swept, place(g.door_at(door, product, a))])
        if g.collides(swept, room, obstacles):
            return last
        last = a
    return last


def contact(door, product, place, room, obstacles, names, ach):
    """문이 처음 닿는 곳: 닿기 직전 각도 다음 1° 의 문짝이 겹치는 물체와 그 지점 (화면의 빨간 점)."""
    leaf = place(g.door_at(door, product, min(ach + 1, door.max_angle)))
    hits = [(leaf.difference(room), "벽", None)] + [
        (leaf.intersection(o), n, i) for i, (o, n) in enumerate(zip(obstacles, names))
    ]
    part, who, idx = max(hits, key=lambda t: t[0].area)
    if part.area <= g.AREA_EPS:
        return None, None
    pt = part.representative_point()
    return {"name": who, "point": [round(pt.x), round(pt.y)], "angle": ach}, idx


def floor_item(items, poly) -> bool:
    it = next((it for it in items if it["poly"] is poly), None)
    return it is not None and it["bottom"] == 0 and math.isfinite(it["top"])


def move_fix(geom, body, space, obstacles, names, errs, idx):
    """닿는 가구 하나를 몸통 반대쪽(가까운 축)으로 몇 mm 옮기면 geom 이 통과가 되는지. 방 밖으로 나가면 None."""
    o = obstacles[idx]
    dx = o.centroid.x - body.centroid.x
    dy = o.centroid.y - body.centroid.y
    ux, uy = (math.copysign(1, dx), 0) if abs(dx) >= abs(dy) else (0, math.copysign(1, dy))
    room = space.room
    others = obstacles[:idx] + obstacles[idx + 1:]
    other_errs = errs[:idx] + errs[idx + 1:]
    d = MOVE_STEP
    while d <= MOVE_MAX:
        moved = affinity.translate(o, ux * d, uy * d)
        if moved.difference(room).area > g.AREA_EPS:
            return None
        if any(moved.intersection(x).area > g.AREA_EPS for x in others):  # 다른 가구와 겹치는 자리는 건너뜀
            d += MOVE_STEP
            continue
        if classify(geom, space, others + [moved], other_errs + [errs[idx]]) == PASS:
            return {"move": names[idx], "mm": d, "direction": [ux, uy]}
        d += MOVE_STEP
    return None


def space_detail(outcome, geom, room, obstacles, names, err, what) -> str:
    if outcome == PASS:
        d = g.clearance_to(geom, room, obstacles)
        return f"{what}이(가) 벽·가구와 겹치지 않음 (가장 가까운 {nearest_name(geom, room, obstacles, names)}까지 {d:.0f}mm)"
    if outcome == BORDER:
        return f"{what}이(가) {nearest_name(geom, room, obstacles, names)}와(과) 측정 오차 {err:.0f}mm 안에서 맞닿음 — 줄자로 확인"
    return f"{what}이(가) {nearest_name(geom, room, obstacles, names)}와(과) 겹침"


def top_check(p, footprint, items, ceiling, err):
    if p.height is None:
        return None
    limits = [(it["bottom"], it["name"], it["err"]) for it in items
              if it["bottom"] > 0 and it["poly"].intersection(footprint).area > g.AREA_EPS]
    if ceiling is not None:
        limits.append((ceiling, "천장", err))
    if not limits:
        return None
    avail, who, err = min(limits)  # 가장 낮은 것. 오차는 그것을 잰 방법의 오차
    need = p.height + p.top
    margin = avail - need
    head = f"높이 {p.height:.0f}mm + 위 여유 {p.top:.0f}mm = {need:.0f}mm, {who} 아래 {avail:.0f}mm"
    if margin > err:
        return PASS, f"{head} → {margin:.0f}mm 남음", need, who
    if margin >= -err:
        return BORDER, f"{head} → 차이 {margin:.0f}mm, 측정 오차 {err:.0f}mm 안 — 줄자로 바닥에서 {who} 아랫면까지 {need:.0f}mm 이상이면 들어감", need, who
    return FAIL, f"{head} → {-margin:.0f}mm 모자람", need, who


def judge(product_raw: dict, room_raw: dict, placement_raw: dict) -> dict:
    p = normalize(product_raw)
    room, items, err, ceiling, space = load_room(room_raw)
    if not isinstance(placement_raw, dict):
        raise InputError("placement 는 {...} 모양이어야 합니다")
    x = _num(placement_raw.get("x", 0), "placement.x")
    y = _num(placement_raw.get("y", 0), "placement.y")
    rot_raw = _num(placement_raw.get("rotation", 0), "placement.rotation")
    if rot_raw not in ROTATIONS:
        raise InputError(f"rotation 은 0, 90, 180, 270 중 하나여야 합니다 (받은 값: {rot_raw:g})")
    rot = int(rot_raw)

    def place(geom):
        return g.place(geom, x, y, rot)

    body_reach = p.height
    zone_reach = None if p.height is None else p.height + p.top
    body_tiers = blocking_tiers(items, body_reach)
    zone_tiers = blocking_tiers(items, zone_reach)
    # 문 각도·닿는 가구 이름은 확실히 막는 가구로 — "약 N°까지"를 오차 때문에 낮춰 말하지 않는다
    body_obs, body_names, body_errs = body_tiers[0]

    checks = []
    flags = set()

    body = place(g.body(p))
    c, (obs, names, _) = classify_tiers(body, space, body_tiers)
    checks.append({"rule": "본체", "outcome": c, "detail": space_detail(c, body, room, obs, names, err, "본체")})
    if c == FAIL:
        flags.add("body")
    elif c == BORDER:
        flags.add("border")

    if isinstance(room_raw.get("route"), list) and len(room_raw["route"]) > MAX_ROUTE:
        raise InputError(f"route 는 {MAX_ROUTE}곳까지입니다")
    route = parse_route(room_raw.get("route"))
    for rc in check_route(route, p.width, p.depth_total, p.depth_without_door, p.height, err):
        checks.append(rc)
        if rc["outcome"] == FAIL:
            flags.add("body")
        elif rc["outcome"] == BORDER:
            flags.add("border")

    zone = place(g.clearance_zone(p))
    c, (obs, names, _) = classify_tiers(zone, space, zone_tiers)
    need = f"뒤 {p.rear:.0f}mm, 옆 {max(p.side, p.side_hinge_extra):.0f}mm"
    checks.append({"rule": "설치 여유", "outcome": c,
                   "detail": space_detail(c, zone, room, obs, names, err, f"설치 여유 공간({need})")})
    if c == FAIL:
        flags.add("body")
    elif c == BORDER:
        flags.add("border")

    top = top_check(p, body, items, ceiling, err)
    if top is not None:
        c, detail, need_h, who = top
        # need: 줄자로 바닥 → limit 아랫면을 쟀을 때 이 값 이상이면 들어간다 (화면 "[N]mm 넘으면 들어가요")
        checks.append({"rule": "위 여유", "outcome": c, "detail": detail, "need": need_h, "limit": who})
        if c == FAIL:
            flags.add("body")
        elif c == BORDER:
            flags.add("border")

    sweeps = {}
    angles = {}
    doors = {}
    for door in p.doors:
        full = place(g.door_sweep(door, p, door.max_angle))
        at90 = place(g.door_sweep(door, p, min(90.0, door.max_angle)))
        sweeps[door.name] = g.coords(full)
        c_full, _ = classify_tiers(full, space, body_tiers)
        c_90, _ = classify_tiers(at90, space, body_tiers)
        ach = achievable_angle(door, p, place, room, body_obs)
        angles[door.name] = ach
        # 화면이 도면처럼 그리는 값: 경첩, 문 끝이 지나는 호(3° 마다), 닫힌 문짝 (#74 뒤 건웅 — "문 열리는 모양이 이상하다")
        steps = [*range(0, int(door.max_angle), 3), door.max_angle]
        pt = lambda xy: [round(c) for c in place(Point(xy)).coords[0]]
        doors[door.name] = {
            "hinge": pt(g.door_hinge(door, p)),
            "arc": [pt(g.door_tip(door, p, a)) for a in steps],
            "angles": [round(a, 1) for a in steps],
            "reach": ach,
            "max": door.max_angle,
            "closed": g.coords(place(g.door_at(door, p, 0))),
        }
        top_label = f"{door.max_angle:.0f}°"
        if c_full == PASS:
            outcome, detail = PASS, f"{top_label}까지 끝까지 열림"
        elif c_90 == PASS and c_full == BORDER:
            # 끝까지 열리는지가 측정 오차 안이면 "못 엶"으로 단정하지 않는다 (PR #25 리뷰)
            outcome = BORDER
            detail = f"90°까지는 열리고, 끝까지({top_label}) 여는 것은 측정 오차 {err:.0f}mm 안 — 줄자로 확인"
            flags.add("border")
        elif c_90 == PASS:
            outcome = LIMITED
            detail = f"90°까지는 열리지만 끝까지({top_label})는 못 엶 — 약 {ach}°까지, {nearest_name(full, room, body_obs, body_names)}에 닿음"
            flags.add("limited")
        elif c_90 == BORDER:
            outcome = BORDER
            detail = f"90°까지 여는 것이 측정 오차 {err:.0f}mm 안 — 줄자로 확인"
            flags.add("border")
        else:
            outcome = FAIL
            detail = f"문을 90°도 못 엶 — 약 {ach}°까지, {nearest_name(at90, room, body_obs, body_names)}에 닿음"
            flags.add("use")
        check = {"rule": f"문 열림 — {door.name}", "outcome": outcome}
        if outcome in (LIMITED, FAIL):
            hit, idx = contact(door, p, place, room, body_obs, body_names, ach)
            if hit:
                check["contact"] = hit
            # 바닥에 놓인 가구만 옮기라고 한다 (위 장·벽은 못 옮김)
            if idx is not None and floor_item(items, body_obs[idx]):
                fix = move_fix(full, body, space, body_obs, body_names, body_errs, idx)
                if fix:
                    check["fix"] = fix
                    detail += f" — {fix['move']}을(를) 약 {math.ceil(fix['mm'] / 10)}cm 옮기면 끝까지 열림"
        if door.front_margin > 0:
            detail += f" (도면에 문 열린 값이 없어 문 앞을 {door.front_margin:.0f}mm 더 잡음)"
        check["detail"] = detail
        checks.append(check)

    drawers = {}
    for dr in p.drawers:
        zone_d = place(g.drawer_zone(p, dr.pullout))
        drawers[dr.name] = g.coords(zone_d)
        c, _ = classify_tiers(zone_d, space, body_tiers)
        if c == PASS:
            detail = f"{dr.pullout:.0f}mm 끝까지 빠짐"
        elif c == BORDER:
            detail = f"끝까지 빼는 것이 측정 오차 {err:.0f}mm 안 — 줄자로 확인"
            flags.add("border")
        else:
            detail = f"{dr.pullout:.0f}mm 끝까지 못 뺌 — {nearest_name(zone_d, room, body_obs, body_names)}에 닿음"
            flags.add("use")
        checks.append({"rule": f"서랍 — {dr.name}", "outcome": c, "detail": detail})

    overall = next(label for label, key in OVERALL_ORDER if key == "ok" or key in flags)
    notes = list(p.notes)
    if route:
        notes.append(f"반입은 냉장고를 세워서 옮긴다고 보고 운반 여유 {CARRY_MARGIN:.0f}mm 를 더했음")
    if p.height is None:
        notes.append("제품 높이가 없어 위 여유와 높이 판정을 하지 않았고, 모든 가구가 막는다고 보았음")

    return {
        "overall": overall,
        "checks": checks,
        "geometry": {
            "body": g.coords(body),
            "clearance": g.coords(zone),
            "sweeps": sweeps,
            "doors": doors,
            "drawers": drawers,
        },
        "meta": {
            "model": p.model,
            "measure_error": err,
            "achievable_angles": angles,
            "defaults_used": p.defaults_used,
            "calibration": p.calibration,
            "notes": notes,
            # 판정기가 실제로 쓴 크기(도면과 제품 페이지 중 큰 값). 화면·AR 은 이 값으로 그린다 (PR #49·#50 리뷰)
            "product_size": {"width": p.width, "depth": p.depth_total, "height": p.height,
                             "depth_without_door": p.depth_without_door},
        },
    }
