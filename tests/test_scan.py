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


def make_real_like(turn_deg=1.4, offset=(0.4, -0.7), floor_y=-1.3, height=2.33, objects=(), wrap=True):
    """실제 스캔(#3, Room Scanner 앱)과 같은 모양의 가짜 — 숫자는 다르다.
    3.2 × 3.0m 방, 위쪽 벽이 두 조각, 붙박이장 앞 안쪽 벽, 모서리 5개짜리 바닥(하나는 변 위의 점), roomData 포장"""
    t = math.radians(turn_deg)

    def world(x, z):
        return (x * math.cos(t) - z * math.sin(t) + offset[0], x * math.sin(t) + z * math.cos(t) + offset[1])

    def along(dx, dz):
        return (dx * math.cos(t) - dz * math.sin(t), dx * math.sin(t) + dz * math.cos(t))

    def wall(a, b):
        length = math.dist(a, b)
        d = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
        return {"category": {"wall": {}}, "dimensions": [length, height, 0], "polygonCorners": [],
                "transform": _transform(world((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), along(*d), floor_y + height / 2)}

    walls = [wall((0, 0), (2.6, 0)), wall((2.6, 0), (3.2, 0)),          # 위쪽 벽 두 조각
             wall((3.2, 0), (3.2, 3.0)), wall((3.2, 3.0), (0, 3.0)), wall((0, 3.0), (0, 0)),
             wall((0.6, 1.5), (0.6, 3.0))]                                # 붙박이장 앞 안쪽 벽
    # 바닥: 자기 좌표 (x, y, 0) — x 는 평면 x, y 는 평면 -z, 가운데가 원점 (실제 파일과 같은 방향)
    cx, cz = 1.6, 1.5
    corners = [(0, 0), (0, 3.0), (3.2, 3.0), (3.2, 0), (1.0, 0)]          # (1.0, 0) 은 위쪽 변 위의 점
    (fx, fz), (ux, uz), (vx, vz) = world(cx, cz), along(1, 0), along(0, -1)
    floor = {"category": {"floor": {}}, "dimensions": [3.2, 3.0, 0],
             "polygonCorners": [[x - cx, -(z - cz), 0] for x, z in corners],
             "transform": [ux, 0, uz, 0, vx, 0, vz, 0, 0, 1, 0, 0, fx, floor_y, fz, 1]}
    objs = []
    for kind, (x, z, w, d), (bottom, top), *tilt in objects:
        a = along(1, 0) if not tilt else along(math.cos(math.radians(tilt[0])), math.sin(math.radians(tilt[0])))
        objs.append({"category": {kind: {}}, "dimensions": [w, top - bottom, d],
                     "transform": _transform(world(x + w / 2, z + d / 2), a, floor_y + (bottom + top) / 2)})
    room = {"version": 2, "walls": walls, "floors": [floor], "objects": objs, "doors": [{}], "windows": [{}], "openings": []}
    if not wrap:
        return room
    import base64
    return {"roomName": "가짜", "roomData": base64.b64encode(json.dumps(room).encode()).decode(), "photos": []}


def test_실제_스캔_모양_포장을_풀고_바닥으로_반듯한_방():
    # #3 실제 스캔에서 육각형이 나오던 것 (두 조각 벽 + 안쪽 벽이 둘레에 끼어듦)
    objs = [("table", (1.6, 0.0, 1.6, 0.7), (0, 0.77)),
            ("storage", (0.62, 1.0, 0.033, 2.0), (0, 2.3))]                # 깊이 3cm — 장 문짝
    room, notes = convert(make_real_like(objects=objs))
    assert room["walls"] == [[0, 0], [3200, 0], [3200, 3000], [0, 3000]]
    assert room["obstacles"] == [
        {"name": "안쪽 벽", "rect": [575, 1475, 50, 1525], "height": 2330},
        {"name": "식탁", "rect": [1600, 0, 1600, 700], "height": 770},
        {"name": "수납장", "rect": [620, 1000, 33, 2000], "height": 2300},
    ]
    assert room["ceiling"] == 2330
    for word in ("roomData", "바닥(floors)", "둘레가 아닌 벽(1500mm)", "깊이가 33mm"):
        assert any(word in n for n in notes), word
    load_room(room)


def test_포장_없이_와도_같다():
    assert convert(make_real_like(wrap=False))[0] == convert(make_real_like())[0]


def test_바닥이_없으면_벽으로_만들되_벽이_빠져_안_닫히면_거절():
    # 리뷰 1번: 벽 3개만이면 삼각형 방이 조용히 통과하던 것
    scan = make_scan()
    scan["walls"] = scan["walls"][:3]
    with pytest.raises(ValueError, match="닫히지 않습니다"):
        convert(scan)


def test_바닥이_없을_때_안쪽_벽이_섞이면_거절():
    # 리뷰 2번: 칸막이가 둘레에 끼어들어 모서리 하나가 사라진 오각형이 통과하던 것
    scan = make_real_like(wrap=False)
    del scan["floors"]
    with pytest.raises(ValueError, match="닫히지 않습니다"):
        convert(scan)


def test_바닥이_없을_때_두_조각_벽은_합친다():
    # 리뷰 3번: 한 벽이 두 조각이면 모서리 5개가 되어 방 입력 화면에서 안 열리던 것
    scan = make_real_like(wrap=False)
    del scan["floors"]
    scan["walls"] = scan["walls"][:5]                                       # 안쪽 벽은 빼고
    room, notes = convert(scan)
    assert room["walls"] == [[0, 0], [3200, 0], [3200, 3000], [0, 3000]]


def test_조금_틀어진_가구는_반듯하게_많이_틀어진_가구는_감싸는_사각형():
    # 리뷰 4번: 3° 만 틀어져도 깊이가 104mm 늘던 것
    objs = [("table", (1.0, 1.0, 1.6, 0.8), (0, 0.75), 3.0),
            ("sofa", (0.2, 2.0, 1.0, 0.8), (0, 0.8), 20.0)]
    room, notes = convert(make_real_like(objects=objs))
    table, sofa = room["obstacles"][1:]
    assert table["rect"] == [1000, 1000, 1600, 800]
    assert sofa["rect"][2] > 1000 and sofa["rect"][3] > 800
    assert any("소파 20°" in n for n in notes)


def test_냉장고가_둘_이상이면_빼지_않고_알린다():
    # 리뷰 5번: 김치냉장고가 서 있는 자리도 빈 곳이 되던 것
    objs = [("refrigerator", (2.2, 2.1, 0.9, 0.9), (0, 1.8)), ("refrigerator", (1.2, 2.1, 0.8, 0.9), (0, 1.0))]
    room, notes = convert(make_real_like(objects=objs))
    assert [o["name"] for o in room["obstacles"]] == ["안쪽 벽", "냉장고", "냉장고 2"]
    assert any("2개라 모두 가구로" in n for n in notes)


def test_벽에_붙은_가구가_벽_밖으로_조금_나가면_방_안으로_자른다():
    objs = [("bed", (2.0, 1.0, 1.21, 2.0), (0, 0.58))]                      # 오른쪽 벽을 10mm 넘음
    rect = convert(make_real_like(objects=objs))[0]["obstacles"][1]["rect"]
    assert rect[0] + rect[2] == 3200
