import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "src"))

from extract import load_key

from arfit.autoextract import load_prompt
from arfit.finddrawing import find
from arfit.pipeline import DrawingNotFound, product_from_model

SIZE_TOL_MM = 10


def compare(product: dict, page_size: list | None) -> tuple[str, list]:
    """자동 추출한 본체 크기와 제조사 제품 페이지 크기(가로·높이·깊이)를 비교한다. 깊이는 전체·문 뺀 깊이 중 가까운 쪽."""
    b = product["body"]
    got = [b.get("width"), b.get("height"), b.get("depth_total")]
    if not page_size or None in got:
        return "비교 불가", got
    depths = [d for d in (b.get("depth_total"), b.get("depth_without_door")) if d is not None]
    diffs = [abs(got[0] - page_size[0]), abs(got[1] - page_size[1]), min(abs(d - page_size[2]) for d in depths)]
    worst = max(diffs)
    return ("맞음" if worst <= SIZE_TOL_MM else f"다름(최대 {worst:.0f}mm)"), got


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="실제 모델명 목록에서 도면이 있는 모델을 전부 자동 추출해 products/ 에 쌓는다")
    ap.add_argument("models", nargs="?", default=str(ROOT / "fixtures" / "find_eval_models.json"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    items = json.loads(pathlib.Path(a.models).read_text(encoding="utf-8"))["items"]
    cat = json.loads((ROOT / "fixtures" / "catalog.json").read_text(encoding="utf-8"))["entries"]
    todo = [it for it in items if find(it["model"], cat)]
    print(f"도면이 있는 모델 {len(todo)}/{len(items)}개")
    if a.dry_run:
        return
    if not load_key():
        sys.exit("ANTHROPIC_API_KEY 가 없습니다 (.env)")
    import anthropic

    client, prompt, total, rows = anthropic.Anthropic(), load_prompt(ROOT / "README.md"), 0.0, []
    by_drawing = {}  # 같은 도면(시리즈 공통)을 두 번 추출하지 않는다
    for it in todo:
        model = it["model"].upper()
        out = ROOT / "products" / f"{model}.json"
        drawing = find(model, cat)[0]["files"][0]
        if out.exists():
            product = json.loads(out.read_text(encoding="utf-8"))
        elif drawing in by_drawing:
            product = json.loads(json.dumps(by_drawing[drawing]))
            product["model"] = model
            product["provenance"]["cost_usd"] = 0.0
            product["provenance"]["shared_with"] = by_drawing[drawing]["model"]
            product["body"]["page_size_mm"] = it.get("size_mm")
            product["provenance"]["page_url"] = it.get("url")
            out.write_text(json.dumps(product, ensure_ascii=False, indent=1), encoding="utf-8")
        else:
            try:
                product = product_from_model(model, cat, client, prompt, ROOT / "fixtures" / "raw" / "found" / model,
                                             page_size=it.get("size_mm"), page_url=it.get("url"))
            except (DrawingNotFound, RuntimeError, ValueError, anthropic.APIStatusError, anthropic.APIConnectionError) as e:
                print(f"  {model:14} 실패: {e}")
                continue
            out.write_text(json.dumps(product, ensure_ascii=False, indent=1), encoding="utf-8")
            total += product["provenance"]["cost_usd"]
        by_drawing.setdefault(drawing, product)
        verdict, got = compare(product, it.get("size_mm"))
        rows.append({"model": model, "maker": it["maker"], "category": it.get("category"),
                     "page": it.get("size_mm"), "extracted": got, "result": verdict,
                     "doors": len(product["doors"]), "defaults": len(product["provenance"]["defaults_used"])})
        print(f"  {model:14} {verdict:14} 페이지 {it.get('size_mm')}  추출 {[round(x) if x else x for x in got]}")

    for maker in ("LG", "삼성"):
        rs = [r for r in rows if r["maker"] == maker]
        ok = [r for r in rs if r["result"] == "맞음"]
        cmp = [r for r in rs if r["result"] != "비교 불가"]
        print(f"\n{maker}: {len(rs)}개 추출, 크기 대조 {len(ok)}/{len(cmp)} 맞음")
    print(f"이번 실행 비용 약 ${total:.2f}")
    (ROOT / "fixtures" / "library_check.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
