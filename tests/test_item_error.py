import json
import pathlib

from arfit import judge

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "examples" / "samples"
RM70 = json.loads((SAMPLES / "product_rm70f90.json").read_text(encoding="utf-8"))  # 폭 912, 높이 1830
PLACE = {"x": 1000, "y": 100, "rotation": 0}


def room(obstacles=(), alcoves=None, err=30):
    r = {"walls": [[0, 0], [3200, 0], [3200, 2800], [0, 2800]], "obstacles": list(obstacles), "measure_error": err}
    if alcoves is not None:
        r["alcoves"] = alcoves
    return r


def outcome(v, rule):
    return next((c["outcome"] for c in v["checks"] if c["rule"] == rule), None)


def upper(bottom, e=None):
    o = {"name": "상부장", "rect": [900, 0, 1200, 400], "bottom": bottom, "height": 2300}
    if e is not None:
        o["measure_error"] = e
    return o


def test_줄자로_다시_잰_상부장은_그_오차로_판정한다():
    # 1840 은 냉장고 1830 보다 10mm 높다. 스캔 오차 30 이면 확인, 줄자 5mm 면 들어감
    assert outcome(judge(RM70, room([upper(1840)]), PLACE), "위 여유") == "경계"
    v = judge(RM70, room([upper(1840, e=5)]), PLACE)
    assert outcome(v, "위 여유") == "통과"
    assert outcome(v, "본체") == "통과"


def test_줄자로_잰_상부장이_낮으면_확실히_실패():
    v = judge(RM70, room([upper(1820, e=5)]), PLACE)
    assert outcome(v, "위 여유") == "실패"
    assert outcome(v, "본체") == "실패"


def test_다른_가구는_방_오차를_그대로_쓴다():
    # 상부장만 줄자. 식탁은 오차 30 그대로라 문 판정이 바뀌지 않는다
    table = {"name": "식탁", "rect": [1400, 1242, 800, 700], "height": 740}
    a = judge(RM70, room([table]), PLACE)
    b = judge(RM70, room([table, upper(2000, e=5)]), PLACE)
    doors = [c["rule"] for c in a["checks"] if c["rule"].startswith("문")]
    assert [outcome(a, r) for r in doors] == [outcome(b, r) for r in doors]


def alcove(w, e=None, top=None):
    a = {"name": "냉장고장", "rect": [1000, -930, w, 930]}
    if e is not None:
        a["measure_error"] = e
    if top is not None:
        a["top"] = top
    return a


IN_ALCOVE = {"x": 1010, "y": -920, "rotation": 0}


def test_줄자로_잰_냉장고장은_좁아도_들어감():
    # 폭 932 에 912 냉장고 — 양옆 10mm. 스캔 오차 30 이면 확인, 줄자 5mm 면 들어감
    assert outcome(judge(RM70, room(alcoves=[alcove(932)]), IN_ALCOVE), "본체") == "경계"
    assert outcome(judge(RM70, room(alcoves=[alcove(932, e=5)]), IN_ALCOVE), "본체") == "통과"


def test_줄자로_잰_냉장고장이_좁으면_실패():
    v = judge(RM70, room(alcoves=[alcove(905, e=5)]), {"x": 1000, "y": -920, "rotation": 0})
    assert outcome(v, "본체") == "실패"


def test_냉장고장_위_장도_그_오차로():
    v = judge(RM70, room(alcoves=[alcove(932, e=5, top=1840)]), IN_ALCOVE)
    assert outcome(v, "위 여유") == "통과"


def test_냉장고장_오차는_방_오차보다_크게_못_잡는다():
    # 줄자가 스캔보다 부정확할 일은 없다 — 100 을 줘도 방 오차 30 으로 본다
    a = judge(RM70, room(alcoves=[alcove(932)]), IN_ALCOVE)
    b = judge(RM70, room(alcoves=[alcove(932, e=100)]), IN_ALCOVE)
    assert outcome(a, "본체") == outcome(b, "본체")


def test_음수_오차는_입력_오류():
    import pytest

    from arfit.model import InputError
    with pytest.raises(InputError):
        judge(RM70, room([upper(1900, e=-1)]), PLACE)
