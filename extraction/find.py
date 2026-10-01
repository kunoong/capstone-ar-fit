import argparse
import datetime
import json
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parent
sys.path.insert(0, str(REPO / "src"))

from fetch import LG_REFERER, UA

from arfit.autoextract import load_prompt
from arfit.finddrawing import LG_PAGE, SAMSUNG_PAGE, find, parse_lg, parse_samsung
from arfit.pipeline import fetch_drawing, product_from_model

CATALOG = ROOT / "fixtures" / "catalog.json"
SAMSUNG_GOODS = ROOT / "fixtures" / "samsung_goods.json"
FOUND = ROOT / "fixtures" / "raw" / "found"


def page(url: str) -> str:
    headers = {"User-Agent": UA, "Accept-Language": "ko,en-US;q=0.9"}
    if "lge.co.kr" in url:
        headers["Referer"] = LG_REFERER
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        return r.read().decode("utf-8", errors="replace")


def samsung_goods(refresh_now: bool) -> dict:
    """삼성 모델명 → 상품 번호 목록 (제품 페이지 크기용). 목록 API 가 40초쯤 걸려 저장해 두고 쓴다."""
    from arfit.pagesize import samsung_index
    if refresh_now or not SAMSUNG_GOODS.exists():
        idx = samsung_index()
        SAMSUNG_GOODS.write_text(json.dumps({"made": f"{datetime.datetime.now().astimezone():%Y-%m-%d}", "goods": idx},
                                            ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"삼성 상품 목록을 새로 만들었습니다: {len(idx)}개 모델")
        return idx
    return json.loads(SAMSUNG_GOODS.read_text(encoding="utf-8"))["goods"]


def refresh() -> dict:
    lg, ss = parse_lg(page(LG_PAGE)), parse_samsung(page(SAMSUNG_PAGE))
    cat = {"made": f"{datetime.datetime.now().astimezone():%Y-%m-%d}", "sources": [LG_PAGE, SAMSUNG_PAGE],
           "entries": lg + ss}
    CATALOG.write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"목록을 새로 만들었습니다: LG {len(lg)}개, 삼성 {len(ss)}개 → {CATALOG.relative_to(REPO)}")
    return cat


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="냉장고 모델명으로 제조사 설치 도면을 찾는다 (삼성·LG 한국)")
    ap.add_argument("models", nargs="*", help="모델명 (예: RF85C90J1AP M876GBB231)")
    ap.add_argument("--refresh", action="store_true", help="제조사 페이지를 다시 읽어 목록을 새로 만든다")
    ap.add_argument("--download", action="store_true", help="찾은 도면을 fixtures/raw/found/<모델>/ 에 받는다")
    ap.add_argument("--extract", action="store_true", help="받은 도면을 자동 추출해 products/<모델>.json 까지 만든다 (API 비용)")
    a = ap.parse_args()

    cat = refresh() if a.refresh or not CATALOG.exists() else json.loads(CATALOG.read_text(encoding="utf-8"))
    for model in a.models:
        hits = find(model, cat["entries"])
        if not hits:
            print(f"\n{model}: 도면을 못 찾았습니다 — 제조사 도면을 직접 올려 주세요 (비슷한 모델로 추측하지 않습니다)")
            continue
        top = hits[0]
        print(f"\n{model}: {top['maker']} · {top['title'][:60]}")
        print(f"  맞춘 근거 {top['matched_by']} · 그림 {len(top['files'])}장")
        for u in top["files"]:
            print(f"  {u}")
        if len(hits) > 1:
            print(f"  (다른 후보 {len(hits) - 1}개: {', '.join(h['matched_by'] for h in hits[1:4])})")
        if not (a.download or a.extract):
            continue
        dest = FOUND / model.upper()
        if not a.extract:
            fetch_drawing(model, cat["entries"], dest)
            print(f"  받음 → {dest.relative_to(REPO)}")
            continue
        from extract import load_key
        if not load_key():
            sys.exit("ANTHROPIC_API_KEY 가 없습니다 (.env)")
        import anthropic

        from arfit.pagesize import page_size
        size, size_url = page_size(top["maker"], model, samsung_goods(a.refresh) if top["maker"] == "삼성" else None)
        print(f"  제품 페이지 크기 {size or '못 가져옴 — 도면 크기만 씀'}")
        product = product_from_model(model, cat["entries"], anthropic.Anthropic(), load_prompt(ROOT / "README.md"), dest,
                                     page_size=size, page_url=size_url)
        out = ROOT / "products" / f"{model.upper()}.json"
        out.write_text(json.dumps(product, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  자동 추출 ${product['provenance']['cost_usd']:.3f} → {out.relative_to(REPO)}")

if __name__ == "__main__":
    main()
