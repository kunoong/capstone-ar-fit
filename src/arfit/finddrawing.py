"""모델명 → 제조사 설치 도면 주소. 삼성·LG 한국 설치 가이드 페이지를 목록(catalog)으로 만들어 찾는다."""
from __future__ import annotations

import html
import re
from collections import defaultdict

LG_PAGE = "https://www.lge.co.kr/story/setup-guide/refrigerator-installation-guide"
LG_BASE = "https://www.lge.co.kr"
SAMSUNG_PAGE = "https://www.samsung.com/sec/buying-guide/"

_LG_IMG = re.compile(r'<img[^>]+src="(/kr/story/setup-guide/images/refrigerator/([A-Z]\d{3}[A-Z]?)_(\d{2})\.png)"[^>]*alt="([^"]*)"')
_SS_IMG = re.compile(r'<img class="guide-tabs__panel__cont__img pc" src="([^"]+)" alt="([^"]*)"')
# 삼성 이미지 설명 속 모델 패턴: RF85*, RM***91*, RS84D*50, RQ49C90X24* 처럼 R 로 시작하고 * 가 들어간 말
_SS_PATTERN = re.compile(r"\bR[A-Z0-9*]*\*[A-Z0-9*]*")


def _mm(text: str, pattern: str):
    m = re.search(pattern + r"\s*([\d,]+)\s*mm", text)
    return int(m.group(1).replace(",", "")) if m else None


def lg_size(alts: list[str]) -> list | None:
    """LG 도면 그림의 대체 글(alt)에 적힌 제품 가로·높이·깊이. 제조사가 도면을 글로 풀어 쓴 것이다."""
    text = " ".join(alts)
    w = _mm(text, r"제품 (?:본체 )?가로")
    h = _mm(text, r"(?:전체 )?높이")
    d = _mm(text, r"제품 (?:본체 )?가로\s*[\d,]+\s*mm,\s*깊이")
    return [w, h, d] if all(v is not None for v in (w, h, d)) else None


def parse_lg(page: str) -> list[dict]:
    """LG 설치 가이드: 모델 코드(M516 등)마다 도면 그림 여러 장. 두 대 묶음(2set_)은 뺀다."""
    files = defaultdict(dict)
    alts = defaultdict(list)
    for src, code, num, alt in _LG_IMG.findall(page):
        files[code][num] = LG_BASE + src
        alts[code].append(html.unescape(alt))
    return [{"maker": "LG", "code": code, "title": alts[code][0].split(" / ")[0], "size_mm": lg_size(alts[code]),
             "files": [files[code][n] for n in sorted(files[code])]} for code in sorted(files)]


def parse_samsung(page: str) -> list[dict]:
    """삼성 구매 가이드: 설명에 모델 패턴이 적힌 단독 설치 그림만 쓴다(패턴 없는 것·페어 설치는 뺀다)."""
    out, seen = [], set()
    for src, alt in _SS_IMG.findall(page):
        alt = html.unescape(alt)
        url = "https:" + src if src.startswith("//") else src
        if url in seen or "페어" in alt:
            continue
        seen.add(url)
        patterns = sorted(set(_SS_PATTERN.findall(alt)))
        if patterns:
            out.append({"maker": "삼성", "patterns": patterns, "title": alt, "files": [url]})
    return out


def _pattern_regex(p: str) -> re.Pattern:
    return re.compile("^" + ".*".join(re.escape(part) for part in p.split("*")))


def _literal(p: str) -> int:
    return len(p.replace("*", ""))


def find(model: str, catalog: list[dict]) -> list[dict]:
    """맞는 도면 후보를 구체적인 순서로 돌려준다. 없으면 빈 목록 — 추측해서 비슷한 걸 고르지 않는다."""
    m = re.sub(r"[\s-]", "", model).upper()
    hits = []
    for e in catalog:
        if e["maker"] == "LG" and m.startswith(e["code"]):
            hits.append((len(e["code"]), e["code"], e))
        elif e["maker"] == "삼성":
            best = max((_literal(p) for p in e["patterns"] if _pattern_regex(p).match(m)), default=0)
            if best:
                hits.append((best, ",".join(e["patterns"]), e))
    hits.sort(key=lambda h: (-h[0], h[1]))
    return [{**e, "matched_by": key, "specificity": score} for score, key, e in hits]
