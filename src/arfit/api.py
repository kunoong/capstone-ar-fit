"""판정기를 웹에서 부르는 서버 (#7).

    uvicorn arfit.api:app --reload      # 저장소 루트에서

- POST /judge            {product, room, placement} → verdict.json 그대로
- GET  /products         제품 찾기 (?maker=LG&q=G646) — 제품 DB(#9)
- GET  /products/{id}    product.json 하나
- POST /products         product.json 새로 넣기 (같은 id 가 있으면 409)
- PUT  /products/{id}    product.json 넣거나 바꾸기
- /web/, /examples/      화면과 샘플 파일도 같이 내보낸다 — 화면과 API 가 같은 주소라 따로 설정할 게 없다

제품 DB 파일은 환경 변수 ARFIT_DB, 없으면 data/products.db. 켤 때 샘플 두 개와 extraction/products 의 제품 중 없는 것을 채운다.
"""

from __future__ import annotations

import os
import pathlib
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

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


@app.post("/judge", summary="판정")
def post_judge(req: JudgeRequest, db: ProductDB = Depends(get_db)):
    product = _find_product(db, req.product) if isinstance(req.product, str) else req.product
    try:
        return judge(product, req.room, req.placement)
    except KeyError as e:
        raise HTTPException(400, f"필요한 칸이 없습니다: {e.args[0]}") from e
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from e


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/web/")


for _name in ("web", "examples"):
    if (REPO / _name).is_dir():
        app.mount(f"/{_name}", StaticFiles(directory=REPO / _name, html=True), name=_name)
