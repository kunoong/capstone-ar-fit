import json
import pathlib

from arfit import judge

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "examples" / "samples"
RM70 = json.loads((SAMPLES / "product_rm70f90.json").read_text(encoding="utf-8"))
PLACE = {"x": 1000, "y": 100, "rotation": 0}


def room(obstacles=(), ceiling=None, err=30):
    r = {"walls": [[0, 0], [3200, 0], [3200, 2800], [0, 2800]], "obstacles": list(obstacles), "measure_error": err}
    if ceiling is not None:
        r["ceiling"] = ceiling
    return r


def outcome(v, rule):
    return next((c["outcome"] for c in v["checks"] if c["rule"] == rule), None)


def upper(bottom, top=2300):
    return {"name": "상부장", "rect": [900, 0, 1200, 400], "bottom": bottom, "height": top}


def test_냉장고보다_낮은_상부장은_안_들어감():
    v = judge(RM70, room([upper(1500)]), PLACE)
    assert v["overall"] == "안 들어감"
    assert outcome(v, "위 여유") == "실패"
    assert "상부장" in next(c["detail"] for c in v["checks"] if c["rule"] == "위 여유")


def test_높은_상부장은_문을_막지_않는다():
    v = judge(RM70, room([upper(1900)]), PLACE)
    assert outcome(v, "위 여유") == "통과"
    assert all(c["outcome"] == "통과" for c in v["checks"] if c["rule"].startswith("문 열림"))


def test_상부장까지_여유가_오차_안이면_경계():
    v = judge(RM70, room([upper(1850)]), PLACE)
    assert outcome(v, "위 여유") == "경계"
    assert v["overall"] == "경계"


def test_천장이_낮으면_위_여유로_판정한다():
    assert outcome(judge(RM70, room(ceiling=2400), PLACE), "위 여유") == "통과"
    assert outcome(judge(RM70, room(ceiling=1840), PLACE), "위 여유") == "경계"
    assert outcome(judge(RM70, room(ceiling=1700), PLACE), "위 여유") == "실패"


def test_식탁처럼_바닥에_있는_가구는_여전히_문을_막는다():
    table = {"name": "식탁", "rect": [1400, 100 + 1292 - 150, 800, 700], "height": 740}
    v = judge(RM70, room([table]), PLACE)
    assert outcome(v, "문 열림 — 냉장실 오른쪽") == "실패"


def test_높이_정보가_없으면_위_여유는_안_보고_알린다():
    prod = json.loads(json.dumps(RM70))
    prod["body"]["height"] = None
    v = judge(prod, room([upper(1500)]), PLACE)
    assert outcome(v, "위 여유") is None
    assert v["meta"]["notes"]


def test_위_여유는_제품_위에_걸친_가구만_본다():
    far = {"name": "상부장", "rect": [2600, 0, 500, 400], "bottom": 1500, "height": 2300}
    v = judge(RM70, room([far]), PLACE)
    assert outcome(v, "위 여유") is None


def test_상부장_높이가_오차_안이면_본체·설치여유·위여유가_모두_경계():
    # RM70 높이 1830, 상부장 아랫면 1820 — 10mm 는 오차 30mm 안 (PR #55 리뷰: 본체 실패·위 여유 경계로 갈렸음)
    v = judge(RM70, room([upper(1820)]), PLACE)
    assert outcome(v, "본체") == "경계"
    assert outcome(v, "설치 여유") == "경계"
    assert outcome(v, "위 여유") == "경계"
    assert v["overall"] == "경계"


def test_상부장이_오차보다_더_낮으면_모두_실패():
    v = judge(RM70, room([upper(1790)]), PLACE)
    assert outcome(v, "본체") == "실패"
    assert outcome(v, "위 여유") == "실패"
    assert v["overall"] == "안 들어감"


def test_상부장이_오차보다_높으면_평면에서_안_막는다():
    v = judge(RM70, room([upper(1870)]), PLACE)
    assert outcome(v, "본체") == "통과"
    assert outcome(v, "위 여유") == "통과"
