from __future__ import annotations

from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from . import geometry as g
from .model import normalize

PASS, BORDER, LIMITED, FAIL = "통과", "경계", "제한", "실패"

OVERALL_ORDER = [
    ("안 들어감", "body"),
    ("놓을 수는 있지만 쓸 수 없음", "use"),
    ("경계", "border"),
    ("들어감 — 문 제한", "limited"),
    ("들어감", "ok"),
]


def load_room(raw: dict):
    room = Polygon(raw["walls"])
    if not room.is_valid or room.area <= 0:
        raise ValueError("walls 가 올바른 다각형이 아닙니다")
    obstacles = []
    names = []
    for o in raw.get("obstacles", []):
        x, y, w, h = o["rect"]
        obstacles.append(box(x, y, x + w, y + h))
        names.append(o.get("name", "가구"))
    return room, obstacles, names, float(raw.get("measure_error", 30))


def classify(geom, room, obstacles, err: float) -> str:
    grown_room = room.buffer(-err, join_style="mitre")
    grown_obs = [o.buffer(err, join_style="mitre") for o in obstacles]
    if not g.collides(geom, grown_room, grown_obs):
        return PASS
    shrunk_room = room.buffer(err, join_style="mitre")
    shrunk_obs = [s for s in (o.buffer(-err, join_style="mitre") for o in obstacles) if not s.is_empty]
    if not g.collides(geom, shrunk_room, shrunk_obs):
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


def space_detail(outcome, geom, room, obstacles, names, err, what) -> str:
    if outcome == PASS:
        d = g.clearance_to(geom, room, obstacles)
        return f"{what}이(가) 벽·가구와 겹치지 않음 (가장 가까운 {nearest_name(geom, room, obstacles, names)}까지 {d:.0f}mm)"
    if outcome == BORDER:
        return f"{what}이(가) {nearest_name(geom, room, obstacles, names)}와(과) 측정 오차 {err:.0f}mm 안에서 맞닿음 — 줄자로 확인"
    return f"{what}이(가) {nearest_name(geom, room, obstacles, names)}와(과) 겹침"


def judge(product_raw: dict, room_raw: dict, placement_raw: dict) -> dict:
    p = normalize(product_raw)
    room, obstacles, names, err = load_room(room_raw)
    x = float(placement_raw.get("x", 0))
    y = float(placement_raw.get("y", 0))
    rot = int(placement_raw.get("rotation", 0))

    def place(geom):
        return g.place(geom, x, y, rot)

    checks = []
    flags = set()

    body = place(g.body(p))
    c = classify(body, room, obstacles, err)
    checks.append({"rule": "본체", "outcome": c, "detail": space_detail(c, body, room, obstacles, names, err, "본체")})
    if c == FAIL:
        flags.add("body")
    elif c == BORDER:
        flags.add("border")

    zone = place(g.clearance_zone(p))
    c = classify(zone, room, obstacles, err)
    need = f"뒤 {p.rear:.0f}mm, 옆 {max(p.side, p.side_hinge_extra):.0f}mm"
    checks.append({"rule": "설치 여유", "outcome": c,
                   "detail": space_detail(c, zone, room, obstacles, names, err, f"설치 여유 공간({need})")})
    if c == FAIL:
        flags.add("body")
    elif c == BORDER:
        flags.add("border")

    sweeps = {}
    angles = {}
    for door in p.doors:
        full = place(g.door_sweep(door, p, door.max_angle))
        at90 = place(g.door_sweep(door, p, min(90.0, door.max_angle)))
        sweeps[door.name] = g.coords(full)
        c_full = classify(full, room, obstacles, err)
        c_90 = classify(at90, room, obstacles, err)
        ach = achievable_angle(door, p, place, room, obstacles)
        angles[door.name] = ach
        top = f"{door.max_angle:.0f}°"
        if c_full == PASS:
            outcome, detail = PASS, f"{top}까지 끝까지 열림"
        elif c_90 == PASS:
            outcome = LIMITED
            detail = f"90°까지는 열리지만 끝까지({top})는 못 엶 — 약 {ach}°까지, {nearest_name(full, room, obstacles, names)}에 닿음"
            flags.add("limited")
        elif c_90 == BORDER:
            outcome = BORDER
            detail = f"90°까지 여는 것이 측정 오차 {err:.0f}mm 안 — 줄자로 확인"
            flags.add("border")
        else:
            outcome = FAIL
            detail = f"문을 90°도 못 엶 — 약 {ach}°까지, {nearest_name(at90, room, obstacles, names)}에 닿음"
            flags.add("use")
        checks.append({"rule": f"문 열림 — {door.name}", "outcome": outcome, "detail": detail})

    drawers = {}
    for dr in p.drawers:
        zone_d = place(g.drawer_zone(p, dr.pullout))
        drawers[dr.name] = g.coords(zone_d)
        c = classify(zone_d, room, obstacles, err)
        if c == PASS:
            detail = f"{dr.pullout:.0f}mm 끝까지 빠짐"
        elif c == BORDER:
            detail = f"끝까지 빼는 것이 측정 오차 {err:.0f}mm 안 — 줄자로 확인"
            flags.add("border")
        else:
            detail = f"{dr.pullout:.0f}mm 끝까지 못 뺌 — {nearest_name(zone_d, room, obstacles, names)}에 닿음"
            flags.add("use")
        checks.append({"rule": f"서랍 — {dr.name}", "outcome": c, "detail": detail})

    overall = next(label for label, key in OVERALL_ORDER if key == "ok" or key in flags)

    return {
        "overall": overall,
        "checks": checks,
        "geometry": {
            "body": g.coords(body),
            "clearance": g.coords(zone),
            "sweeps": sweeps,
            "drawers": drawers,
        },
        "meta": {
            "model": p.model,
            "measure_error": err,
            "achievable_angles": angles,
            "defaults_used": p.defaults_used,
            "calibration": p.calibration,
        },
    }
