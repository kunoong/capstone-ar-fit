import json
import pathlib

import pytest

from arfit import geometry as g
from arfit import judge, normalize
from arfit.convert import from_extraction

BIG_ROOM = {"walls": [[0, 0], [6000, 0], [6000, 5000], [0, 5000]], "obstacles": [], "measure_error": 30}


def base(**kw):
    d = {"doc": "t", "unit": "mm", "width": 595, "height": 1853, "depth_total": 688}
    d.update(kw)
    return d


def side_out(product, door, angle):
    leaf = g.door_at(door, product, angle)
    return max(-leaf.bounds[0], leaf.bounds[2] - product.width, 0)


def test_1문은_문_하나이고_폭은_본체_전체다():
    p = from_extraction(base(door_layout="1문 오른쪽 경첩", open_angle_max=[105]))
    assert [(d["hinge"], d["width"]) for d in p["doors"]] == [("right", 595)]


def test_1문의_최대_폭에서_돌출을_계산할_때_2로_나누지_않는다():
    p = from_extraction(base(door_layout="1문 왼쪽 경첩", open_angle_max=[105], width_open_max=730))
    assert p["result_values"]["door_side_protrusion_max"] == 135


def test_note에_1도어라고_적혀_있으면_문_하나로_본다():
    p = from_extraction(base(open_angle_max=[105], note="1도어 2대 나란히 설치 그림"))
    assert len(p["doors"]) == 1
    assert any("1문" in u for u in p["provenance"]["defaults_used"])


def test_양문형은_적힌_문_폭을_따른다():
    p = from_extraction(base(width=912, door_layout="양문형", open_angle_max=[165, 170], door_widths=[380, 532]))
    assert [(d["hinge"], d["width"], d["max_angle"]) for d in p["doors"]] == [
        ("left", 380, 165), ("right", 532, 170)]


def test_양문형인데_문_폭이_없으면_추정이라고_남긴다():
    p = from_extraction(base(width=912, door_layout="양문형", open_angle_max=[165, 165]))
    assert any("양문형" in u for u in p["provenance"]["defaults_used"])


def test_상하_1문씩은_같은_쪽_경첩_두_문이다():
    p = from_extraction(base(door_layout="상하 1문씩 오른쪽 경첩", open_angle_max=[121]))
    assert [(d["name"], d["hinge"], d["width"]) for d in p["doors"]] == [
        ("상단 문", "right", 595), ("하단 문", "right", 595)]


def test_90도_앞_돌출이_있으면_90도_깊이를_계산해_보정에_쓴다():
    # LG M516 윗면도: 문 앞면(675)보다 90° 문이 373 튀어나오고, 110° 일 때 옆으로 122 필요
    ext = base(width=835, depth_total=675, door_thickness=66, open_angle_max=[110],
               door_side_protrusion_max=122, door_front_protrusion_open90=373)
    p = from_extraction(ext)
    assert p["result_values"]["depth_open90"] == 1048
    P = normalize(p)
    door = P.doors[0]
    assert g.door_at(door, P, 90).bounds[3] - P.depth_total == pytest.approx(373, abs=2)
    assert side_out(P, door, 110) == pytest.approx(122, abs=5)


@pytest.mark.parametrize("doc, angle, drawing", [
    ("lg_M516", 90, 675 + 373),
    ("lg_G646", 90, 698 + 442),
    ("ss_rr40", 105, 1240),
    ("us_rt21m", 121, 1520.8),
])
def test_문_열린_값을_빼고_돌려도_문_앞을_도면보다_작게_잡지_않는다(doc, angle, drawing):
    # 기본 모델만 쓰면 앞을 21~81mm 작게 잡았다. 안전 여유를 더하면 네 도면 모두 도면 값 이상이어야 한다
    ext = json.loads((MAIN_V2 / f"blind_{doc}.json").read_text(encoding="utf-8"))
    for k in ("depth_open90", "door_front_protrusion_open90", "depth_open_at_angle", "door_side_protrusion_max"):
        ext[k] = None
    P = normalize(from_extraction(ext))
    reach = max(g.door_at(d, P, angle).bounds[3] for d in P.doors)
    assert all(d.front_margin > 0 for d in P.doors)
    assert reach >= drawing


def test_문_열린_값으로_보정한_문에는_안전_여유를_더하지_않는다():
    P = normalize(from_extraction(json.loads((MAIN_V2 / "blind_lg_M516.json").read_text(encoding="utf-8"))))
    assert all(d.front_margin == 0 for d in P.doors)


def test_두께가_말이_안_되면_보정을_버리고_문을_길게_잡는다():
    # 삼성 RS80F 양문형을 폭/2 두 문으로 보면 두께가 7mm 로 나온다
    ext = base(width=912, depth_total=716, depth_open90=1165, width_open_max=1726,
               open_angle_max=[165, 165], door_layout="양문형")
    P = normalize(from_extraction(ext))
    for d in P.doors:
        assert d.thickness >= 30
        assert d.length >= 456
        assert "어긋남" in P.calibration[d.name]


def test_90도가_아닌_각도의_열린_깊이로_경첩_축을_보정한다():
    # 삼성 RR40 1도어: 105° 로 열었을 때 전체 깊이 1,240mm. 보정 전 모델은 1,203mm 로 37mm 작게 잡았다
    p = from_extraction(base(door_layout="1문 오른쪽 경첩", open_angle_max=[105],
                             depth_open_at_angle={"angle": 105, "depth": 1240}))
    assert p["result_values"]["depth_open_at_angle"] == {"angle": 105, "depth": 1240}
    assert "depth_open90" not in p["result_values"]
    P = normalize(p)
    door = P.doors[0]
    assert g.door_at(door, P, 105).bounds[3] == pytest.approx(1240, abs=1)
    assert 0 < door.pivot <= door.thickness


def test_각도_깊이가_모델보다_작으면_보정하지_않는다():
    P = normalize(from_extraction(base(door_layout="1문 왼쪽 경첩", open_angle_max=[105],
                                       depth_open_at_angle={"angle": 105, "depth": 1100})))
    assert P.doors[0].pivot == 0
    assert "넉넉" in P.calibration["문"]


def test_각도_깊이를_축으로_못_맞추면_문을_늘린다():
    P = normalize(from_extraction(base(door_layout="1문 왼쪽 경첩", open_angle_max=[105],
                                       depth_open_at_angle={"angle": 105, "depth": 1400})))
    door = P.doors[0]
    assert door.length > 595
    assert g.door_at(door, P, 105).bounds[3] == pytest.approx(1400, abs=1)


@pytest.mark.parametrize("layout", ["1문 왼쪽 경첩", "1문 오른쪽 경첩", "양문형", "상하 좌우 4문",
                                    "상 좌우 2문 + 하 서랍", "상하 1문씩 왼쪽 경첩", "좌우 2문"])
def test_모든_문_구성이_판정기에_들어간다(layout):
    p = from_extraction(base(width=900, depth_total=900, door_layout=layout, open_angle_max=[120, 130]))
    v = judge(p, BIG_ROOM, {"x": 2000, "y": 200, "rotation": 0})
    assert v["overall"] in ("들어감", "들어감 — 문 제한", "경계")


MAIN_V2 = pathlib.Path(__file__).resolve().parents[1] / "extraction" / "runs" / "2026-09-28_claude_blind_main_v2"


@pytest.mark.parametrize("path", sorted(MAIN_V2.glob("*.json")), ids=lambda p: p.stem)
def test_본시험_20장이_모두_판정기에_들어간다(path):
    p = from_extraction(json.loads(path.read_text(encoding="utf-8")))
    v = judge(p, BIG_ROOM, {"x": 2000, "y": 200, "rotation": 0})
    assert v["overall"] in ("들어감", "들어감 — 문 제한", "경계")


def test_LG_빌트인_두_모델에서_경첩_위치가_도면과_맞는다():
    for doc, front, side in (("lg_M516", 373, 122), ("lg_G646", 442, 135)):
        P = normalize(from_extraction(json.loads((MAIN_V2 / f"blind_{doc}.json").read_text(encoding="utf-8"))))
        door = P.doors[0]
        assert g.door_at(door, P, 90).bounds[3] - P.depth_total == pytest.approx(front, abs=2)
        assert side_out(P, door, 110) == pytest.approx(side, abs=2)
        assert door.thickness == 66
