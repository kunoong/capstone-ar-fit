import argparse
import csv
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "src"))

from arfit.convert import from_extraction


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="추출 결과 JSON 을 판정기가 먹는 product.json 으로 바꾼다")
    ap.add_argument("run", help="추출 결과 폴더 (예: runs/2026-09-28_claude_blind)")
    ap.add_argument("--out", default=str(ROOT / "products_pilot"))
    a = ap.parse_args()

    sources = {}
    with open(ROOT / "fixtures" / "sources.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sources[row["doc"]] = row["url"]

    run_dir = pathlib.Path(a.run)
    out = pathlib.Path(a.out)
    out.mkdir(exist_ok=True)
    for p in sorted(run_dir.glob("*.json")):
        ext = json.loads(p.read_text(encoding="utf-8"))
        key = ext["doc"].split("_", 1)[-1]
        product = from_extraction(ext, source=sources.get(key), run=run_dir.name)
        dest = out / f"{key}.json"
        dest.write_text(json.dumps(product, ensure_ascii=False, indent=1), encoding="utf-8")
        print(key, "→", dest.name, "| 추정값", len(product["provenance"]["defaults_used"]), "개")


if __name__ == "__main__":
    main()
