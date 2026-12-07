import copy
import json
import pathlib

import pytest

from arfit import judge
from arfit.convert import canonical_maker
from arfit.model import InputError

REPO = pathlib.Path(__file__).resolve().parents[1]
RM70 = json.loads((REPO / "examples" / "samples" / "product_rm70f90.json").read_text(encoding="utf-8"))
ROOM = {"walls": [[0, 0], [3200, 0], [3200, 2800], [0, 2800]], "obstacles": [], "measure_error": 30}
PLACE = {"x": 1000, "y": 100, "rotation": 0}


def with_(path, value, base=RM70):
    o = copy.deepcopy(base)
    cur = o
    for k in path[:-1]:
        cur = cur[k]
    cur[path[-1]] = value
    return o


# PR #29 재검토에서 판정기를 그대로 통과하던 값들. 음수 이격은 틀린 "들어갑니다"를 만들 수 있다
@pytest.mark.parametrize("path, value, word", [
    (["clearance", "rear"], -50, "0 이상"),
    (["clearance", "side"], -1, "0 이상"),
    (["clearance", "top"], -5, "0 이상"),
    (["doors", 0, "thickness"], -1, "0 보다"),
    (["doors", 0, "max_angle"], -30, "0 보다"),
    (["doors", 0, "max_angle"], 200, "180"),
    (["doors", 0, "width"], 0, "0 보다"),
    (["doors", 0, "hinge"], "up", "left 또는 right"),
    (["body", "depth_without_door"], -5, "0 보다"),
    (["result_values", "depth_open90"], -1, "0 보다"),
    (["body", "page_size_mm"], [913, 1790, None], "빈 값"),
    (["body", "width"], 10 ** 400, "너무 큽니다"),
])
def test_말이_안_되는_제품_값은_이유와_함께_거절한다(path, value, word):
    with pytest.raises(InputError, match=word):
        judge(with_(path, value), ROOM, PLACE)


def test_장애물이_너무_많으면_서버를_붙잡기_전에_거절한다():
    room = {**ROOM, "obstacles": [{"name": f"o{i}", "rect": [10 * i, 2000, 5, 5]} for i in range(201)]}
    with pytest.raises(InputError, match="200개까지"):
        judge(RM70, room, PLACE)
    with pytest.raises(InputError, match="점 200개까지"):
        judge(RM70, {**ROOM, "walls": [[i, i * i % 7] for i in range(201)]}, PLACE)


def test_판정기가_쓴_크기를_결과에_싣는다():
    v = judge(RM70, ROOM, PLACE)
    assert v["meta"]["product_size"] == {"width": 912, "depth": 922, "height": 1830, "depth_without_door": 809}
    big = with_(["body", "page_size_mm"], [912, 1853, 930])
    s = judge(big, ROOM, PLACE)["meta"]["product_size"]
    assert s["height"] == 1853 and s["depth"] == 930  # 화면·AR 이 이 값으로 그리면 판정과 어긋나지 않는다


@pytest.mark.parametrize("raw, canon", [("Samsung", "삼성"), ("삼성전자", "삼성"), ("SAMSUNG", "삼성"),
                                        ("LG전자", "LG"), ("lg", "LG"), (None, None), ("Bosch", "Bosch")])
def test_제조사_표기를_맞춘다(raw, canon):
    assert canonical_maker(raw) == canon


def test_제품_목록은_실제_모델_32개이고_제조사가_맞춰져_있다():
    # 30개는 도면 자동 추출, A328SR·R328S 2개는 실측 S01·S02 용으로 설명서 치수표에서 옮김(#91)
    files = list((REPO / "extraction" / "products").glob("*.json"))
    makers = {json.loads(f.read_text(encoding="utf-8"))["maker"] for f in files}
    assert len(files) == 32 and makers == {"LG", "삼성"}
