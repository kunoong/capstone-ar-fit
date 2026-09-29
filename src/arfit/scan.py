"""아이폰 LiDAR 스캔(애플 RoomPlan 의 CapturedRoom JSON) → room.json (#10).

    python -m arfit.scan 스캔.json -o room.json [--error 30] [--keep-fridge]

RoomPlan 은 벽·가구를 상자 하나씩으로 준다: dimensions [폭, 높이, 깊이](m) 와 transform(4×4, 위치·방향).
좌표는 m, y 가 위. 위에서 본 평면으로 눕혀 x → x, z → y 로 쓰고 mm 로 바꾼다.

⚠ 실제 스캔 파일(#3)로 아직 확인하지 않았다. 확인 전인 가정:
- transform 은 열(column) 순서로 16개 — 행 순서로 온 것 같으면 뒤집어 읽는다
- 벽 상자의 폭 방향이 transform 의 첫 열, 가구 상자의 깊이 방향이 세 번째 열
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys

# RoomPlan 가구 종류 → 이름
NAMES = {
    "table": "식탁", "storage": "수납장", "refrigerator": "냉장고", "stove": "가스레인지", "sink": "싱크대",
    "dishwasher": "식기세척기", "oven": "오븐", "washerDryer": "세탁기", "sofa": "소파", "chair": "의자",
    "bed": "침대", "television": "TV", "fireplace": "벽난로", "bathtub": "욕조", "toilet": "변기", "stairs": "계단",
}
FLOOR_MM = 50          # 이보다 낮게 떠 있으면 바닥에 놓인 것으로 본다
GAP_WARN_M = 0.3       # 이웃한 벽 끝이 이만큼 넘게 떨어져 있으면 알린다
AXIS_TOL_DEG = 2.0     # 벽이 축과 이만큼 안으로 맞으면 사각형으로 반듯하게 편다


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


class Box:
    """RoomPlan 의 벽·가구 하나 — 위에서 본 평면(x, z)과 높이(y)"""

    def __init__(self, raw: dict):
        m = _matrix(raw["transform"])
        self.w, self.h, self.d = (float(v) for v in raw["dimensions"])
        self.center = (m[12], m[14])
        self.y = m[13]
        self.ax = _unit(m[0], m[2])      # 폭 방향
        self.az = _unit(m[8], m[10])     # 깊이 방향
        self.kind = _kind(raw.get("category"))

    def segment(self):
        (cx, cz), (ux, uz), r = self.center, self.ax, self.w / 2
        return (cx - ux * r, cz - uz * r), (cx + ux * r, cz + uz * r)

    def corners(self):
        (cx, cz), (ux, uz), (vx, vz) = self.center, self.ax, self.az
        return [(cx + ux * a * self.w / 2 + vx * b * self.d / 2, cz + uz * a * self.w / 2 + vz * b * self.d / 2)
                for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _unit(x, z):
    n = math.hypot(x, z)
    return (1.0, 0.0) if n < 1e-9 else (x / n, z / n)


def _rotate(p, angle):
    c, s = math.cos(angle), math.sin(angle)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)


def _dominant_angle(walls: list[Box]) -> float:
    # 벽 방향을 90° 주기로 보고 길이로 가중 평균 — 이만큼 돌리면 벽이 축에 맞는다
    s = sum(w.w * math.sin(4 * math.atan2(w.ax[1], w.ax[0])) for w in walls)
    c = sum(w.w * math.cos(4 * math.atan2(w.ax[1], w.ax[0])) for w in walls)
    return math.atan2(s, c) / 4


def _chain(segments, notes):
    """벽 선분을 끝끼리 이어 한 바퀴로 늘어놓는다"""
    rest = list(segments[1:])
    loop = [segments[0]]
    while rest:
        end = loop[-1][1]
        i, flip, gap = min(((i, f, math.dist(end, s[1] if f else s[0])) for i, s in enumerate(rest) for f in (False, True)),
                           key=lambda t: t[2])
        s = rest.pop(i)
        loop.append((s[1], s[0]) if flip else s)
        if gap > GAP_WARN_M:
            notes.append(f"벽 사이가 {gap * 1000:.0f}mm 떨어진 곳이 있어 이어 붙였습니다 (문·통로일 수 있음)")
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


def _square_up(poly, notes):
    """네 모서리이고 벽이 축에 맞으면 반듯한 사각형으로 (방 입력 화면은 사각형 방만 연다)"""
    if len(poly) != 4:
        notes.append(f"방 모서리가 {len(poly)}개라 사각형이 아닙니다 — 판정은 되지만 방 입력 화면에서는 열 수 없습니다")
        return poly
    for a, b in zip(poly, poly[1:] + poly[:1]):
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 90
        if min(ang, 90 - ang) > AXIS_TOL_DEG:
            notes.append("벽이 직각이 아닌 곳이 있어 사각형으로 펴지 않았습니다 — 방 입력 화면에서는 열 수 없습니다")
            return poly
    xs = sorted(p[0] for p in poly)
    ys = sorted(p[1] for p in poly)
    x0, x1 = (xs[0] + xs[1]) / 2, (xs[2] + xs[3]) / 2
    y0, y1 = (ys[0] + ys[1]) / 2, (ys[2] + ys[3]) / 2
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def convert(scan: dict, measure_error: float = 30, keep_fridge: bool = False) -> tuple[dict, list[str]]:
    """RoomPlan JSON → (room.json, 알릴 말)"""
    notes: list[str] = []
    walls = [Box(w) for w in scan.get("walls", [])]
    if len(walls) < 3:
        raise ValueError(f"벽이 {len(walls)}개뿐이라 방을 만들 수 없습니다 (RoomPlan JSON 의 walls)")

    turn = -_dominant_angle(walls)
    if abs(math.degrees(turn)) > 0.5:
        notes.append(f"벽이 가로·세로에 맞도록 평면을 {math.degrees(turn):.1f}° 돌렸습니다")
    loop = _chain([tuple(_rotate(p, turn) for p in w.segment()) for w in walls], notes)
    # 모서리 i = 벽 i 가 시작하는 점 (앞 벽과 만나는 곳)
    poly = _square_up([_corner(loop[i - 1], loop[i]) for i in range(len(loop))], notes)

    floor = min(w.y - w.h / 2 for w in walls)
    ceiling = max(w.y + w.h / 2 for w in walls) - floor
    ox, oy = min(p[0] for p in poly), min(p[1] for p in poly)

    def mm(v):
        return round(v * 1000)

    obstacles, seen = [], {}
    for raw in scan.get("objects", []):
        o = Box(raw)
        if o.kind == "refrigerator" and not keep_fridge:
            notes.append("냉장고로 잡힌 물체 하나를 가구에서 뺐습니다 (냉장고를 놓을 자리라서). 넣으려면 --keep-fridge")
            continue
        pts = [_rotate(p, turn) for p in o.corners()]
        x0, y0 = min(p[0] for p in pts) - ox, min(p[1] for p in pts) - oy
        x1, y1 = max(p[0] for p in pts) - ox, max(p[1] for p in pts) - oy
        name = NAMES.get(o.kind, o.kind or "가구")
        seen[name] = seen.get(name, 0) + 1
        item = {"name": name if seen[name] == 1 else f"{name} {seen[name]}",
                "rect": [mm(x0), mm(y0), mm(x1 - x0), mm(y1 - y0)]}
        bottom, top = mm(o.y - o.h / 2 - floor), mm(o.y + o.h / 2 - floor)
        if bottom >= FLOOR_MM:
            item["bottom"] = bottom
        item["height"] = top
        obstacles.append(item)
    for key, label in (("doors", "문"), ("windows", "창문"), ("openings", "뚫린 곳")):
        if scan.get(key):
            notes.append(f"{label} {len(scan[key])}개는 아직 room.json 에 넣지 않았습니다")

    room = {
        "walls": [[mm(x - ox), mm(y - oy)] for x, y in poly],
        "obstacles": obstacles,
        "ceiling": mm(ceiling),
        "measure_error": measure_error,
        "source": "LiDAR 스캔 (RoomPlan)",
    }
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
    ap.add_argument("scan", help="RoomPlan 이 내보낸 CapturedRoom JSON")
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
              f"천장 {room['ceiling']}mm")
    else:
        print(text, end="")
    for n in notes:
        print(f"  ⓘ {n}", file=sys.stderr if not a.out else sys.stdout)


if __name__ == "__main__":
    main()
