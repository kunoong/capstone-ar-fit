import argparse
import csv
import datetime
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parent
sys.path.insert(0, str(REPO / "src"))

from arfit.autoextract import MODEL, extract, load_prompt, request


def load_key() -> bool:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return True
    env = REPO / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "ANTHROPIC_API_KEY" and v.strip():
                os.environ["ANTHROPIC_API_KEY"] = v.strip().strip('"').strip("'")
                return True
    return False


def documents(set_name: str) -> list[tuple[str, str, list[pathlib.Path]]]:
    csv_name, raw = ("sources.csv", ROOT / "fixtures" / "raw") if set_name == "pilot" else \
        ("sources_main.csv", ROOT / "fixtures" / "raw" / "main")
    out = []
    with open(ROOT / "fixtures" / csv_name, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            files = [raw / n for n in row["files"].split(";")]
            prefix = files[0].name.split("_", 1)[0]
            out.append((row["doc"], f"{prefix}_{row['doc']}", files))
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="도면을 Claude API 로 읽어 추출 JSON 을 만든다 (프롬프트는 README 의 것)")
    ap.add_argument("--set", default="main", choices=["pilot", "main"])
    ap.add_argument("--docs", nargs="*", help="이 문서만 (예: rf90 M516)")
    ap.add_argument("--out", help="결과 폴더 (기본: runs/<오늘>_<모델>_auto)")
    ap.add_argument("--dry-run", action="store_true", help="API 를 부르지 않고 무엇을 보낼지만 보여 준다")
    a = ap.parse_args()

    out = pathlib.Path(a.out) if a.out else ROOT / "runs" / f"{datetime.datetime.now().astimezone():%Y-%m-%d}_{MODEL}_auto"
    prompt = load_prompt(ROOT / "README.md")
    docs = [d for d in documents(a.set) if not a.docs or d[0] in a.docs]
    missing = [str(f) for _, _, fs in docs for f in fs if not f.exists()]
    if missing:
        sys.exit(f"도면 파일이 없습니다 — 먼저 python extraction/fetch.py --set {a.set}\n  " + "\n  ".join(missing[:5]))

    if a.dry_run:
        for key, doc, files in docs:
            req = request(files, prompt)
            size = sum(f.stat().st_size for f in files)
            print(f"{key:8} {doc:12} 파일 {len(files)}개 {size / 1e6:.2f}MB → 블록 {len(req['messages'][0]['content'])}개")
        print(f"\n모델 {MODEL}, 저장 위치 {out}")
        return

    if not load_key():
        sys.exit("ANTHROPIC_API_KEY 가 없습니다. 저장소 맨 위의 .env 에 ANTHROPIC_API_KEY=sk-ant-... 한 줄을 넣어 주세요 (.env 는 git 에 안 올라감)")
    import anthropic

    client = anthropic.Anthropic()
    out.mkdir(parents=True, exist_ok=True)
    total = 0.0
    for key, doc, files in docs:
        dest = out / f"blind_{doc}.json"
        if dest.exists():
            print(f"{key:8} 이미 있음 — 건너뜀")
            continue
        try:
            rec = extract(client, files, prompt, doc)
        except (RuntimeError, anthropic.APIStatusError, anthropic.APIConnectionError) as e:
            print(f"{key:8} 실패: {e}")
            continue
        dest.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        total += rec["_run"]["usd"]
        print(f"{key:8} 완료  입력 {rec['_run']['input_tokens']:>6} 출력 {rec['_run']['output_tokens']:>5} 토큰  ${rec['_run']['usd']:.3f}")
    print(f"\n이번 실행 비용 약 ${total:.2f} → {out}")


if __name__ == "__main__":
    main()
