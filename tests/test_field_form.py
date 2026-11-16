"""실측 기록 화면(web/field.html)이 만든 파일이 채점 코드(evaluate.py)를 통과하는지.

tests/fixtures/field/S99/ 의 세 파일은 그 화면을 휴대폰 크기(390×844)로 열어 두 사람 몫을 채우고
"측정 기록 내려받기"·"site.json 내려받기"로 받은 그대로다(값은 가짜). 화면이 만드는 모양이 바뀌면 다시 받아 넣는다.
"""
import copy
import json
import pathlib
import shutil

import pytest

from arfit.evaluate import DOOR_TRUTH, agreement, load_site, merged, score_site

REPO = pathlib.Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests" / "fixtures" / "field" / "S99"
EXAMPLE = REPO / "evaluation" / "sites" / "_예시"
WEB = REPO / "web"


@pytest.fixture
def site():
    return load_site(FIXTURE)


def test_화면이_만든_기록은_예시와_같은_모양이다(site):
    ex = load_site(EXAMPLE)
    assert len(site["measures"]) == 2
    for m in site["measures"]:
        assert list(m) == list(ex["measures"][0])           # 칸 이름과 순서까지 같다 (+ spot_width)
        assert set(m["room"]) == set(ex["measures"][0]["room"])
        assert m["spot_width"] > 0
    assert {k for k in site if k not in ("measures", "dir")} == {k for k in ex if k not in ("measures", "dir")}
    assert site["product"] is None and site["knew_before_buying"] == "몰랐음"


def test_조금_다르게_잰_두_사람은_통과하고_평균으로_판정된다(site):
    a, b = site["measures"]
    assert a["measurer"] != b["measurer"]
    assert a["room"]["obstacles"][1]["rect"] != b["room"]["obstacles"][1]["rect"]   # 실제로 다르게 적었다
    assert agreement(site["measures"]) == []
    m = merged(site["measures"])
    assert m["placement"]["x"] == (a["placement"]["x"] + b["placement"]["x"]) / 2


def test_채점까지_돈다(site):
    product = json.loads((REPO / "examples" / "samples" / "product_s836.json").read_text(encoding="utf-8"))
    r = score_site(site, product)
    assert r["rows"][0]["항목"] == "본체"
    assert len(r["rows"]) == 1 + len(site["measures"][0]["doors"])


def test_25mm_다르면_정답으로_안_쓴다(site):
    s = copy.deepcopy(site)
    s["measures"][1]["room"]["obstacles"][1]["rect"][0] += 25
    problems = agreement(s["measures"])
    assert len(problems) == 1 and "식탁 x" in problems[0]


def test_문_답이_틀리면_정답으로_안_쓴다(site):
    s = copy.deepcopy(site)
    s["measures"][0]["doors"]["왼쪽"]["opens"] = "90도 넘음"
    problems = agreement(s["measures"])
    assert problems and "왼쪽" in problems[0] and "90도 넘게" in problems[0]


def test_폴더째_score_와_같은_방법으로_읽힌다(site, tmp_path):
    d = tmp_path / "S99"
    shutil.copytree(FIXTURE, d)
    assert agreement(load_site(d)["measures"]) == []


def test_화면의_답_목록은_채점_코드와_같다():
    js = (WEB / "field.js").read_text(encoding="utf-8")
    html = (WEB / "field.html").read_text(encoding="utf-8")
    for answer in DOOR_TRUTH:
        assert f'"{answer}"' in js
    assert 'src="field.js"' in html and 'type="module"' not in html   # 파일로 열어도 돌아가야 한다
    for word in ("주소", "연락처"):
        assert f'id="{word}' not in html
