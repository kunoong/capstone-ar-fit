import json

from arfit import pagesize as ps


def test_세_숫자는_쉼표와_뒤에_붙은_값을_견딘다():
    assert ps.three_numbers("914 x 1,860 x 918") == [914, 1860, 918]
    assert ps.three_numbers("후면핸들 포함 : 912 x 1,853 x 930 mm / 미포함 : 912 x 1,853 x 916 mm") == [912, 1853, 930]
    assert ps.three_numbers("595 x 1,860") is None


def test_LG_사양표의_두_가지_이름표를_읽는다():
    assert ps.parse_lg("<dt>제품 크기 (WxHxD, mm)</dt><dd>666 x 900 x 612</dd>") == [666, 900, 612]
    assert ps.parse_lg("<dt>전체크기 (WxHxD, mm)</dt><dd>595 x 1,860 x 670 (핸들 제외)</dd>") == [595, 1860, 670]
    assert ps.parse_lg("<dt>용량</dt><dd>500L</dd>") is None


def test_LG_는_분류마다_주소를_시도하고_모델명이_있는_페이지만_믿는다():
    seen = []

    def get(url, headers=None):
        seen.append(url)
        if "kimchi-refrigerators/z509meef33" in url:
            return "<title>Z509MEEF33</title><dt>제품 크기 (WxHxD, mm)</dt><dd>835 x 1,787 x 730</dd>"
        if "/refrigerators/z509meef33" in url:
            return "<title>찾는 페이지가 없습니다</title><dt>제품 크기 (WxHxD, mm)</dt><dd>1 x 2 x 3</dd>"
        raise OSError("404")

    size, url = ps.lg_page_size("Z509MEEF33", get)
    assert size == [835, 1787, 730] and url.endswith("kimchi-refrigerators/z509meef33")
    assert len(seen) == 2


def _samsung_get(pages):
    def get(url, headers=None):
        if "goodsListMore" in url:
            cat = "36010000" if "36010000" in url else "36020000"
            page = int(url.split("page=")[1].split("&")[0])
            return json.dumps({"products": pages.get((cat, page), [])})
        gid = url.split("goodsIds=")[1]
        specs = {"G2": [{"dispNm2": "크기(가로 × 높이 × 깊이)", "specValue1": "912 x 1,853 x 930 mm"}], "G1": []}
        return json.dumps({"productsSpec": specs.get(gid, [])})
    return get


def test_삼성_목록은_쪽을_넘기며_모델명과_상품_번호를_모은다():
    full = [{"mdlCode": f"RX{i}", "goodsId": f"G{i}"} for i in range(2)]
    get = _samsung_get({("36010000", 1): full, ("36010000", 2): [{"mdlCode": "rm70f90m2d", "goodsId": "G1"},
                                                                 {"mdlCode": "RM70F90M2D", "goodsId": "G2"}],
                        ("36020000", 1): [{"mdlCode": "RQ58", "goodsId": "G9"}]})
    idx = ps.samsung_index(get, rows=2)
    assert idx["RM70F90M2D"] == ["G1", "G2"] and idx["RQ58"] == ["G9"] and "RX0" in idx


def test_삼성은_크기가_있는_상품_번호를_쓴다():
    get = _samsung_get({})
    size, url = ps.samsung_page_size("rm70f90m2d", {"RM70F90M2D": ["G1", "G2"]}, get)
    assert size == [912, 1853, 930] and url.endswith("G2")


def test_목록에_없는_모델은_비슷한_모델로_채우지_않는다():
    assert ps.page_size("삼성", "RP22C3111Z1", {"RP22C3111Z3": ["G2"]}, _samsung_get({})) == (None, None)
    assert ps.page_size("기타", "X") == (None, None)
