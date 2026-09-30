import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "src"))

from arfit.finddrawing import find

SIZE_TOL_MM = 10


def size_check(item: dict, hit: dict) -> str:
    a, b = item.get("size_mm"), hit.get("size_mm")
    if not a or not b:
        return "비교 불가"
    diff = max(abs(x - y) for x, y in zip(a, b))
    return "맞음" if diff <= SIZE_TOL_MM else f"다름({diff:.0f}mm)"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="실제 모델명 목록으로 도면 찾기를 평가한다")
    ap.add_argument("models", help="{items: [{maker, model, size_mm, ...}]} JSON")
    ap.add_argument("--out", help="결과 JSON")
    a = ap.parse_args()
    items = json.loads(pathlib.Path(a.models).read_text(encoding="utf-8"))["items"]
    cat = json.loads((ROOT / "fixtures" / "catalog.json").read_text(encoding="utf-8"))["entries"]

    rows = []
    for it in items:
        hits = [h for h in find(it["model"], cat) if h["maker"] == it["maker"]]
        top = hits[0] if hits else None
        rows.append({"maker": it["maker"], "model": it["model"], "category": it.get("category"),
                     "found": bool(top), "matched_by": top and top["matched_by"],
                     "size": size_check(it, top) if top else "-"})

    for maker in ("LG", "삼성"):
        rs = [r for r in rows if r["maker"] == maker]
        if not rs:
            continue
        found = [r for r in rs if r["found"]]
        checked = [r for r in found if r["size"] != "비교 불가"]
        ok = [r for r in checked if r["size"] == "맞음"]
        print(f"\n## {maker}: {len(found)}/{len(rs)} 찾음 ({len(found) / len(rs) * 100:.0f}%)"
              + (f", 크기 대조 {len(ok)}/{len(checked)} 맞음" if checked else ""))
        for r in rs:
            mark = "찾음" if r["found"] else "없음"
            print(f"  {mark:3} {r['model']:16} {r['category'] or '':18} {r['matched_by'] or '':22} {r['size']}")
    if a.out:
        pathlib.Path(a.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
