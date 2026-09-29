import copy
import json
import math
import pathlib

import pytest

from arfit import judge, normalize
from arfit import geometry as g
from arfit.model import FRONT_SAFETY

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "examples" / "samples"
RM70 = json.loads((SAMPLES / "product_rm70f90.json").read_text(encoding="utf-8"))
S836 = json.loads((SAMPLES / "product_s836.json").read_text(encoding="utf-8"))


def room(obstacles=(), err=30, w=3200, d=2800):
    return {
        "walls": [[0, 0], [w, 0], [w, d], [0, d]],
        "obstacles": [{"name": n, "rect": r} for n, r in obstacles],
        "measure_error": err,
    }


def outcome(v, rule_prefix):
    return next(c["outcome"] for c in v["checks"] if c["rule"].startswith(rule_prefix))


def test_빈_방_한가운데면_들어감():
    v = judge(RM70, room(), {"x": 1000, "y": 100, "rotation": 0})
    assert v["overall"] == "들어감"
    assert all(c["outcome"] == "통과" for c in v["checks"])


def test_벽에_딱_붙이면_뒷면_여유가_없어_안_들어감():
    v = judge(RM70, room(), {"x": 1000, "y": 0, "rotation": 0})
    assert v["overall"] == "안 들어감"
    assert outcome(v, "설치 여유") == "실패"
    assert outcome(v, "본체") in ("통과", "경계")


def test_뒷면_여유가_오차_안이면_경계():
    ok = judge(RM70, room(err=30), {"x": 1000, "y": 100, "rotation": 0})
    assert outcome(ok, "설치 여유") == "통과"
    border = judge(RM70, room(err=30), {"x": 1000, "y": 65, "rotation": 0})
    assert outcome(border, "설치 여유") == "경계"
    assert border["overall"] == "경계"


def test_옆벽에_가까우면_90도는_열려도_끝까지는_못_엶():
    v = judge(RM70, room(), {"x": 100, "y": 100, "rotation": 0})
    assert outcome(v, "문 열림 — 냉장실 왼쪽") == "제한"
    assert outcome(v, "문 열림 — 냉장실 오른쪽") == "통과"
    assert v["overall"] == "들어감 — 문 제한"
    ach = v["meta"]["achievable_angles"]["냉장실 왼쪽"]
    door = normalize(RM70).doors[0]
    expected = 0
    for deg in range(0, 126):
        th = math.radians(deg)
        xs = [100 + door.inset + cx * math.cos(th) - cy * math.sin(th)
              for cx, cy in [(-door.inset, 0), (door.length - door.inset, 0),
                             (door.length - door.inset, door.thickness), (-door.inset, door.thickness)]]
        if min(xs) < 0:
            break
        expected = deg
    assert abs(ach - expected) <= 2
    assert 90 <= ach < 125


def test_문_앞_식탁에_90도도_못_열면_쓸_수_없음():
    table = ("식탁", [1400, 100 + 1292 - 150, 800, 700])
    v = judge(RM70, room([table]), {"x": 1000, "y": 100, "rotation": 0})
    assert outcome(v, "문 열림 — 냉장실 오른쪽") == "실패"
    assert v["overall"] == "놓을 수는 있지만 쓸 수 없음"
    assert "식탁" in next(c["detail"] for c in v["checks"] if c["rule"] == "문 열림 — 냉장실 오른쪽")


def test_식탁까지_여유가_오차_안이면_경계():
    table = ("식탁", [1400, 100 + 1292 + 20, 800, 700])
    v = judge(RM70, room([table], err=30), {"x": 1000, "y": 100, "rotation": 0})
    assert outcome(v, "문 열림 — 냉장실 오른쪽") in ("경계", "제한")
    table = ("식탁", [1400, 100 + 1292 + 200, 800, 700])
    v = judge(RM70, room([table], err=30), {"x": 1000, "y": 100, "rotation": 0})
    assert outcome(v, "문 열림 — 냉장실 오른쪽") in ("통과", "제한")


def test_측정_오차가_크면_같은_자리도_경계가_된다():
    table = ("식탁", [1400, 100 + 1292 + 40, 800, 700])
    small = judge(RM70, room([table], err=10), {"x": 1000, "y": 100, "rotation": 0})
    big = judge(RM70, room([table], err=60), {"x": 1000, "y": 100, "rotation": 0})
    order = ["통과", "제한", "경계", "실패"]
    a = outcome(small, "문 열림 — 냉장실 오른쪽")
    b = outcome(big, "문 열림 — 냉장실 오른쪽")
    assert order.index(b) >= order.index(a)


def test_결과형_보정이_도면의_90도_깊이와_돌출을_재현한다():
    p = normalize(RM70)
    right = next(d for d in p.doors if d.hinge == "right")
    at90 = g.door_at(right, p, 90)
    assert abs(at90.bounds[3] - 1292) < 1
    full = g.door_sweep(right, p, 125)
    assert abs(full.bounds[2] - (p.width + 295)) < 1


def test_결과형_보정으로_계산한_최대_폭이_도면_값과_맞는다():
    p = normalize(RM70)
    both = g.door_sweep(p.doors[0], p, 125).union(g.door_sweep(p.doors[1], p, 125))
    width = both.bounds[2] - both.bounds[0]
    assert abs(width - 1498) <= 10


def test_재료형은_두께와_각도로_계산한다():
    p = normalize(S836)
    assert p.doors[0].thickness == 111
    assert p.doors[0].max_angle == 143 and p.doors[1].max_angle == 144
    assert any("width=본체 폭/문 수" in u for u in p.defaults_used)
    at90 = g.door_at(p.doors[0], p, 90)
    # 도면에 문 열린 값이 없으니 문 앞 안전 여유가 더해진다
    assert p.doors[0].front_margin == FRONT_SAFETY
    assert abs(at90.bounds[3] - (913 - 111 + 913 / 2 + FRONT_SAFETY)) < 1


def test_서랍이_앞_가구에_닿으면_쓸_수_없음():
    prod = copy.deepcopy(S836)
    prod["drawers"] = [{"name": "하단", "pullout": 400}]
    table = ("식탁", [1000, 100 + 913 + 300, 900, 600])
    v = judge(prod, room([table]), {"x": 1000, "y": 100, "rotation": 0})
    assert outcome(v, "서랍 — 하단") == "실패"
    assert v["overall"] == "놓을 수는 있지만 쓸 수 없음"


def test_회전해서_놓아도_판정된다():
    v = judge(RM70, room(), {"x": 2800, "y": 1000, "rotation": 90})
    assert v["overall"] in ("들어감", "들어감 — 문 제한")
    xs = [pt[0] for pt in v["geometry"]["body"]]
    assert max(xs) <= 2800 + 1


def test_같은_입력에는_항상_같은_답():
    args = (RM70, room([("식탁", [1400, 1300, 800, 700])]), {"x": 1000, "y": 100, "rotation": 0})
    assert judge(*args) == judge(*args)


def test_판정_결과에_화면용_도형과_출처가_따라온다():
    v = judge(RM70, room(), {"x": 1000, "y": 100, "rotation": 0})
    assert v["geometry"]["body"] and v["geometry"]["clearance"]
    assert set(v["geometry"]["sweeps"]) == {"냉장실 왼쪽", "냉장실 오른쪽"}
    assert v["meta"]["calibration"]
    assert v["meta"]["measure_error"] == 30


def test_잘못된_회전은_거부한다():
    with pytest.raises(ValueError):
        judge(RM70, room(), {"x": 1000, "y": 60, "rotation": 45})


def test_필수_치수가_없으면_거부한다():
    with pytest.raises(ValueError):
        normalize({"body": {"width": 900}})


def test_보정한_문_길이는_실제_문_폭이다():
    p = normalize(RM70)
    assert all(abs(d.length - 456) < 1 for d in p.doors)
    assert all(40 < d.thickness < 100 for d in p.doors)


def test_보정에_안_쓴_90도_옆_돌출을_예측한다():
    p = normalize(RM70)
    left = next(d for d in p.doors if d.hinge == "left")
    at90 = g.door_at(left, p, 90)
    side = -at90.bounds[0]
    assert abs(side - 50) <= 10
