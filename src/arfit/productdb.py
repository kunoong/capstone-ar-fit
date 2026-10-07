"""제품 DB (#9) — product.json 을 SQLite 파일 하나에 저장하고 찾는다.

product.json 은 칸을 쪼개지 않고 JSON 그대로 넣고, 찾을 때 쓰는 모델명·제조사·사람 확인 여부만 따로 칸을 둔다.

    python -m arfit.productdb import extraction/products            # product.json 파일·폴더 넣기
    python -m arfit.productdb import --extraction extraction/runs/X  # 추출 결과를 바꿔서 넣기
    python -m arfit.productdb list [--maker LG] [--q G646]
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime, timezone

from .convert import from_extraction
from .model import normalize

REPO = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_PATH = REPO / "data" / "products.db"
SAMPLES = REPO / "examples" / "samples"
LIBRARY = REPO / "extraction" / "products"     # 추출기가 만든 실제 판매 모델 product.json

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id            TEXT PRIMARY KEY,
    model         TEXT NOT NULL,
    maker         TEXT NOT NULL DEFAULT '',
    human_checked INTEGER NOT NULL DEFAULT 0,
    data          TEXT NOT NULL,
    updated_at    TEXT NOT NULL
)
"""


# 같은 회사를 여러 이름으로 적은 것 — 찾기용 maker 칸만 하나로 맞춘다 (product.json 원본은 그대로)
MAKER_ALIASES = {"samsung": "삼성", "삼성전자": "삼성", "samsung electronics": "삼성",
                 "lg": "LG", "lg전자": "LG", "엘지": "LG", "lg electronics": "LG"}


def canonical_maker(maker) -> str:
    text = str(maker or "").strip()
    return MAKER_ALIASES.get(text.lower(), text)


class AlreadyExists(Exception):
    """id 가 이미 있다 — 바꾸려면 put(replace=True)"""


def make_id(text: str) -> str:
    """모델명·파일 이름 → 주소에 쓰기 좋은 id (소문자, 글자·숫자·_·- 만. 한글도 글자)"""
    pid = re.sub(r"[^\w-]+", "_", text.strip().lower()).strip("_")
    if not pid:
        raise ValueError(f"'{text}' 로는 id 를 만들 수 없습니다")
    return pid


def check_product(product: dict) -> None:
    """저장해도 되는 product.json 인지 본다 — 판정기가 읽을 수 있고, 다시 JSON 으로 꺼낼 수 있어야 한다. 아니면 ValueError"""
    if not isinstance(product, dict):
        raise ValueError("product.json 은 {...} 모양이어야 합니다")
    if not isinstance(product.get("model"), str) or not product["model"].strip():
        raise ValueError("product.json 의 model 은 비어 있지 않은 글자여야 합니다")
    if not isinstance(product.get("maker") or "", str):
        raise ValueError("product.json 의 maker 는 글자여야 합니다")
    if not isinstance(product.get("provenance") or {}, dict):
        raise ValueError("product.json 의 provenance 는 {...} 모양이어야 합니다")
    # "no" 같은 글자를 bool() 로 바꾸면 참이 되어 "사람 확인됨"으로 저장된다 — 참/거짓만 받는다
    hc = (product.get("provenance") or {}).get("human_checked")
    if hc is not None and not isinstance(hc, bool):
        raise ValueError("provenance.human_checked 는 true 나 false 여야 합니다")
    # 판정기가 안 보는 칸이라도 NaN·무한대가 있으면 응답 JSON 을 못 만들어 꺼낼 때 500 이 된다
    try:
        json.dumps(product, allow_nan=False)
    except ValueError as e:
        raise ValueError("product.json 에 NaN·무한대가 들어 있습니다") from e
    try:
        normalize(product)
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        raise ValueError(f"판정기가 읽을 수 없는 product.json 입니다: {e}") from e


def summary(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "model": row["model"], "maker": row["maker"], "human_checked": bool(row["human_checked"])}


class ProductDB:
    def __init__(self, path: str | os.PathLike = DEFAULT_PATH):
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.execute(SCHEMA)

    @contextmanager
    def _connect(self):
        # 요청마다 새로 열고 닫는다 — 서버는 요청을 여러 스레드에서 처리하는데, sqlite 연결은 스레드끼리 나눠 쓰면 안 된다.
        # (sqlite3 연결의 with 는 commit 만 하고 닫지 않아서 직접 닫는다)
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    def put(self, product: dict, pid: str | None = None, replace: bool = True) -> dict:
        """넣기. 같은 id 가 있으면 replace 면 바꾸고, 아니면 AlreadyExists"""
        check_product(product)
        pid = make_id(pid or product["model"])
        checked = (product.get("provenance") or {}).get("human_checked") is True
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        sql = "INSERT INTO products (id, model, maker, human_checked, data, updated_at) VALUES (?, ?, ?, ?, ?, ?)"
        if replace:
            sql += (" ON CONFLICT(id) DO UPDATE SET model=excluded.model, maker=excluded.maker, "
                    "human_checked=excluded.human_checked, data=excluded.data, updated_at=excluded.updated_at")
        try:
            with self._connect() as con:
                con.execute(sql, (pid, product["model"], canonical_maker(product.get("maker")), int(checked),
                                  json.dumps(product, ensure_ascii=False, allow_nan=False), now))
        except sqlite3.IntegrityError as e:
            # 있는지 먼저 보고 넣으면 그 사이에 다른 요청이 넣을 수 있어서, DB 가 막은 것을 받는다
            raise AlreadyExists(pid) from e
        return {"id": pid, "model": product["model"], "maker": canonical_maker(product.get("maker")), "human_checked": checked}

    def get_by_id(self, pid: str) -> dict | None:
        with self._connect() as con:
            row = con.execute("SELECT data FROM products WHERE id = ?", (pid,)).fetchone()
        return None if row is None else json.loads(row["data"])

    def get(self, key: str) -> dict | None:
        """id 로, 없으면 모델명으로(대소문자 무시) 찾는다"""
        found = self.get_by_id(key)
        if found is not None:
            return found
        with self._connect() as con:
            row = con.execute("SELECT data FROM products WHERE lower(model) = lower(?) ORDER BY id LIMIT 1", (key,)).fetchone()
        return None if row is None else json.loads(row["data"])

    def search(self, maker: str | None = None, q: str | None = None) -> list[dict]:
        """제조사는 정확히(대소문자 무시), q 는 모델명·id 의 일부"""
        sql, args = "SELECT id, model, maker, human_checked FROM products WHERE 1=1", []
        if maker:
            sql += " AND lower(maker) = lower(?)"
            args.append(canonical_maker(maker))
        if q:
            sql += " AND (lower(model) LIKE ? ESCAPE '\\' OR id LIKE ? ESCAPE '\\')"
            pattern = "%" + re.sub(r"([%_\\])", r"\\\1", q.lower()) + "%"
            args += [pattern, pattern]
        with self._connect() as con:
            return [summary(r) for r in con.execute(sql + " ORDER BY maker, id", args)]

    def delete(self, pid: str) -> bool:
        with self._connect() as con:
            return con.execute("DELETE FROM products WHERE id = ?", (pid,)).rowcount > 0

    def count(self) -> int:
        with self._connect() as con:
            return con.execute("SELECT count(*) FROM products").fetchone()[0]

    def seed_samples(self) -> None:
        """examples/samples 의 샘플 제품 중 DB 에 없는 것을 넣는다 (화면이 쓰는 id: s836, rm70f90).
        이미 있으면 건드리지 않는다 — 누가 고쳐 넣은 것을 덮어쓰지 않도록"""
        for p in sorted(SAMPLES.glob("product_*.json")):
            pid = p.stem.removeprefix("product_")
            if self.get_by_id(pid) is None:
                self.put(json.loads(p.read_text(encoding="utf-8")), pid)

    def seed_library(self, folder: pathlib.Path = LIBRARY) -> int:
        """extraction/products 의 product.json 중 DB 에 없는 것을 넣는다 (id 는 모델명). 넣은 개수"""
        added = 0
        for p in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            try:
                self.put(json.loads(p.read_text(encoding="utf-8")), replace=False)
                added += 1
            except (AlreadyExists, ValueError, json.JSONDecodeError):
                pass
        return added


def _files(paths: list[str]) -> list[pathlib.Path]:
    out = []
    for p in map(pathlib.Path, paths):
        out += sorted(p.glob("*.json")) if p.is_dir() else [p]
    return out


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m arfit.productdb", description="제품 DB 에 넣고 찾기")
    ap.add_argument("--db", default=os.environ.get("ARFIT_DB", str(DEFAULT_PATH)), help="DB 파일 (기본 data/products.db)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import", help="product.json 파일·폴더를 넣는다")
    imp.add_argument("paths", nargs="+")
    imp.add_argument("--extraction", action="store_true", help="추출 결과 JSON 을 product.json 으로 바꿔서 넣는다")
    ls = sub.add_parser("list", help="찾기")
    ls.add_argument("--maker")
    ls.add_argument("--q")
    a = ap.parse_args(argv)

    db = ProductDB(a.db)
    if a.cmd == "import":
        ok = 0
        for f in _files(a.paths):
            try:
                raw = json.loads(f.read_text(encoding="utf-8"))
                product = from_extraction(raw, run=f.parent.name) if a.extraction else raw
                s = db.put(product)
                ok += 1
                print(f"넣음  {s['id']:<14} {s['maker']:<4} {f.name}")
            except (ValueError, KeyError, json.JSONDecodeError) as e:
                print(f"건너뜀 {f.name} — {e}")
        print(f"\n{ok}개 넣음, DB 에 모두 {db.count()}개 ({db.path})")
    else:
        rows = db.search(a.maker, a.q)
        for r in rows:
            print(f"{r['id']:<14} {r['maker']:<4} {r['model']:<16} {'확인됨' if r['human_checked'] else '확인 전'}")
        print(f"\n{len(rows)}개")


if __name__ == "__main__":
    main()
