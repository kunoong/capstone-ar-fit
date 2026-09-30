import json
import pathlib

from arfit.finddrawing import find, lg_size, parse_lg, parse_samsung

REPO = pathlib.Path(__file__).resolve().parents[1]

LG_HTML = """
<img src="/kr/story/setup-guide/images/refrigerator/M516_01.png" alt="LG 디오스 Fit &amp; Max (M516) / 전면 도면. 제품 가로 835mm, 전체 높이 1,860mm이며">
<img src="/kr/story/setup-guide/images/refrigerator/M516_02.png" alt="LG 디오스 Fit &amp; Max (M516) / 평면 도면. 제품 본체 가로 835mm, 깊이 675mm이며">
<img src="/kr/story/setup-guide/images/refrigerator/2set_M516_Q405_01.png" alt="페어">
<img src="/kr/story/setup-guide/images/refrigerator/J825M_01.png" alt="LG 컨버터블 (J825M) / 전면">
"""
SS_HTML = """
<img class="guide-tabs__panel__cont__img pc" src="//images.samsung.com/g/rf85.jpg" alt="Bespoke 냉장고 4도어 프리스탠딩 RF85* 모델 단독 설치가이드 이미지입니다.">
<img class="guide-tabs__panel__cont__img pc" src="//images.samsung.com/g/rm_f91_f90.jpg" alt="Bespoke 냉장고 4도어 RM***91*, RM***90* 모델 단독 설치가이드">
<img class="guide-tabs__panel__cont__img pc" src="//images.samsung.com/g/rm70f90_d.jpg" alt="Bespoke 냉장고 4도어 RM70F90***D 모델 단독 설치가이드">
<img class="guide-tabs__panel__cont__img pc" src="//images.samsung.com/g/rr40.jpg" alt="1도어 키친핏 RR40*(냉장)/RZ34*(냉동) 모델">
<img class="guide-tabs__panel__cont__img pc" src="//images.samsung.com/g/pair.jpg" alt="키친핏 페어 설치가이드 냉장고 4도어(RM**F63*) + 김치플러스 4도어 (RK**F42*)">
<img class="guide-tabs__panel__cont__img pc" src="//images.samsung.com/g/infinite.jpg" alt="Infinite Line 냉장고 4도어 모델 단독 설치가이드">
<img class="guide-tabs__panel__cont__img pc" src="//images.samsung.com/g/rf85.jpg" alt="Bespoke 냉장고 4도어 프리스탠딩 RF85* 모델 단독 설치가이드 이미지입니다.">
"""
CATALOG = parse_lg(LG_HTML) + parse_samsung(SS_HTML)


def test_LG_는_모델_코드마다_도면_그림을_모으고_두_대_묶음은_뺀다():
    lg = {e["code"]: e for e in parse_lg(LG_HTML)}
    assert set(lg) == {"M516", "J825M"}
    assert [u.rsplit("/", 1)[1] for u in lg["M516"]["files"]] == ["M516_01.png", "M516_02.png"]
    assert lg["M516"]["size_mm"] == [835, 1860, 675]
    assert lg["J825M"]["size_mm"] is None


def test_LG_도면_설명에서_크기를_읽는다():
    assert lg_size(["제품 가로 595mm, 높이 1,860mm이며", "제품 본체 가로 595mm, 깊이 676mm이며"]) == [595, 1860, 676]


def test_삼성은_설명_속_모델_패턴만_쓰고_페어·패턴_없는_그림은_뺀다():
    ss = parse_samsung(SS_HTML)
    assert [e["patterns"] for e in ss] == [["RF85*"], ["RM***90*", "RM***91*"], ["RM70F90***D"], ["RR40*", "RZ34*"]]
    assert ss[0]["files"] == ["https://images.samsung.com/g/rf85.jpg"]


def test_모델명으로_찾는다():
    assert find("RF85C90J1AP", CATALOG)[0]["files"][0].endswith("rf85.jpg")
    assert find("M516GBB352", CATALOG)[0]["code"] == "M516"
    assert find("rz34c7805ap", CATALOG)[0]["files"][0].endswith("rr40.jpg")
    assert find("RF-85C 90J1AP", CATALOG)[0]["files"][0].endswith("rf85.jpg")


def test_여러_개가_맞으면_더_구체적인_패턴이_먼저다():
    hits = find("RM70F90M2D", CATALOG)
    assert [h["matched_by"] for h in hits] == ["RM70F90***D", "RM***90*,RM***91*"]


def test_없는_모델은_비슷한_것을_고르지_않는다():
    assert find("LFXS26973", CATALOG) == []
    assert find("RF84C90J1AP", CATALOG) == []
    assert find("M51", CATALOG) == []


def test_저장된_목록은_제조사_두_곳을_다_담고_있다():
    cat = json.loads((REPO / "extraction" / "fixtures" / "catalog.json").read_text(encoding="utf-8"))
    makers = {e["maker"] for e in cat["entries"]}
    assert makers == {"LG", "삼성"} and len(cat["entries"]) >= 40
