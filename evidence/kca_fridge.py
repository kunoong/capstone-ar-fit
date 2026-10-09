"""한국소비자원 피해구제 데이터에서 냉장고류 건수를 센다.

공공데이터포털 3040720 의 분기 파일을 모두 받아(data/kca/, git 에 안 올림)
사건번호로 중복을 지우고, 연도별·판매유형별·청구이유별로 센다.
결과는 evidence/kca_fridge.csv 와 화면 출력.

    uv run python evidence/kca_fridge.py            # 받은 파일이 있으면 다시 안 받음
    uv run python evidence/kca_fridge.py --refresh  # 다시 받기
"""

import argparse
import collections
import csv
import io
import pathlib
import re
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
RAW = ROOT.parent / "data" / "kca"
OUT = ROOT / "kca_fridge.csv"
BASE = "https://www.data.go.kr"
PK = "3040720"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"

FRIDGE = {"냉장고", "김치냉장고", "냉동고", "기타냉장·냉동기기"}
WASH = {"전기세탁기", "전기의류건조기", "식기세척기"}
# 실물을 안 보고 사는 경로
REMOTE = {"국내온라인거래", "모바일거래", "소셜커머스(쇼핑)", "TV홈쇼핑", "기타통신판매", "국제온라인거래", "전화권유판매"}
# 네 분기가 다 있는 연도만 비교에 쓴다 (2021 은 2분기 파일이 없다)
FULL_YEARS = [2022, 2023, 2024, 2025]


def http(url: str, data: dict | None = None) -> bytes:
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers={"User-Agent": UA})
    for attempt in range(4):  # 포털이 연달아 받으면 가끔 끊는다
        time.sleep(1 + attempt * 10)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except OSError:
            if attempt == 3:
                raise


def download(refresh: bool) -> None:
    """현재 파일과 '주기성 과거 데이터' 목록의 CSV 를 모두 받는다."""
    RAW.mkdir(parents=True, exist_ok=True)
    page = http(f"{BASE}/data/{PK}/fileData.do").decode("utf-8", "replace")
    files = []  # (이름, atchFileId, fileDetailSn)
    m = re.search(r"fileDownload\.do\?atchFileId=(FILE_\d+)&fileDetailSn=(\d+)", page)
    files.append(("current", m.group(1), m.group(2)))
    detail_pk = re.search(r'name="publicDataDetailPk" value="([^"]+)"', page).group(1)
    hist = http(f"{BASE}/tcs/dss/selectHistAndCsvData.do", {"publicDataPk": PK, "publicDataDetailPk": detail_pk}).decode("utf-8", "replace")
    for pk, sn, title in re.findall(r'data-public-pk="([^"]+)"\s*data-public-detail-sn="(\d+)">\s*([^<]+?)\s*</a>', hist):
        mark = RAW / f"{pk.split(':')[-1]}_{sn}.id"  # 과거 목록 → 파일 id 를 기억해 두고 다시 안 묻는다
        if mark.exists() and not refresh:
            files.append((title, *mark.read_text().split()))
            continue
        pop = http(f"{BASE}/tcs/dss/selectDpkDetailInfo.do", {"publicDataDetailPk": pk, "publicDataHistSn": sn}).decode("utf-8", "replace")
        m = re.search(r"fn_fileDataDown\('\d+', '[^']+', '(FILE_\d+)', '(\d+)', '(?:csv|CSV)'\)", pop)
        if m:  # 2015년 등 일부는 CSV 가 없다(xlsx 등) — 건너뛴다
            files.append((title, m.group(1), m.group(2)))
            mark.write_text(f"{m.group(1)} {m.group(2)}")
    for title, fid, sn in files:
        dest = RAW / f"{fid}_{sn}.csv"
        if dest.exists() and not refresh and title != "current":
            continue
        dest.write_bytes(http(f"{BASE}/cmm/cmm/fileDownload.do?atchFileId={fid}&fileDetailSn={sn}&insertDataPrcus=N"))
        print("받음", title, dest.name)


def load() -> list[tuple]:
    """(연도, 분기, 물품, 판매유형, 청구이유). 파일마다 열 이름·날짜 형식이 달라 이름 일부로 찾는다."""
    by_case, no_case = {}, []
    for f in sorted(RAW.glob("*.csv")):
        rd = csv.reader(io.StringIO(f.read_bytes().decode("cp949")))
        hdr = next(rd)
        i_case, i_date, i_item, i_ch, i_rs = (
            next((i for i, h in enumerate(hdr) if key in h), None) for key in ("사건번호", "접수일", "물품", "판매", "청구이유")
        )
        for r in rd:
            if len(r) < len(hdr):
                continue
            d = r[i_date]
            if m := re.match(r"(\d{4})-(\d{2})", d):
                y, q = int(m.group(1)), (int(m.group(2)) - 1) // 3 + 1
            elif m := re.match(r"(\d{4})년 (\d)분기", d):
                y, q = int(m.group(1)), int(m.group(2))
            else:
                continue
            rec = (y, q, r[i_item].strip(), r[i_ch].strip() if i_ch is not None else "", r[i_rs].strip())
            if i_case is None:  # 최신 분기 파일엔 사건번호가 없다 — 다른 파일과 겹치지 않는다
                no_case.append(rec)
            else:
                by_case[r[i_case]] = rec  # 같은 사건이 두 파일에 있으면 하나만
    return list(by_case.values()) + no_case


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    download(args.refresh)
    rows = load()

    quarters = collections.defaultdict(set)
    for r in rows:
        quarters[r[0]].add(r[1])
    years = sorted(y for y in quarters if y >= 2022)

    out = []
    for y in years:
        ys = [r for r in rows if r[0] == y]
        fr = [r for r in ys if r[2] in FRIDGE]
        remote = sum(r[3] in REMOTE for r in fr)
        out.append({"연도": y, "분기": "".join(map(str, sorted(quarters[y]))), "전체": len(ys), "냉장고류": len(fr),
                    "세탁기·건조기·식기세척기": sum(r[2] in WASH for r in ys), "냉장고류_비대면": remote,
                    "냉장고류_비대면_비율": f"{remote / len(fr):.3f}" if fr else ""})
    with OUT.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    for o in out:
        print(o)

    fr = [r for r in rows if r[0] in FULL_YEARS and r[2] in FRIDGE]
    allr = [r for r in rows if r[0] in FULL_YEARS]
    print(f"\n{FULL_YEARS[0]}~{FULL_YEARS[-1]} 냉장고류 {len(fr)}건", dict(collections.Counter(r[2] for r in fr)))
    for name, rs in [("냉장고류", fr), ("전체", allr)]:
        print(f"\n청구이유 {name} (n={len(rs)})")
        for k, v in collections.Counter(r[4] for r in rs).most_common(8):
            print(f"  {k}  {v}  {v / len(rs) * 100:.1f}%")


if __name__ == "__main__":
    main()
