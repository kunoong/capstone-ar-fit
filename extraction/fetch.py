import csv
import pathlib
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
RAW = ROOT / "fixtures" / "raw"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
LG_REFERER = "https://www.lge.co.kr/story/setup-guide/refrigerator-installation-guide"


def expand(url: str) -> list[str]:
    if "{01..04}" in url:
        return [url.replace("{01..04}", f"{i:02d}") for i in range(1, 5)]
    return [url]


def get(url: str, dest: pathlib.Path) -> None:
    headers = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "ko,en-US;q=0.9"}
    if "lge.co.kr" in url:
        headers["Referer"] = LG_REFERER
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        dest.write_bytes(r.read())


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    with open(ROOT / "fixtures" / "sources.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            names = row["files"].split(";")
            for url, name in zip(expand(row["url"]), names):
                dest = RAW / name
                if dest.exists():
                    continue
                get(url, dest)
                print("받음", name, dest.stat().st_size)
                time.sleep(1)


if __name__ == "__main__":
    main()
