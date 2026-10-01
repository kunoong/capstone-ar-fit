"""판정기를 웹에서 부르는 서버 (#7).

    uvicorn arfit.api:app --reload      # 저장소 루트에서

- POST /judge            {product, room, placement} → verdict.json 그대로
- GET  /products         제품 목록 (지금은 examples/samples/product_*.json, 나중에 DB #9)
- GET  /products/{id}    product.json 하나
- /web/, /examples/      화면과 샘플 파일도 같이 내보낸다 — 화면과 API 가 같은 주소라 따로 설정할 게 없다
"""

from __future__ import annotations

import json
import pathlib
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .judge import judge

REPO = pathlib.Path(__file__).resolve().parents[2]
SAMPLES = REPO / "examples" / "samples"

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


def _products() -> dict[str, dict]:
    # 파일 이름 product_s836.json → id "s836"
    return {p.stem.removeprefix("product_"): json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(SAMPLES.glob("product_*.json"))}


def _find_product(key: str) -> dict:
    products = _products()
    if key in products:
        return products[key]
    # placement 의 product 칸처럼 모델명으로 와도 찾는다
    for p in products.values():
        if p.get("model") == key:
            return p
    raise HTTPException(404, f"제품 '{key}' 이 없습니다. 있는 제품: {', '.join(products)}")


@app.exception_handler(RequestValidationError)
async def bad_body(request: Request, exc: RequestValidationError):
    # FastAPI 기본은 422 — 이슈 약속대로 400 과 이유 문장으로
    reasons = [f"{'.'.join(str(x) for x in e['loc'][1:]) or '몸통'}: {e['msg']}" for e in exc.errors()]
    return JSONResponse(status_code=400, content={"detail": "요청 모양이 맞지 않습니다", "reasons": reasons})


@app.get("/products", summary="제품 목록")
def list_products():
    return [{"id": pid, "model": p.get("model"), "maker": p.get("maker"),
             "human_checked": bool(p.get("provenance", {}).get("human_checked", False))}
            for pid, p in _products().items()]


@app.get("/products/{pid}", summary="product.json 하나")
def get_product(pid: str):
    return _find_product(pid)


@app.post("/judge", summary="판정")
def post_judge(req: JudgeRequest):
    product = _find_product(req.product) if isinstance(req.product, str) else req.product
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
