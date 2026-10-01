import copy
import json
import math
import pathlib

import pytest

from arfit import judge

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "examples" / "samples"
PRODUCT = json.loads((SAMPLES / "product_s836.json").read_text(encoding="utf-8"))
ROOM = {"walls": [[0, 0], [3200, 0], [3200, 2800], [0, 2800]], "obstacles": [], "measure_error": 30}
PLACE = {"x": 1000, "y": 100, "rotation": 0}


def with_(obj, path, value):
    o = copy.deepcopy(obj)
    cur = o
    for k in path[:-1]:
        cur = cur[k]
    cur[path[-1]] = value
    return o


# PR #27·#29 리뷰에서 500 이나 뜻 없는 "들어감" 이 나오던 입력들. 모두 이유가 있는 ValueError 여야 한다
@pytest.mark.parametrize("product, room, place, word", [
    (with_(PRODUCT, ["body"], "x"), ROOM, PLACE, "body"),
    (with_(PRODUCT, ["doors"], [1]), ROOM, PLACE, "doors"),
    (with_(PRODUCT, ["doors"], "x"), ROOM, PLACE, "doors"),
    (with_(PRODUCT, ["body", "width"], -600), ROOM, PLACE, "0 보다 커야"),
    (with_(PRODUCT, ["body", "depth_total"], 0), ROOM, PLACE, "0 보다 커야"),
    (with_(PRODUCT, ["body", "width"], math.nan), ROOM, PLACE, "NaN"),
    (with_(PRODUCT, ["body", "height"], math.inf), ROOM, PLACE, "NaN"),
    (PRODUCT, ROOM, {**PLACE, "x": math.nan}, "NaN"),
    (PRODUCT, ROOM, {**PLACE, "x": math.inf}, "NaN"),
    (PRODUCT, ROOM, {**PLACE, "rotation": 90.5}, "rotation"),
    (PRODUCT, ROOM, {**PLACE, "rotation": 1e400}, "NaN"),
    (PRODUCT, ROOM, [1, 2], "placement"),
    (PRODUCT, {**ROOM, "measure_error": -1e9}, PLACE, "measure_error"),
    (PRODUCT, {**ROOM, "walls": [[0, 0, 0], [1, 0, 0], [1, 1, 0]]}, PLACE, "두 숫자"),
    (PRODUCT, {**ROOM, "walls": [[0, 0], [1, 0]]}, PLACE, "3개 이상"),
    (PRODUCT, {**ROOM, "obstacles": [{"name": "식탁", "rect": [0, 0, -5, 10]}]}, PLACE, "0 보다 커야"),
    (PRODUCT, {**ROOM, "obstacles": [{"name": "식탁", "rect": [0, 0, 5]}]}, PLACE, "네 숫자"),
    (PRODUCT, {**ROOM, "ceiling": 0}, PLACE, "ceiling"),
])
def test_잘못된_입력은_이유와_함께_거절한다(product, room, place, word):
    with pytest.raises(ValueError, match=word):
        judge(product, room, place)


def test_회전_90점0은_90으로_받는다():
    v = judge(PRODUCT, ROOM, {**PLACE, "rotation": 90.0, "x": 2000})
    assert v["overall"]


def test_문자열_숫자는_그대로_받는다():
    v = judge(with_(PRODUCT, ["body", "width"], "913"), ROOM, PLACE)
    assert v["overall"]
