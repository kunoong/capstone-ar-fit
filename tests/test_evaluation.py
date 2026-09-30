import copy
import json
import pathlib

import pytest

from arfit.evaluate import agreement, load_site, score_site, summarize

REPO = pathlib.Path(__file__).resolve().parents[1]
EXAMPLE = REPO / "evaluation" / "sites" / "_예시"


def example():
    site = load_site(EXAMPLE)
    product = json.loads((REPO / site["product"]).read_text(encoding="utf-8"))
    return site, product


def with_truth(site, door, opens):
    s = copy.deepcopy(site)
    for m in s["measures"]:
        m["doors"][door]["opens"] = opens
    return s


def test_예시_자리는_두_사람이_맞고_판정도_실제와_같다():
    site, product = example()
    assert agreement(site["measures"]) == []
    r = score_site(site, product)
    assert [row["결과"] for row in r["rows"]] == ["일치", "일치", "일치"]
    s = summarize([r])
    assert s["일치율(%)"] == 100 and s["위험 오류"] == 0
    assert all(s["반증 조건"].values())


def test_두_사람이_20mm_넘게_다르면_정답으로_안_쓴다():
    site, _ = example()
    site["measures"][1]["room"]["obstacles"][1]["rect"][0] += 25
    problems = agreement(site["measures"])
    assert len(problems) == 1 and "식탁 x" in problems[0] and "25mm" in problems[0]


def test_문이_열리는_정도를_다르게_적으면_정답으로_안_쓴다():
    site, _ = example()
    site["measures"][1]["doors"]["왼쪽"]["opens"] = "끝까지"
    assert any("왼쪽" in p for p in agreement(site["measures"]))


def test_한_사람만_재면_정답으로_안_쓴다():
    site, _ = example()
    assert "두 사람" in agreement(site["measures"][:1])[0]


def test_판정이_실제보다_좋게_말하면_위험_오류다():
    site, product = example()
    r = score_site(with_truth(site, "오른쪽", "90도 넘게"), product)
    assert r["rows"][2]["결과"] == "위험 오류"
    assert summarize([r])["반증 조건"]["4. 위험 오류 0건"] is False


def test_판정이_실제보다_나쁘게_말하면_보수_오류다():
    site, product = example()
    r = score_site(with_truth(site, "왼쪽", "끝까지"), product)
    assert r["rows"][1]["결과"] == "보수 오류"
    assert summarize([r])["위험 오류"] == 0


def test_경계는_일치율에서_빼고_따로_센다():
    rows = [{"결과": "일치"}] * 8 + [{"결과": "경계"}] * 2
    s = summarize([{"rows": rows}])
    assert s["일치율(%)"] == 100 and s["경계 비율(%)"] == 20
    assert s["반증 조건"]["3. 경계 20% 이하"] is True


def test_제품에_없는_문_이름을_적으면_제품의_문_이름을_알려_준다():
    site, product = example()
    for m in site["measures"]:
        m["doors"]["위 왼쪽"] = m["doors"].pop("왼쪽")
    with pytest.raises(ValueError, match="왼쪽"):
        score_site(site, product)


# PR #25 리뷰(예건)에서 직접 돌려 찾은 경우들
def test_높이와_천장이_두_사람_다르면_정답으로_안_쓴다():
    site, _ = example()
    site["measures"][1]["room"]["obstacles"][0]["height"] = 1500
    site["measures"][1]["room"]["ceiling"] = 3000
    problems = agreement(site["measures"])
    assert any("옆벽장 윗면 높이" in p for p in problems)
    assert any("천장 높이" in p for p in problems)


def test_높이를_한_사람만_적어도_다른_것으로_본다():
    site, _ = example()
    del site["measures"][1]["room"]["obstacles"][1]["height"]
    assert any("한 사람만" in p and "식탁" in p for p in agreement(site["measures"]))


def test_가구를_적은_순서가_달라도_이름으로_짝을_맞춘다():
    site, product = example()
    site["measures"][1]["room"]["obstacles"].reverse()
    assert agreement(site["measures"]) == []
    assert [r["결과"] for r in score_site(site, product)["rows"]] == ["일치", "일치", "일치"]


def test_가구_이름이_겹치면_알려_준다():
    site, _ = example()
    for m in site["measures"]:
        m["room"]["obstacles"][1]["name"] = "옆벽장"
    assert any("이름이 겹친다" in p for p in agreement(site["measures"]))


def test_끝까지_열리는지가_오차_안이면_제한이_아니라_경계다():
    site, product = example()
    for m in site["measures"]:
        m["placement"]["x"] = 1380
    s = with_truth(site, "왼쪽", "끝까지")
    row = score_site(s, product)["rows"][1]
    assert row["판정"] == "경계" and row["결과"] == "경계"
    assert "측정 오차" in row["이유"]


def test_문_답_오타는_고칠_말을_알려_준다():
    site, _ = example()
    site["measures"][0]["doors"]["왼쪽"]["opens"] = "90도넘게"
    p = agreement(site["measures"])
    assert len(p) == 1 and "'90도넘게'" in p[0] and "90도 넘게" in p[0]


def test_측정_기록이_세_개면_버리지_않고_알려_준다():
    site, _ = example()
    site["measures"].append(copy.deepcopy(site["measures"][0]))
    assert "3개" in agreement(site["measures"])[0]


def test_잰_방식이_다르면_정답으로_안_쓴다():
    site, _ = example()
    site["measures"][1]["room"]["measure_error"] = 30
    assert any("measure_error" in p for p in agreement(site["measures"]))
