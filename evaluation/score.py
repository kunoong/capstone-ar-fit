import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parent
sys.path.insert(0, str(REPO / "src"))

from arfit.evaluate import agreement, load_site, score_site, summarize


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="실측 자리마다 판정기를 돌려 줄자 정답과 비교한다")
    ap.add_argument("--sites", default=str(ROOT / "sites"))
    ap.add_argument("--with-example", action="store_true", help="_예시 자리도 넣는다 (스크립트 확인용)")
    ap.add_argument("--out", help="결과 JSON 을 저장할 파일")
    a = ap.parse_args()

    results, skipped = [], []
    for d in sorted(pathlib.Path(a.sites).iterdir()):
        if not d.is_dir() or (d.name.startswith("_") and not a.with_example):
            continue
        site = load_site(d)
        problems = agreement(site["measures"])
        if problems:
            skipped.append({"site": site["site"], "이유": problems})
            continue
        if not site.get("product"):
            skipped.append({"site": site["site"], "이유": [f"제품 도면이 아직 없다 (모델 {site.get('model')})"]})
            continue
        product = json.loads((REPO / site["product"]).read_text(encoding="utf-8"))
        results.append(score_site(site, product))

    for s in results:
        print(f"\n## {s['site']} — 판정: {s['overall']} (설치 여유 {s['설치 여유']}, 채점 안 함)")
        for r in s["rows"]:
            print(f"  {r['결과']:5} | {r['항목']} | 실제 {r['실제']} / 판정 {r['판정']}")
    for s in skipped:
        print(f"\n## {s['site']} — 채점에서 뺌")
        for p in s["이유"]:
            print(f"  - {p}")

    summary = summarize(results)
    print("\n## 요약")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if a.out:
        pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(a.out).write_text(json.dumps({"summary": summary, "sites": results, "skipped": skipped},
                                                  ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
