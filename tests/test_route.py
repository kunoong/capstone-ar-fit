import copy
import json
import math
import pathlib

import pytest

from arfit import judge
from arfit.model import InputError
from arfit.route import CARRY_MARGIN, corner_max_length

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "examples" / "samples"
RM70 = json.loads((SAMPLES / "product_rm70f90.json").read_text(encoding="utf-8"))  # 912 × 1830 × 922, 문 뺀 깊이 809


def room(route, err=10):
    return {"walls": [[0, 0], [3200, 0], [3200, 2800], [0, 2800]], "obstacles": [], "measure_error": err, "route": route}


def run(route, product=RM70, err=10):
    v = judge(product, room(route, err), {"x": 1000, "y": 60, "rotation": 0})
    return v, [c for c in v["checks"] if c["rule"].startswith("반입")]


def test_넓은_현관문은_통과한다():
    v, (c,) = run([{"kind": "door", "name": "현관문", "width": 1000, "height": 2100}])
    assert c["rule"] == "반입 — 현관문" and c["outcome"] == "통과"
    assert v["overall"] == "들어감"
    assert any("운반 여유" in n for n in v["meta"]["notes"])


def test_좁은_문은_냉장고_문을_떼면_지나가는지_알려_준다():
    # 912 + 30 > 900 이라 그대로는 못 지나가지만, 문을 떼면 809 + 30 < 900
    v, (c,) = run([{"kind": "door", "name": "방문", "width": 900, "height": 2100}])
    assert c["outcome"] == "경계" and "문을 떼면" in c["detail"]
    assert v["overall"] == "경계"


def test_문을_떼도_못_지나가면_안_들어감():
    v, (c,) = run([{"kind": "door", "name": "방문", "width": 800}])
    assert c["outcome"] == "실패" and "지나갈 수 없음" in c["detail"]
    assert v["overall"] == "안 들어감"


def test_문_뺀_깊이를_모르면_문을_떼는_경우는_판단_못_한다고_말한다():
    p = copy.deepcopy(RM70)
    del p["body"]["depth_without_door"]
    _, (c,) = run([{"kind": "door", "name": "침실 문", "width": 840}], product=p)
    assert c["outcome"] == "실패" and "판단하지 못함" in c["detail"]


def test_문_높이가_냉장고보다_낮으면_실패():
    _, (c,) = run([{"kind": "door", "name": "다락 문", "width": 1200, "height": 1800}])
    assert c["outcome"] == "실패" and "높이" in c["detail"]


def test_폭이_측정_오차_안이면_경계():
    p = copy.deepcopy(RM70)
    del p["body"]["depth_without_door"]  # 문을 뗀 깊이를 모르면 오차만 본다
    _, (c,) = run([{"kind": "hall", "name": "복도", "width": 912 + CARRY_MARGIN + 5}], product=p, err=30)
    assert c["outcome"] == "경계" and "줄자" in c["detail"]


def test_꺾이는_곳의_길이_공식은_막대일_때_교과서_값이다():
    assert corner_max_length(1000, 1000, 0) == pytest.approx(2000 * math.sqrt(2), rel=1e-4)
    assert corner_max_length(900, 1200, 950) == 0


def test_꺾이는_복도는_넓으면_통과_문을_떼야_하면_경계_좁으면_실패():
    _, (wide,) = run([{"kind": "corner", "name": "복도 꺾임", "width_in": 1500, "width_out": 1500}])
    _, (mid,) = run([{"kind": "corner", "name": "복도 꺾임", "width_in": 960, "width_out": 960}])
    _, (narrow,) = run([{"kind": "corner", "name": "복도 꺾임", "width_in": 880, "width_out": 880}])
    assert (wide["outcome"], mid["outcome"], narrow["outcome"]) == ("통과", "경계", "실패")
    assert "돌 수 있는 길이" in wide["detail"] and "문을 떼면" in mid["detail"]


def test_경로는_순서대로_모두_판정한다():
    _, checks = run([{"kind": "door", "name": "현관문", "width": 1000},
                     {"kind": "corner", "name": "꺾임", "width_in": 1500, "width_out": 1500},
                     {"kind": "door", "name": "주방 입구", "width": 900}])
    assert [c["rule"] for c in checks] == ["반입 — 현관문", "반입 — 꺾임", "반입 — 주방 입구"]


def test_경로가_없으면_반입은_판정하지_않는다():
    v = judge(RM70, {k: v for k, v in room([]).items() if k != "route"}, {"x": 1000, "y": 60, "rotation": 0})
    assert not any(c["rule"].startswith("반입") for c in v["checks"])


def test_제품_페이지가_더_크면_반입도_큰_값으로_본다():
    p = copy.deepcopy(RM70)
    p["body"]["page_size_mm"] = [930, 1853, 930]  # 가로가 18mm 더 크다고 가정
    _, (c,) = run([{"kind": "hall", "name": "복도", "width": 912 + CARRY_MARGIN + 15}], product=p)
    assert "930" in c["detail"]


@pytest.mark.parametrize("route, word", [
    ("현관", "route"),
    ([{"kind": "window", "width": 900}], "door / hall / corner"),
    ([{"kind": "door"}], "width"),
    ([{"kind": "corner", "width_in": 1000}], "width_out"),
    ([{"kind": "door", "width": -900}], "0 보다"),
])
def test_경로_모양이_틀리면_이유와_함께_거절한다(route, word):
    with pytest.raises(InputError, match=word):
        run(route)
