"""판정기를 웹에서 부르는 서버 (#7).

    uvicorn arfit.api:app --reload      # 저장소 루트에서

- POST /judge            {product, room, placement} → verdict.json 그대로
- GET  /products         제품 찾기 (?maker=LG&q=G646) — 제품 DB(#9)
- GET  /products/{id}    product.json 하나
- POST /products         product.json 새로 넣기 (같은 id 가 있으면 409)
- PUT  /products/{id}    product.json 넣거나 바꾸기
- GET  /ar.usdz?req=     판정 결과를 아이폰 AR Quick Look 용 USDZ 로 (#33, usd-core 필요)
- /web/, /examples/      화면과 샘플 파일도 같이 내보낸다 — 화면과 API 가 같은 주소라 따로 설정할 게 없다

제품 DB 파일은 환경 변수 ARFIT_DB, 없으면 data/products.db. 켤 때 샘플 두 개와 extraction/products 의 제품 중 없는 것을 채운다.
"""

from __future__ import annotations

import base64
import json
import os
import pathlib
from collections import OrderedDict
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from .judge import judge
from .productdb import DEFAULT_PATH, AlreadyExists, ProductDB, check_product, make_id

REPO = pathlib.Path(__file__).resolve().parents[2]

_db: ProductDB | None = None


def get_db() -> ProductDB:
    # 처음 부를 때 한 번 연다. 테스트는 app.dependency_overrides 로 다른 DB 를 끼운다
    global _db
    if _db is None:
        _db = ProductDB(os.environ.get("ARFIT_DB", DEFAULT_PATH))
        _db.seed_samples()
        _db.seed_library()
    return _db


app = FastAPI(title="arfit 판정 API", description="가전이 들어가는지, 문을 끝까지 열 수 있는지 판정한다.")


class JudgeRequest(BaseModel):
    product: dict[str, Any] | str = Field(description="product.json 통째로, 또는 GET /products 의 id")
    room: dict[str, Any] = Field(description="room.json")
    placement: dict[str, Any] = Field(description='{"x": 1000, "y": 100, "rotation": 0} — x, y 는 제품 뒷면 왼쪽 모서리')

    model_config = {
        "json_schema_extra": {
            "examples": [{
                "product": "rm70f90",
                "room": {"walls": [[0, 0], [3200, 0], [3200, 2800], [0, 2800]],
                         "obstacles": [{"name": "식탁", "rect": [1400, 1242, 800, 700]}], "measure_error": 30},
                "placement": {"x": 1000, "y": 100, "rotation": 0},
            }]
        }
    }


def _find_product(db: ProductDB, key: str) -> dict:
    # id 로, 없으면 placement 의 product 칸처럼 모델명으로 와도 찾는다
    product = db.get(key)
    if product is None:
        raise HTTPException(404, f"제품 '{key}' 이 없습니다. GET /products 로 있는 제품을 찾아 보세요")
    return product


@app.exception_handler(RequestValidationError)
async def bad_body(request: Request, exc: RequestValidationError):
    # FastAPI 기본은 422 — 이슈 약속대로 400 과 이유 문장으로
    reasons = [f"{'.'.join(str(x) for x in e['loc'][1:]) or '몸통'}: {e['msg']}" for e in exc.errors()]
    return JSONResponse(status_code=400, content={"detail": "요청 모양이 맞지 않습니다", "reasons": reasons})


@app.get("/products", summary="제품 찾기")
def list_products(maker: str | None = None, q: str | None = None, db: ProductDB = Depends(get_db)):
    """maker 는 제조사(정확히), q 는 모델명의 일부. 둘 다 없으면 전부.
    human_checked 가 거짓이면 사람이 도면과 대조하기 전인 제품이다 (화면에서 "확인 전" 표시)."""
    return db.search(maker, q)


@app.get("/products/{pid}", summary="product.json 하나")
def get_product(pid: str, db: ProductDB = Depends(get_db)):
    return _find_product(db, pid)


@app.post("/products", summary="product.json 새로 넣기", status_code=201)
def post_product(product: dict[str, Any], id: str | None = None, db: ProductDB = Depends(get_db)):
    """새 제품만 넣는다. id 를 안 주면 모델명으로 만든다(소문자, 기호는 _).
    같은 id 가 이미 있으면 409 — 모르고 덮어쓰지 않도록. 바꾸려면 PUT /products/{id}."""
    try:
        check_product(product)
        return db.put(product, make_id(id or product["model"]), replace=False)
    except AlreadyExists as e:
        raise HTTPException(409, f"제품 '{e.args[0]}' 이 이미 있습니다. 바꾸려면 PUT /products/{e.args[0]}") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.put("/products/{pid}", summary="product.json 넣거나 바꾸기")
def put_product(pid: str, product: dict[str, Any], response: Response, db: ProductDB = Depends(get_db)):
    """이 id 로 넣는다. 없으면 새로 넣고 201, 있으면 바꾸고 200."""
    try:
        if make_id(pid) != pid:
            raise ValueError(f"id '{pid}' 는 소문자·숫자·_·- 만 쓸 수 있습니다 (예: {make_id(pid)})")
        check_product(product)
        existed = db.get_by_id(pid) is not None
        saved = db.put(product, pid)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    response.status_code = 200 if existed else 201
    return saved


def _judge(req: JudgeRequest, db: ProductDB) -> tuple[dict, dict]:
    """(product.json, verdict) — 판정기의 입력 오류는 400 으로"""
    product = _find_product(db, req.product) if isinstance(req.product, str) else req.product
    try:
        return product, judge(product, req.room, req.placement)
    except KeyError as e:
        raise HTTPException(400, f"필요한 칸이 없습니다: {e.args[0]}") from e
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from e


@app.post("/judge", summary="판정")
def post_judge(req: JudgeRequest, db: ProductDB = Depends(get_db)):
    return _judge(req, db)[1]


_ar_cache: OrderedDict[str, bytes] = OrderedDict()
AR_CACHE_SIZE = 32


@app.get("/ar.usdz", summary="판정 결과를 AR 파일(USDZ)로", response_class=Response,
         responses={200: {"content": {"model/vnd.usdz+zip": {}}}})
def ar_usdz(req: str, db: ProductDB = Depends(get_db)):
    """req = POST /judge 몸통 JSON 을 base64url 로 감싼 것.
    아이폰 Safari 의 AR Quick Look 은 링크를 누른 순간 GET 으로 파일을 받아야 해서, 판정 입력을 주소에 담는다.
    냉장고 본체(반투명 상자)와 문이 도는 영역(바닥 판, 판정 색)을 담는다. 원점은 냉장고 바닥 가운데."""
    if req in _ar_cache:
        _ar_cache.move_to_end(req)
        data = _ar_cache[req]
    else:
        try:
            body = JudgeRequest.model_validate(json.loads(base64.urlsafe_b64decode(req + "=" * (-len(req) % 4))))
        except (ValueError, ValidationError) as e:
            raise HTTPException(400, "req 를 읽지 못했습니다 — POST /judge 몸통 JSON 을 base64url 로 감싸 주세요") from e
        product, verdict = _judge(body, db)
        try:
            from .arscene import build_usdz
        except ImportError as e:
            raise HTTPException(503, "AR 파일을 만들 도구(usd-core)가 서버에 없습니다 — pip install usd-core") from e
        data = build_usdz(verdict, (product.get("body") or {}).get("height"))
        _ar_cache[req] = data
        if len(_ar_cache) > AR_CACHE_SIZE:
            _ar_cache.popitem(last=False)
    return Response(data, media_type="model/vnd.usdz+zip",
                    headers={"Content-Disposition": 'inline; filename="arfit.usdz"', "Cache-Control": "public, max-age=3600"})


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/web/")


for _name in ("web", "examples"):
    if (REPO / _name).is_dir():
        app.mount(f"/{_name}", StaticFiles(directory=REPO / _name, html=True), name=_name)
