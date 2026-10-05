"""모델명 하나 → product.json. 도면 찾기(finddrawing) → 받기 → 자동 추출(autoextract) → 변환(convert)."""
from __future__ import annotations

import pathlib
import urllib.request

from .autoextract import extract
from .convert import from_extraction
from .finddrawing import find

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
LG_REFERER = "https://www.lge.co.kr/story/setup-guide/refrigerator-installation-guide"


class DrawingNotFound(LookupError):
    """제조사 설치 도면을 못 찾음. 비슷한 모델로 추측하지 않고 사용자에게 도면을 받는다."""


def download(url: str, dest: pathlib.Path) -> None:
    headers = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "ko,en-US;q=0.9"}
    if "lge.co.kr" in url:
        headers["Referer"] = LG_REFERER
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        dest.write_bytes(r.read())


def fetch_drawing(model: str, catalog: list[dict], folder: pathlib.Path) -> tuple[dict, list[pathlib.Path]]:
    hits = find(model, catalog)
    if not hits:
        raise DrawingNotFound(f"{model}: 제조사 설치 도면을 못 찾았습니다 — 도면을 직접 올려 주세요")
    top = hits[0]
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for i, url in enumerate(top["files"], 1):
        f = folder / f"{i:02d}{pathlib.Path(url).suffix}"
        if not f.exists():
            download(url, f)
        files.append(f)
    return top, files


def product_from_model(model: str, catalog: list[dict], client, prompt: str, folder: pathlib.Path,
                       page_size: list | None = None, page_url: str | None = None) -> dict:
    """모델명으로 도면을 찾아 받고 자동 추출해 product.json 을 돌려준다. 비용·근거는 provenance 에 남긴다.

    page_size 는 제조사 제품 페이지의 [가로, 높이, 깊이] mm. 주면 판정기가 도면과 비교해 큰 값을 쓴다.
    """
    name = model.strip().upper()
    hit, files = fetch_drawing(name, catalog, folder)
    rec = extract(client, files, prompt, name)
    rec["model"] = name
    product = from_extraction(rec, source=hit["files"][0], run=f"자동 추출 {rec['_run']['model']}")
    product["maker"] = product.get("maker") or hit["maker"]
    product["provenance"].update({
        "drawing_files": hit["files"],
        "matched_by": hit["matched_by"],
        "cost_usd": rec["_run"]["usd"],
    })
    if page_size:
        product["body"]["page_size_mm"] = list(page_size)
        product["provenance"]["page_url"] = page_url
    return product
