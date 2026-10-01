import copy
import json
import pathlib

import pytest

from arfit import geometry as g
from arfit import judge, normalize
from arfit.model import InputError

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "examples" / "samples"
RM70 = json.loads((SAMPLES / "product_rm70f90.json").read_text(encoding="utf-8"))
PAGE = [912, 1853, 930]  # 삼성 제품 페이지의 RM70F90M2D 크기. 도면은 912 × 1830 × 922


def with_page(page):
    p = copy.deepcopy(RM70)
    p["body"]["page_size_mm"] = page
    return p


def room(obstacles=()):
    return {"walls": [[0, 0], [3200, 0], [3200, 2800], [0, 2800]],
            "obstacles": [{"name": n, **o} for n, o in obstacles], "measure_error": 10}


def outcome(v, rule):
    return next(c["outcome"] for c in v["checks"] if c["rule"] == rule)


def test_제품_페이지가_더_크면_큰_값을_쓰고_이유를_남긴다():
    p = normalize(with_page(PAGE))
    assert p.height == 1853 and p.depth_total == 930 and p.width == 912
    assert any("높이" in n and "1830" in n and "1853" in n for n in p.notes)
    assert any("깊이" in n for n in p.notes) and not any("가로" in n for n in p.notes)


def test_도면이_작게_잡은_높이_때문에_위_여유를_틀리게_통과시키지_않는다():
    # 바닥에서 1,845mm 에 아랫면이 있는 상부장: 도면 높이(1,830)로는 들어가고, 실제 높이(1,853)로는 안 들어간다
    r = room([("상부장", {"rect": [0, 0, 3200, 400], "bottom": 1845, "height": 2300})])
    place = {"x": 1000, "y": 60, "rotation": 0}
    assert outcome(judge(RM70, r, place), "위 여유") == "통과"
    v = judge(with_page(PAGE), r, place)
    assert outcome(v, "위 여유") != "통과"
    assert any("큰 값" in n for n in v["meta"]["notes"])


def test_깊이가_커지면_문도_같은_만큼_앞으로_간다():
    before, after = normalize(RM70), normalize(with_page(PAGE))
    reach = lambda p: max(g.door_at(d, p, 90).bounds[3] for d in p.doors)  # noqa: E731
    assert reach(after) - reach(before) == pytest.approx(8, abs=0.5)
    assert after.calibration == before.calibration or all("보정" in c for c in after.calibration.values())


def test_제품_페이지가_같거나_작으면_도면_그대로다():
    assert normalize(with_page([912, 1830, 922])).notes == []
    p = normalize(with_page([900, 1800, 900]))
    assert (p.width, p.height, p.depth_total, p.notes) == (912, 1830, 922, [])


def test_도면에_높이가_없으면_제품_페이지_높이를_쓴다():
    raw = with_page(PAGE)
    del raw["body"]["height"]
    p = normalize(raw)
    assert p.height == 1853 and any("없어" in n for n in p.notes)


def test_제품_페이지_크기_모양이_틀리면_거절한다():
    with pytest.raises(InputError, match="세 숫자"):
        normalize(with_page([912, 1853]))
    with pytest.raises(InputError, match="0 보다"):
        normalize(with_page([912, -1, 930]))
