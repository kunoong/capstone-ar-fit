import json
import pathlib

import pytest

from arfit import judge, normalize
from arfit.convert import from_extraction, to_mm

RUN = pathlib.Path(__file__).resolve().parents[1] / "extraction" / "runs" / "2026-09-28_claude_blind"


def ext(name):
    return json.loads((RUN / f"blind_{name}.json").read_text(encoding="utf-8"))


BIG_ROOM = {"walls": [[0, 0], [6000, 0], [6000, 5000], [0, 5000]], "obstacles": [], "measure_error": 30}


@pytest.mark.parametrize("name", ["rf85", "S836", "T875", "rf261", "lfxs"])
def test_추출_결과_5장이_모두_판정기에_들어간다(name):
    product = from_extraction(ext(name))
    v = judge(product, BIG_ROOM, {"x": 2000, "y": 200, "rotation": 0})
    assert v["overall"] in ("들어감", "들어감 — 문 제한", "경계")


def test_인치를_mm로_바꾸고_분수를_읽는다():
    assert to_mm("35 3/4", "in") == pytest.approx(908.05, abs=0.1)
    assert to_mm("3/8", "in") == pytest.approx(9.5, abs=0.1)
    assert to_mm(912, "mm") == 912
    p = from_extraction(ext("rf261"))
    assert p["body"]["width"] == pytest.approx(908.05, abs=0.1)


def test_상하_2단_각도는_문_네_개가_된다():
    p = from_extraction(ext("T875"))
    names = [d["name"] for d in p["doors"]]
    assert names == ["상단 왼쪽", "상단 오른쪽", "하단 왼쪽", "하단 오른쪽"]
    assert [d["max_angle"] for d in p["doors"]] == [135, 135, 145, 145]
    assert any("상·하 2단" in u for u in p["provenance"]["defaults_used"])


def test_좌우_각도가_다르면_따로_넣는다():
    p = from_extraction(ext("S836"))
    assert [(d["hinge"], d["max_angle"]) for d in p["doors"]] == [("left", 143), ("right", 144)]
    assert all(d["thickness"] == 111 for d in p["doors"])


def test_문_폭은_4도어여도_본체_폭의_절반이다():
    p = from_extraction(ext("T875"))
    assert all(d["width"] == 457 for d in p["doors"])
    n = normalize(p)
    assert all(d.length == 457 for d in n.doors)


def test_각도_없는_도면은_추정이라고_남긴다():
    p = from_extraction(ext("lfxs"))
    assert all(d["max_angle"] is None for d in p["doors"])
    assert any("각도 없음" in u for u in p["provenance"]["defaults_used"])
    n = normalize(p)
    assert all(d.max_angle == 90 for d in n.doors)


def test_각도_없는_열린_깊이는_판정에_쓰지_않는다():
    e = ext("lfxs")
    e["depth_open_unspecified"], e["depth_open90"] = e["depth_open90"], None
    p = from_extraction(e)
    assert "depth_open90" not in p["result_values"]
    assert p["unused"]["depth_open_unspecified"] == pytest.approx(936.6, abs=0.1)


def test_1주차_추출_실수가_판정으로_번지지_않는다():
    p = from_extraction(ext("lfxs"))
    assert "depth_open90" not in p["result_values"]
    assert p["unused"]["depth_open90_rejected"] == pytest.approx(936.6, abs=0.1)
    assert any("너무 작아" in u for u in p["provenance"]["defaults_used"])


@pytest.mark.parametrize("name", ["rf85", "rf261"])
def test_말이_되는_90도_깊이는_그대로_둔다(name):
    p = from_extraction(ext(name))
    assert "depth_open90" in p["result_values"]
    assert "depth_open90_rejected" not in p["unused"]


def test_돌출값이_없으면_최대_폭에서_계산한다():
    p = from_extraction(ext("rf261"))
    wom = to_mm("63 3/4", "in")
    assert p["result_values"]["door_side_protrusion_max"] == pytest.approx((wom - to_mm("35 3/4", "in")) / 2, abs=0.2)
    assert any("최대 폭에서 계산" in u for u in p["provenance"]["defaults_used"])


def test_서랍_인출은_서랍으로_옮긴다():
    e = ext("S836")
    e["drawer_pullout"] = 400
    p = from_extraction(e)
    assert p["drawers"] == [{"name": "서랍", "pullout": 400.0}]


def test_폭이나_깊이가_없으면_거부한다():
    with pytest.raises(ValueError):
        from_extraction({"doc": "x", "unit": "mm", "width": 900})
