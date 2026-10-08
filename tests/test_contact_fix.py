import json
import pathlib

from arfit import judge

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "examples" / "samples"
RM70 = json.loads((SAMPLES / "product_rm70f90.json").read_text(encoding="utf-8"))
PLACE = {"x": 1000, "y": 100, "rotation": 0}
RIGHT = "문 열림 — 냉장실 오른쪽"


def room(obstacles, err=30, depth=2800):
    return {"walls": [[0, 0], [3200, 0], [3200, depth], [0, depth]], "obstacles": obstacles, "measure_error": err}


def table(y=1242):
    return {"name": "식탁", "rect": [1400, y, 800, 700], "height": 740}


def check(v, rule):
    return next(c for c in v["checks"] if c["rule"] == rule)


def test_문이_닿는_곳과_물체를_알려_준다():
    c = check(judge(RM70, room([table()]), PLACE), RIGHT)
    assert c["outcome"] == "실패"
    assert c["contact"]["name"] == "식탁"
    x, y = c["contact"]["point"]
    assert 1400 <= x <= 2200 and 1242 <= y <= 1942  # 빨간 점은 식탁 위
    assert c["contact"]["angle"] == judge(RM70, room([table()]), PLACE)["meta"]["achievable_angles"]["냉장실 오른쪽"]


def test_제안한_만큼_옮기면_실제로_끝까지_열린다():
    c = check(judge(RM70, room([table()]), PLACE), RIGHT)
    fix = c["fix"]
    assert fix["move"] == "식탁" and fix["direction"] == [0, 1.0]
    assert "cm 옮기면 끝까지 열림" in c["detail"]
    moved = judge(RM70, room([table(1242 + fix["mm"])]), PLACE)
    assert check(moved, RIGHT)["outcome"] == "통과"
    # 한 칸 덜 옮기면 아직 통과가 아니다 — 가장 작은 값을 준다
    less = judge(RM70, room([table(1242 + fix["mm"] - 10)]), PLACE)
    assert check(less, RIGHT)["outcome"] != "통과"


def test_옮길_자리가_방_안에_없으면_제안하지_않는다():
    c = check(judge(RM70, room([table(1242)], depth=1950), PLACE), RIGHT)
    assert c["outcome"] in ("실패", "제한")
    assert "fix" not in c


def test_위_장은_옮기라고_하지_않는다():
    cab = {"name": "벽장", "rect": [1400, 1242, 800, 700], "bottom": 300, "height": 2300}
    c = check(judge(RM70, room([cab]), PLACE), RIGHT)
    assert c["contact"]["name"] == "벽장"
    assert "fix" not in c


def test_통과한_문에는_contact_가_없다():
    c = check(judge(RM70, room([]), PLACE), RIGHT)
    assert c["outcome"] == "통과" and "contact" not in c and "fix" not in c


def test_위_여유_경계면_줄자_기준값을_준다():
    upper = {"name": "상부장", "rect": [900, 0, 1200, 400], "bottom": 1840, "height": 2300}
    c = check(judge(RM70, room([upper]), PLACE), "위 여유")
    assert c["outcome"] == "경계"
    assert c["need"] == 1830 and c["limit"] == "상부장"
    assert "1830mm 이상이면 들어감" in c["detail"]
