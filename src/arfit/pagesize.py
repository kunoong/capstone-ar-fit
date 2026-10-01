"""모델명 → 제조사 제품 페이지의 크기(가로·높이·깊이 mm). 도면과 비교해 큰 값을 쓰는 데 쓴다(#42).

- LG: 제품 페이지 주소가 모델명으로 정해진다 (lge.co.kr/<분류>/<소문자 모델명>). 사양표의 "제품 크기 (WxHxD, mm)"
- 삼성: 주소를 모델명만으로 만들 수 없어, 분류 목록 API 로 모델명 → 상품 번호(goodsId)를 찾고 사양 API 로 크기를 읽는다
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
LG_CATEGORIES = ["refrigerators", "kimchi-refrigerators", "convertible-refrigerators"]
SAMSUNG_CATEGORIES = {"36010000": "냉장고", "36020000": "김치냉장고"}
SAMSUNG_LIST = "https://www.samsung.com/sec/cxhr/pf/goodsListMore"
SAMSUNG_SPEC = "https://www.samsung.com/sec/xhr/pf/compGoodsSpecList"

# "제품 크기 (WxHxD, mm)", "전체크기 (WxHxD, mm)" 둘 다 있다
_LG_SIZE = re.compile(r"<dt>[^<]*크기\s*\(\s*W\s*x\s*H\s*x\s*D[^<]*</dt>\s*<dd>([^<]*)</dd>")


def _get(url: str, headers: dict | None = None) -> str:
    h = {"User-Agent": UA, "Accept-Language": "ko,en-US;q=0.9", **(headers or {})}
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60) as r:
        return r.read().decode("utf-8", errors="replace")


def three_numbers(text: str) -> list[int] | None:
    """'914 x 1,860 x 918' → [914, 1860, 918]. 앞의 세 숫자만 쓴다(뒤에 '후면핸들 미포함' 값이 이어져도)."""
    nums = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text)]
    return nums[:3] if len(nums) >= 3 else None


def parse_lg(page: str) -> list[int] | None:
    m = _LG_SIZE.search(page)
    return three_numbers(m.group(1)) if m else None


def parse_samsung_spec(data: dict) -> list[int] | None:
    for item in data.get("productsSpec") or []:
        name = item.get("dispNm2") or ""
        if "크기" in name and ("가로" in name or "W" in name):
            return three_numbers(item.get("specValue1") or "")
    return None


def lg_page_size(model: str, get=_get) -> tuple[list[int] | None, str | None]:
    slug = model.strip().lower()
    for cat in LG_CATEGORIES:
        url = f"https://www.lge.co.kr/{cat}/{slug}"
        try:
            page = get(url)
        except OSError:
            continue
        size = parse_lg(page)
        if size and slug in page.lower():
            return size, url
    return None, None


def samsung_index(get=_get, rows: int = 200) -> dict[str, list[str]]:
    """삼성 냉장고·김치냉장고 분류의 모델명 → 상품 번호 목록. 한 모델에 상품 번호가 여럿일 수 있다(구독 상품 등)."""
    index: dict[str, list[str]] = {}
    for cat in SAMSUNG_CATEGORIES:
        page = 1
        while True:
            q = urllib.parse.urlencode({"dispClsfNo": cat, "page": page, "offset": (page - 1) * rows, "rows": rows,
                                        "sortType": "", "searchFilter": "", "soldOutExceptYn": "N"})
            data = json.loads(get(f"{SAMSUNG_LIST}?{q}", {"X-Requested-With": "XMLHttpRequest"}))
            products = data.get("products") or []
            for p in products:
                code = (p.get("mdlCode") or "").upper()
                if code and p.get("goodsId") not in index.setdefault(code, []):
                    index[code].append(p["goodsId"])
            if len(products) < rows:
                break
            page += 1
    return index


def samsung_page_size(model: str, index: dict[str, list[str]], get=_get) -> tuple[list[int] | None, str | None]:
    for goods_id in index.get(model.strip().upper(), []):
        data = json.loads(get(f"{SAMSUNG_SPEC}?goodsIds={goods_id}", {"X-Requested-With": "XMLHttpRequest"}))
        size = parse_samsung_spec(data)
        if size:
            return size, f"{SAMSUNG_SPEC}?goodsIds={goods_id}"
    return None, None


def page_size(maker: str, model: str, samsung_goods: dict | None = None, get=_get) -> tuple[list[int] | None, str | None]:
    """제조사에 맞게 제품 페이지 크기를 가져온다. 못 찾으면 (None, None) — 비슷한 모델 값으로 채우지 않는다."""
    if maker == "LG":
        return lg_page_size(model, get)
    if maker == "삼성":
        return samsung_page_size(model, samsung_goods if samsung_goods is not None else samsung_index(get), get)
    return None, None
