"""아이폰 LiDAR 스캔(애플 RoomPlan 의 CapturedRoom JSON) → room.json (#10).

    python -m arfit.scan 스캔.json -o room.json [--error 30] [--keep-fridge]

RoomPlan 은 벽·바닥·가구를 상자 하나씩으로 준다: dimensions [폭, 높이, 깊이](m) 와 transform(4×4, 열 순서, 위치·방향).
좌표는 m, y 가 위. 위에서 본 평면으로 눕혀 x → x, z → y 로 쓰고 mm 로 바꾼다.

- Room Scanner 같은 앱은 CapturedRoom JSON 을 roomData 칸에 base64 로 감싸 내보낸다 → 먼저 푼다
- 방 모양은 바닥(floors[0].polygonCorners)으로 만든다. 벽은 조각나거나 붙박이장 앞에 안쪽 벽이 잡히기도 해서다.
  바닥이 없을 때만 벽을 끝끼리 이어 만들고, 이어지지 않거나 모양이 이상하면 거절한다
- 둘레가 아닌 안쪽 벽은 얇은 장애물로 넣는다 (버리면 그 자리가 빈 곳이 된다)
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import pathlib
import sys

from shapely.geometry import LineString, Point, Polygon

# RoomPlan 가구 종류 → 이름
NAMES = {
    "table": "식탁", "storage": "수납장", "refrigerator": "냉장고", "stove": "가스레인지", "sink": "싱크대",
    "dishwasher": "식기세척기", "oven": "오븐", "washerDryer": "세탁기", "sofa": "소파", "chair": "의자",
    "bed": "침대", "television": "TV", "fireplace": "벽난로", "bathtub": "욕조", "toilet": "변기", "stairs": "계단",
}
FLOOR_MM = 50            # 이보다 낮게 떠 있으면 바닥에 놓인 것으로 본다
GAP_WARN_M = 0.3         # 이웃한 벽 끝이 이만큼 넘게 떨어져 있으면 알린다
GAP_REJECT_M = 0.6       # 이만큼 넘게 떨어져 있으면 벽만으로는 방을 만들지 않는다
AXIS_TOL_DEG = 2.0       # 벽이 축과 이만큼 안으로 맞으면 사각형으로 반듯하게 편다
STRAIGHT_MM = 20         # 앞뒤 모서리를 잇는 선에서 이만큼 안이면 한 줄 위의 점으로 보고 합친다
ON_EDGE_M = 0.15         # 벽 양 끝이 방 둘레에서 이만큼 안이면 둘레 벽
OBJ_SNAP_DEG = 5.0       # 가구가 벽과 이만큼 안으로 틀어져 있으면 반듯하게 편다
THIN_WALL_MM = 50        # 안쪽 벽을 장애물로 넣을 때 두께
MIN_AREA_M2 = 1.0
DOOR_SINGLE_M = 1.0      # 이보다 넓은 문은 두 짝으로 본다 (문 여는 자리 깊이 = 폭의 절반)


def _kind(category) -> str:
    # Swift enum 은 {"table": {}} 처럼, 문자열로 오는 앱도 있다
    if isinstance(category, dict):
        return next(iter(category), "")
    return str(category or "")


def _matrix(raw) -> list[float]:
    """transform → 열 순서 16개. [[열]×4] 로 와도 받는다"""
    m = [float(v) for col in raw for v in col] if raw and isinstance(raw[0], list) else [float(v) for v in raw]
    if len(m) != 16:
        raise ValueError(f"transform 이 4×4 가 아닙니다 ({len(m)}개)")
    # 열 순서라면 m[3], m[7], m[11] 은 0 이고 위치는 m[12..14]. 반대로 보이면 행 순서로 보고 뒤집는다
    if abs(m[3]) + abs(m[7]) + abs(m[11]) > 1e-6 and abs(m[12]) + abs(m[13]) + abs(m[14]) < 1e-9:
        m = [m[r * 4 + c] for c in range(4) for r in range(4)]
    return m


def _unit(x, z):
    n = math.hypot(x, z)
    return (1.0, 0.0) if n < 1e-9 else (x / n, z / n)


def _rotate(p, angle):
    c, s = math.cos(angle), math.sin(angle)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)


def _fold(deg: float) -> float:
    """각도를 90° 주기로 접어 -45° ~ 45° 로"""
    return (deg + 45) % 90 - 45


class Box:
    """RoomPlan 의 벽·바닥·가구 하나 — 위에서 본 평면(x, z)과 높이(y)"""

    def __init__(self, raw: dict):
        self.m = m = _matrix(raw["transform"])
        self.w, self.h, self.d = (float(v) for v in raw["dimensions"])
        self.center = (m[12], m[14])
        self.y = m[13]
        self.ax = _unit(m[0], m[2])      # 폭 방향
        self.az = _unit(m[8], m[10])     # 깊이 방향
        self.kind = _kind(raw.get("category"))
        self.corners_local = raw.get("polygonCorners") or []

    def world(self, p):
        """상자 자신의 좌표 (x, y, z) → 평면 (x, z)"""
        x, y, z = (list(p) + [0, 0, 0])[:3]
        m = self.m
        return (m[0] * x + m[4] * y + m[8] * z + m[12], m[2] * x + m[6] * y + m[10] * z + m[14])

    def segment(self):
        (cx, cz), (ux, uz), r = self.center, self.ax, self.w / 2
        return (cx - ux * r, cz - uz * r), (cx + ux * r, cz + uz * r)


def unwrap(raw: dict) -> tuple[dict, list[str]]:
    """앱 포장을 벗긴다. Room Scanner 는 CapturedRoom JSON 을 roomData 에 base64 로 넣는다"""
    if isinstance(raw.get("roomData"), str):
        try:
            return json.loads(base64.b64decode(raw["roomData"])), ["앱 포장(roomData)을 풀었습니다"]
        except (ValueError, UnicodeDecodeError) as e:
            raise ValueError(f"roomData 를 풀지 못했습니다: {e}") from e
    return raw, []


def _dominant_angle(edges) -> float:
    """(방향 각도, 길이) 목록 → 90° 주기로 본 길이 가중 평균. 이만큼 돌리면 축에 맞는다"""
    s = sum(w * math.sin(4 * a) for a, w in edges)
    c = sum(w * math.cos(4 * a) for a, w in edges)
    return math.atan2(s, c) / 4


def _chain(segments, notes):
    """벽 선분을 끝끼리 이어 한 바퀴로 늘어놓는다. 너무 떨어진 곳이 있으면 거절"""
    rest = list(segments[1:])
    loop = [segments[0]]
    gaps = []
    while rest:
        end = loop[-1][1]
        i, flip, gap = min(((i, f, math.dist(end, s[1] if f else s[0])) for i, s in enumerate(rest) for f in (False, True)),
                           key=lambda t: t[2])
        s = rest.pop(i)
        loop.append((s[1], s[0]) if flip else s)
        gaps.append(gap)
    gaps.append(math.dist(loop[-1][1], loop[0][0]))      # 마지막 벽 끝 ↔ 첫 벽 시작 (방이 닫히는 곳)
    worst = max(gaps)
    if worst > GAP_REJECT_M:
        raise ValueError(f"벽이 {worst * 1000:.0f}mm 떨어진 곳이 있어 방이 닫히지 않습니다 "
                         "(벽이 빠졌거나 안쪽 벽이 섞임). 바닥(floors)이 있는 스캔으로 다시 내보내 주세요")
    if worst > GAP_WARN_M:
        notes.append(f"벽 사이가 {worst * 1000:.0f}mm 떨어진 곳이 있어 이어 붙였습니다 (문·통로일 수 있음)")
    return loop


def _corner(a, b):
    """두 벽 선분을 늘인 선이 만나는 점 — 거의 평행하면 두 끝의 가운데"""
    (p1, p2), (q1, q2) = a, b
    d1 = (p2[0] - p1[0], p2[1] - p1[1])
    d2 = (q2[0] - q1[0], q2[1] - q1[1])
    cross = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(cross) < 1e-9 * (math.hypot(*d1) * math.hypot(*d2) or 1):
        return ((p2[0] + q1[0]) / 2, (p2[1] + q1[1]) / 2)
    t = ((q1[0] - p1[0]) * d2[1] - (q1[1] - p1[1]) * d2[0]) / cross
    return (p1[0] + d1[0] * t, p1[1] + d1[1] * t)


def _drop_straight(poly):
    """한 줄 위에 있는 점(앞뒤 모서리를 잇는 선에 거의 붙은 점)을 뺀다 — 한 벽이 두 조각으로 와도 모서리 하나로"""
    pts = list(poly)
    changed = True
    while changed and len(pts) > 3:
        changed = False
        for i in range(len(pts)):
            a, p, b = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
            near = math.dist(a, p) if math.dist(a, b) < 1e-9 else LineString([a, b]).distance(Point(p))
            if near * 1000 < STRAIGHT_MM:
                del pts[i]
                changed = True
                break
    return pts


def _square_up(poly, notes):
    """네 모서리이고 벽이 축에 맞으면 반듯한 사각형으로 (방 입력 화면은 사각형 방만 연다)"""
    if len(poly) != 4:
        notes.append(f"방 모서리가 {len(poly)}개라 사각형이 아닙니다 — 판정은 되지만 방 입력 화면에서는 열 수 없습니다")
        return poly
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if abs(_fold(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))) > AXIS_TOL_DEG:
            notes.append("벽이 직각이 아닌 곳이 있어 사각형으로 펴지 않았습니다 — 방 입력 화면에서는 열 수 없습니다")
            return poly
    xs = sorted(p[0] for p in poly)
    ys = sorted(p[1] for p in poly)
    x0, x1 = (xs[0] + xs[1]) / 2, (xs[2] + xs[3]) / 2
    y0, y1 = (ys[0] + ys[1]) / 2, (ys[2] + ys[3]) / 2
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _check_outline(poly):
    shape = Polygon(poly)
    if not shape.is_valid:
        raise ValueError("방 모양이 스스로 겹칩니다 — 스캔을 다시 확인해 주세요")
    if shape.area < MIN_AREA_M2:
        raise ValueError(f"방 넓이가 {shape.area:.2f}㎡ 뿐입니다 — 스캔을 다시 확인해 주세요")


def _outline(scan, walls, notes):
    """평면에서 본 방 모양(아직 돌리기 전, m)과, 방향을 맞출 때 쓸 변 목록"""
    floors = [Box(f) for f in scan.get("floors") or [] if f.get("polygonCorners")]
    if floors:
        floor = max(floors, key=lambda f: f.w * f.d)
        poly = [floor.world(c) for c in floor.corners_local]
        if len(poly) >= 3:
            notes.append("방 모양은 바닥(floors)에서 만들었습니다")
            edges = [(math.atan2(b[1] - a[1], b[0] - a[0]), math.dist(a, b)) for a, b in zip(poly, poly[1:] + poly[:1])]
            return poly, edges, True
    if len(walls) < 3:
        raise ValueError(f"벽이 {len(walls)}개뿐이고 바닥(floors)도 없어 방을 만들 수 없습니다")
    edges = [(math.atan2(w.ax[1], w.ax[0]), w.w) for w in walls]
    return walls, edges, False


def convert(scan: dict, measure_error: float = 30, keep_fridge: bool = False) -> tuple[dict, list[str]]:
    """RoomPlan JSON (앱 포장째도 됨) → (room.json, 알릴 말)"""
    scan, notes = unwrap(scan)
    walls = [Box(w) for w in scan.get("walls", [])]
    outline, edges, from_floor = _outline(scan, walls, notes)

    turn = -_dominant_angle(edges)
    if abs(math.degrees(turn)) > 0.5:
        notes.append(f"벽이 가로·세로에 맞도록 평면을 {math.degrees(turn):.1f}° 돌렸습니다")
    if from_floor:
        poly = [_rotate(p, turn) for p in outline]
    else:
        loop = _chain([tuple(_rotate(p, turn) for p in w.segment()) for w in walls], notes)
        # 모서리 i = 벽 i 가 시작하는 점 (앞 벽과 만나는 곳)
        poly = [_corner(loop[i - 1], loop[i]) for i in range(len(loop))]
    poly = _square_up(_drop_straight(poly), notes)
    _check_outline(poly)

    # 높이는 바닥에서부터 잰다. RoomPlan 의 y = 0 은 바닥이 아니라 스캔을 시작한 폰 높이 근처다
    if walls:
        floor_y = min(w.y - w.h / 2 for w in walls)
        ceiling = max(w.y + w.h / 2 for w in walls) - floor_y
    else:
        floor_y, ceiling = min(Box(f).y for f in scan["floors"]), None
    ox, oy = min(p[0] for p in poly), min(p[1] for p in poly)
    border = Polygon(poly).exterior

    def mm(v):
        return round(v * 1000)

    obstacles, seen = [], {}

    bx0, by0, bx1, by1 = Polygon(poly).bounds

    def add(name, x0, y0, x1, y1, bottom, top):
        # 벽에 붙은 가구가 스캔 오차로 벽 밖으로 몇 mm 나가는 것은 방 안으로 자른다
        x0, y0, x1, y1 = max(x0, bx0), max(y0, by0), min(x1, bx1), min(y1, by1)
        if x1 <= x0 or y1 <= y0:
            notes.append(f"{name}이(가) 방 밖에 있어 뺐습니다")
            return
        seen[name] = seen.get(name, 0) + 1
        # 양 끝을 반올림한 뒤 빼서 폭을 낸다 — 따로 반올림하면 x + 폭 이 방 끝을 1mm 넘을 수 있다
        left, top_, right, bottom_ = mm(x0 - ox), mm(y0 - oy), mm(x1 - ox), mm(y1 - oy)
        item = {"name": name if seen[name] == 1 else f"{name} {seen[name]}",
                "rect": [left, top_, right - left, bottom_ - top_]}
        if mm(bottom - floor_y) >= FLOOR_MM:
            item["bottom"] = mm(bottom - floor_y)
        item["height"] = mm(top - floor_y)
        obstacles.append(item)

    # 둘레가 아닌 벽(붙박이장 앞 등)은 얇은 장애물로 — 버리면 그 자리가 빈 곳이 된다
    if from_floor:
        for w in walls:
            a, b = (_rotate(p, turn) for p in w.segment())
            if border.distance(Point(a)) <= ON_EDGE_M and border.distance(Point(b)) <= ON_EDGE_M:
                continue
            half = THIN_WALL_MM / 2000
            add("안쪽 벽", min(a[0], b[0]) - half, min(a[1], b[1]) - half, max(a[0], b[0]) + half, max(a[1], b[1]) + half,
                w.y - w.h / 2, w.y + w.h / 2)
            notes.append(f"방 둘레가 아닌 벽({w.w * 1000:.0f}mm)을 두께 {THIN_WALL_MM}mm 장애물로 넣었습니다 (붙박이장 앞 등)")

    # 문 앞은 막으면 안 되는 자리 — room.json 에 아직 칸이 없어서(#4 keep_clear 제안) 그동안 장애물로 넣는다.
    # RoomPlan 은 문이 어느 쪽으로 몇 짝 열리는지 안 준다: 넓은 쪽(방 쪽)으로, 한 짝이면 문 폭, 1m 넘으면 두 짝으로 보고 폭의 절반
    room_shape = Polygon(poly)
    for door in [Box(d) for d in scan.get("doors") or []]:
        a, b = (_rotate(p, turn) for p in door.segment())
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        n = _unit(-(b[1] - a[1]), b[0] - a[0])          # 문 면에 수직인 방향
        want = door.w if door.w <= DOOR_SINGLE_M else door.w / 2

        def free(sign):
            # 문 가운데에서 그쪽으로 방 둘레까지 얼마나 비어 있나
            far = (mid[0] + sign * n[0] * 10, mid[1] + sign * n[1] * 10)
            hit = LineString([mid, far]).intersection(room_shape)
            return 0.0 if hit.is_empty else hit.length

        sign = 1 if free(1) >= free(-1) else -1
        depth = min(want, free(sign))
        if depth <= 0:
            continue
        far_a = (a[0] + sign * n[0] * depth, a[1] + sign * n[1] * depth)
        far_b = (b[0] + sign * n[0] * depth, b[1] + sign * n[1] * depth)
        xs, ys = [a[0], b[0], far_a[0], far_b[0]], [a[1], b[1], far_a[1], far_b[1]]
        add("문 여는 자리", min(xs), min(ys), max(xs), max(ys), door.y - door.h / 2, door.y + door.h / 2)
    if scan.get("doors"):
        notes.append(f"문 {len(scan['doors'])}개 앞을 '문 여는 자리' 장애물로 막았습니다 — 열리는 쪽·짝 수를 몰라 넓은 쪽으로, "
                     "한 짝이면 문 폭, 1m 넘으면 폭의 절반 깊이로 잡았습니다")

    objects = [Box(o) for o in scan.get("objects", [])]
    fridges = [o for o in objects if o.kind == "refrigerator"]
    if len(fridges) == 1 and not keep_fridge:
        objects.remove(fridges[0])
        notes.append("냉장고로 잡힌 물체 하나를 가구에서 뺐습니다 (냉장고를 놓을 자리라서). 넣으려면 --keep-fridge")
    elif len(fridges) > 1 and not keep_fridge:
        notes.append(f"냉장고로 잡힌 물체가 {len(fridges)}개라 모두 가구로 두었습니다 (김치냉장고 등). "
                     "냉장고를 놓을 자리에 있는 것은 방 입력 화면에서 지워 주세요")

    tilted = []
    for o in objects:
        (cx, cz) = _rotate(o.center, turn)
        off = _fold(math.degrees(math.atan2(*reversed(_rotate(o.ax, turn)))))
        if abs(off) <= OBJ_SNAP_DEG:
            # 조금 틀어진 것은 반듯하게 편다 — 감싸는 사각형은 3° 만 틀어져도 100mm 넘게 커진다
            along_x = abs(_rotate(o.ax, turn)[0]) >= abs(_rotate(o.ax, turn)[1])
            hw, hd = (o.w / 2, o.d / 2) if along_x else (o.d / 2, o.w / 2)
            x0, y0, x1, y1 = cx - hw, cz - hd, cx + hw, cz + hd
        else:
            pts = [_rotate((o.center[0] + o.ax[0] * a * o.w / 2 + o.az[0] * b * o.d / 2,
                            o.center[1] + o.ax[1] * a * o.w / 2 + o.az[1] * b * o.d / 2), turn)
                   for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
            x1, y1 = max(p[0] for p in pts), max(p[1] for p in pts)
            tilted.append(f"{NAMES.get(o.kind, o.kind)} {abs(off):.0f}°")
        add(NAMES.get(o.kind, o.kind or "가구"), x0, y0, x1, y1, o.y - o.h / 2, o.y + o.h / 2)
        if min(o.w, o.d) * 1000 < THIN_WALL_MM:
            # 붙박이장 문짝이 얇은 수납장으로 잡히곤 한다. 빼지 않는다 — 문짝 앞에 가전을 놓지 않도록
            notes.append(f"깊이가 {min(o.w, o.d) * 1000:.0f}mm 뿐인 {NAMES.get(o.kind, o.kind)}은(는) 장 문짝으로 보고 장애물로 두었습니다")
    if tilted:
        notes.append(f"벽과 많이 틀어진 가구는 감싸는 사각형으로 넣었습니다 — 실제보다 큽니다: {', '.join(tilted)}")
    for key, label in (("windows", "창문"), ("openings", "뚫린 곳")):
        if scan.get(key):
            notes.append(f"{label} {len(scan[key])}개는 아직 room.json 에 넣지 않았습니다")

    room = {"walls": [[mm(x - ox), mm(y - oy)] for x, y in poly], "obstacles": obstacles}
    if ceiling is not None:
        room["ceiling"] = mm(ceiling)
    room["measure_error"] = measure_error
    room["source"] = "LiDAR 스캔 (RoomPlan)"
    return room, notes


def format_room(room: dict) -> str:
    """examples/samples/room_kitchen.json 처럼 — 좌표 목록은 한 줄, 가구는 한 줄에 하나"""
    one = lambda v: json.dumps(v, ensure_ascii=False, separators=(", ", ": "))  # noqa: E731
    lines = [f'  "walls": {one(room["walls"])}']
    lines.append('  "obstacles": [\n' + ",\n".join("    " + one(o) for o in room["obstacles"]) + "\n  ]"
                 if room["obstacles"] else '  "obstacles": []')
    lines += [f'  "{k}": {one(room[k])}' for k in ("ceiling", "measure_error", "source") if k in room]
    return "{\n" + ",\n".join(lines) + "\n}\n"


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m arfit.scan", description="RoomPlan 스캔 JSON 을 room.json 으로 바꾼다")
    ap.add_argument("scan", help="RoomPlan 이 내보낸 CapturedRoom JSON (Room Scanner 앱 파일 그대로도 됨)")
    ap.add_argument("-o", "--out", help="저장할 room.json (없으면 화면에 출력)")
    ap.add_argument("--error", type=float, default=30, help="measure_error mm (기본 30, #3 줄자 비교로 정함)")
    ap.add_argument("--keep-fridge", action="store_true", help="냉장고로 잡힌 물체도 가구로 넣는다")
    a = ap.parse_args(argv)

    room, notes = convert(json.loads(pathlib.Path(a.scan).read_text(encoding="utf-8")), a.error, a.keep_fridge)
    text = format_room(room)
    if a.out:
        pathlib.Path(a.out).write_text(text, encoding="utf-8")
        w = room["walls"]
        print(f"{a.out} 저장 — 방 {max(p[0] for p in w)} × {max(p[1] for p in w)}mm, 가구 {len(room['obstacles'])}개, "
              f"천장 {room.get('ceiling', '모름')}mm")
    else:
        print(text, end="")
    for n in notes:
        print(f"  ⓘ {n}", file=sys.stderr if not a.out else sys.stdout)


if __name__ == "__main__":
    main()
