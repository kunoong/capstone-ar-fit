import argparse
import csv
import pathlib
import re
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
RAW = ROOT / "fixtures" / "raw"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
LG_REFERER = "https://www.lge.co.kr/story/setup-guide/refrigerator-installation-guide"


def expand(url: str) -> list[str]:
    m = re.search(r"\{01\.\.(\d+)\}", url)
    if m:
        return [url.replace(m.group(0), f"{i:02d}") for i in range(1, int(m.group(1)) + 1)]
    return [url]


def get(url: str, dest: pathlib.Path) -> None:
    headers = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "ko,en-US;q=0.9"}
    if "lge.co.kr" in url:
        headers["Referer"] = LG_REFERER
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        dest.write_bytes(r.read())


def main() -> None:
    ap = argparse.ArgumentParser(description="시험용 도면을 fixtures/raw/ 에 내려받는다")
    ap.add_argument("--set", default="pilot", choices=["pilot", "main"],
                    help="pilot: 1주차 5장(sources.csv), main: 본 시험 20장(sources_main.csv)")
    a = ap.parse_args()
    csv_name = "sources.csv" if a.set == "pilot" else "sources_main.csv"
    raw = RAW if a.set == "pilot" else RAW / "main"
    raw.mkdir(parents=True, exist_ok=True)
    with open(ROOT / "fixtures" / csv_name, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            names = row["files"].split(";")
            for url, name in zip(expand(row["url"]), names):
                dest = raw / name
                if dest.exists():
                    continue
                get(url, dest)
                print("받음", name, dest.stat().st_size)
                time.sleep(1)


if __name__ == "__main__":
    main()
