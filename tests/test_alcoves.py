import json
import pathlib

import pytest

from arfit import judge
from arfit.model import InputError

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "examples" / "samples"
RM70 = json.loads((SAMPLES / "product_rm70f90.json").read_text(encoding="utf-8"))  # 912 × 1830 × 922, 뒷면 이격 50


def room(alcoves=None, walls=None):
    r = {"walls": walls or [[0, 0], [3000, 0], [3000, 3000], [0, 3000]], "obstacles": [], "measure_error": 10,
         "ceiling": 2400}
    if alcoves is not None:
        r["alcoves"] = alcoves
    return r


# 왼쪽 벽 뒤로 깊이 750, 폭 1040 짜리 냉장고장. 냉장고 앞이 방 쪽(+x)을 보게 회전 270.
# 912mm 냉장고를 가운데 두면 양옆 64mm, 뒤 62mm — 이격 50 + 오차 10 을 넘는다
ALCOVE = {"name": "냉장고장", "rect": [-750, 1000, 750, 1040]}
PLACE = {"x": -688, "y": 1000 + 64 + 912, "rotation": 270}


def body(v):
    return next(c for c in v["checks"] if c["rule"] == "본체")


def test_움푹한_자리가_없으면_벽_밖이라_안_들어간다():
    assert body(judge(RM70, room(), PLACE))["outcome"] == "실패"


def test_움푹한_자리를_주면_그_안에_놓을_수_있다():
    v = judge(RM70, room([ALCOVE]), PLACE)
    assert body(v)["outcome"] == "통과"
    assert next(c for c in v["checks"] if c["rule"] == "설치 여유")["outcome"] == "통과"


def test_자리_위_장이_냉장고보다_낮으면_위_여유가_모자란다():
    v = judge(RM70, room([{**ALCOVE, "top": 1817}]), PLACE)
    top = next(c for c in v["checks"] if c["rule"] == "위 여유")
    assert top["outcome"] == "실패" and "냉장고장 위 장" in top["detail"]
    v = judge(RM70, room([{**ALCOVE, "top": 1900}]), PLACE)
    assert next(c for c in v["checks"] if c["rule"] == "위 여유")["outcome"] == "통과"


def test_스캔_벽선과_몇_mm_떨어져도_붙이되_자리를_키우지_않는다():
    gap = {"name": "냉장고장", "rect": [-765, 1000, 750, 1040]}  # 벽선에서 15mm 떨어짐
    v = judge(RM70, room([gap]), {**PLACE, "x": -703})
    assert body(v)["outcome"] == "통과"
    # 자리 폭 1040 보다 넓은 냉장고는 그대로 안 들어간다 (틈 메우기가 자리를 넓히지 않음)
    wide = {**RM70, "body": {**RM70["body"], "width": 1100}}  # 양옆 30mm 씩 밖 — 오차(10)보다 크다
    assert body(judge(wide, room([gap]), {**PLACE, "x": -703, "y": 980 + 1100}))["outcome"] == "실패"


def test_방과_떨어진_자리는_거절한다():
    with pytest.raises(InputError, match="떨어져"):
        judge(RM70, room([{"name": "엉뚱한 곳", "rect": [-2000, 1000, 500, 500]}]), PLACE)


@pytest.mark.parametrize("alcoves, word", [
    ("냉장고장", "alcoves"),
    ([{"rect": [0, 0, 100]}], "네 숫자"),
    ([{"rect": [0, 0, -100, 100]}], "0 보다"),
    ([{"rect": [-500, 0, 500, 500], "top": -1}], "0 보다"),
])
def test_자리_모양이_틀리면_거절한다(alcoves, word):
    with pytest.raises(InputError, match=word):
        judge(RM70, room(alcoves), PLACE)
