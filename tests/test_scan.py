import json
import math
import pathlib

import pytest

from arfit.judge import judge, load_room
from arfit.scan import convert, format_room, main

REPO = pathlib.Path(__file__).resolve().parents[1]
EXAMPLE = REPO / "examples" / "samples" / "scan_roomplan_가짜.json"


def _transform(center, ax, y, row_major=False):
    # RoomPlan transform — 열 순서 16개: 폭 방향, 위(y), 깊이 방향, 위치
    (cx, cz), (ux, uz) = center, ax
    cols = [[ux, 0, uz, 0], [0, 1, 0, 0], [-uz, 0, ux, 0], [cx, y, cz, 1]]
    flat = [v for c in cols for v in c]
    return [flat[c * 4 + r] for r in range(4) for c in range(4)] if row_major else flat


def make_scan(width=3.2, depth=2.8, turn_deg=17.0, offset=(-1.1, 0.6), floor_y=-1.3, height=2.4,
              objects=(), row_major=False):
    """답을 아는 가짜 RoomPlan 스캔. 방(0,0)~(width,depth) 를 turn_deg 돌리고 offset 만큼 옮긴다 (단위 m)"""
    t = math.radians(turn_deg)

    def world(x, z):
        return (x * math.cos(t) - z * math.sin(t) + offset[0], x * math.sin(t) + z * math.cos(t) + offset[1])

    def along(dx, dz):
        return (dx * math.cos(t) - dz * math.sin(t), dx * math.sin(t) + dz * math.cos(t))

    corners = [(0, 0), (width, 0), (width, depth), (0, depth)]
    walls = []
    for a, b in zip(corners, corners[1:] + corners[:1]):
        length = math.dist(a, b)
        d = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
        mid = world((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        walls.append({"category": {"wall": {}}, "dimensions": [length, height, 0.0],
                      "transform": _transform(mid, along(*d), floor_y + height / 2, row_major)})
    objs = []
    for kind, (x, z, w, d), (bottom, top) in objects:
        objs.append({"category": {kind: {}}, "dimensions": [w, top - bottom, d],
                     "transform": _transform(world(x + w / 2, z + d / 2), along(1, 0), floor_y + (bottom + top) / 2, row_major)})
    return {"walls": walls, "objects": objs, "doors": [], "windows": []}


KITCHEN = [
    ("table", (1.5, 1.25, 0.9, 0.8), (0, 0.74)),
    ("storage", (0.9, 0.0, 1.2, 0.4), (1.5, 2.3)),       # 상부장
    ("refrigerator", (0.1, 0.05, 0.9, 0.9), (0, 1.8)),
]


def test_비스듬히_찍힌_방도_반듯한_사각형과_가구로_바뀐다():
    room, notes = convert(make_scan(objects=KITCHEN))
    assert room["walls"] == [[0, 0], [3200, 0], [3200, 2800], [0, 2800]]
    assert room["obstacles"] == [
        {"name": "식탁", "rect": [1500, 1250, 900, 800], "height": 740},
        {"name": "수납장", "rect": [900, 0, 1200, 400], "bottom": 1500, "height": 2300},
    ]
    assert room["ceiling"] == 2400 and room["measure_error"] == 30
    assert any("17.0°" in n for n in notes)
    assert any("냉장고" in n for n in notes)


@pytest.mark.parametrize("turn", [0.0, -30.0, 44.0, 200.0])
def test_어느_방향으로_찍어도_같은_크기(turn):
    room, _ = convert(make_scan(turn_deg=turn, objects=KITCHEN[:1]))
    w = room["walls"]
    size = sorted([max(p[0] for p in w), max(p[1] for p in w)])
    assert size == [2800, 3200]
    rect = room["obstacles"][0]["rect"]
    assert sorted(rect[2:]) == [800, 900]


def test_transform_이_행_순서로_와도_읽는다():
    assert convert(make_scan(objects=KITCHEN, row_major=True))[0] == convert(make_scan(objects=KITCHEN))[0]


def test_transform_이_4x4_중첩_목록이어도_읽는다():
    scan = make_scan(objects=KITCHEN)
    for item in scan["walls"] + scan["objects"]:
        m = item["transform"]
        item["transform"] = [m[i:i + 4] for i in range(0, 16, 4)]
    assert convert(scan)[0] == convert(make_scan(objects=KITCHEN))[0]


def test_냉장고를_남기라고_하면_가구로_넣는다():
    room, _ = convert(make_scan(objects=KITCHEN), keep_fridge=True)
    assert room["obstacles"][-1] == {"name": "냉장고", "rect": [100, 50, 900, 900], "height": 1800}


def test_같은_종류가_여럿이면_번호를_붙인다():
    objs = [("chair", (0.2, 2.0, 0.4, 0.4), (0, 0.9)), ("chair", (0.8, 2.0, 0.4, 0.4), (0, 0.9))]
    names = [o["name"] for o in convert(make_scan(objects=objs))[0]["obstacles"]]
    assert names == ["의자", "의자 2"]


def test_판정기가_그대로_읽는다():
    room, _ = convert(make_scan(objects=KITCHEN))
    load_room(room)
    product = json.loads((REPO / "examples" / "samples" / "product_rm70f90.json").read_text(encoding="utf-8"))
    assert judge(product, room, {"x": 1000, "y": 100, "rotation": 0})["overall"]


def test_사각형이_아닌_방은_다각형으로_두고_알린다():
    scan = make_scan()
    # L자 방: 벽 6개
    pts = [(0, 0), (3.2, 0), (3.2, 1.5), (2.0, 1.5), (2.0, 2.8), (0, 2.8)]
    walls = []
    for a, b in zip(pts, pts[1:] + pts[:1]):
        length = math.dist(a, b)
        walls.append({"category": {"wall": {}}, "dimensions": [length, 2.4, 0],
                      "transform": _transform(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2),
                                              ((b[0] - a[0]) / length, (b[1] - a[1]) / length), 0)})
    scan["walls"] = walls
    room, notes = convert(scan)
    assert room["walls"] == [[0, 0], [3200, 0], [3200, 1500], [2000, 1500], [2000, 2800], [0, 2800]]
    assert any("사각형이 아닙니다" in n for n in notes)
    load_room(room)


def test_벽이_셋보다_적으면_거절():
    scan = make_scan()
    scan["walls"] = scan["walls"][:2]
    with pytest.raises(ValueError, match="벽이 2개"):
        convert(scan)


def test_예시_파일을_명령줄로_바꾼다(tmp_path, capsys):
    out = tmp_path / "room.json"
    main([str(EXAMPLE), "-o", str(out)])
    assert "방 3200 × 2800mm, 가구 2개, 천장 2400mm" in capsys.readouterr().out
    room = json.loads(out.read_text(encoding="utf-8"))
    assert room == convert(json.loads(EXAMPLE.read_text(encoding="utf-8")))[0]
    assert out.read_text(encoding="utf-8") == format_room(room)
