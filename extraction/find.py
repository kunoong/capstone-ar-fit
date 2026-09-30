import argparse
import datetime
import json
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parent
sys.path.insert(0, str(REPO / "src"))

from fetch import LG_REFERER, UA, get

from arfit.finddrawing import LG_PAGE, SAMSUNG_PAGE, find, parse_lg, parse_samsung

CATALOG = ROOT / "fixtures" / "catalog.json"
FOUND = ROOT / "fixtures" / "raw" / "found"


def page(url: str) -> str:
    headers = {"User-Agent": UA, "Accept-Language": "ko,en-US;q=0.9"}
    if "lge.co.kr" in url:
        headers["Referer"] = LG_REFERER
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        return r.read().decode("utf-8", errors="replace")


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
        dest.mkdir(parents=True, exist_ok=True)
        files = []
        for i, u in enumerate(top["files"], 1):
            f = dest / f"{i:02d}{pathlib.Path(u).suffix}"
            if not f.exists():
                get(u, f)
            files.append(f)
        print(f"  받음 → {dest.relative_to(REPO)}")
        if a.extract:
            from extract import load_key
            if not load_key():
                sys.exit("ANTHROPIC_API_KEY 가 없습니다 (.env)")
            import anthropic

            from arfit.autoextract import extract, load_prompt
            from arfit.convert import from_extraction
            rec = extract(anthropic.Anthropic(), files, load_prompt(ROOT / "README.md"), model.upper())
            rec["model"] = model.upper()
            product = from_extraction(rec, source=top["files"][0], run="find.py --extract")
            out = ROOT / "products" / f"{model.upper()}.json"
            out.write_text(json.dumps(product, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"  자동 추출 ${rec['_run']['usd']:.3f} → {out.relative_to(REPO)}")


if __name__ == "__main__":
    main()
