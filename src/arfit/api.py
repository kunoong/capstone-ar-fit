"""판정기를 웹에서 부르는 서버 (#7).

    uvicorn arfit.api:app --reload      # 저장소 루트에서

- POST /judge            {product, room, placement} → verdict.json 그대로
- GET  /products         제품 찾기 (?maker=LG&q=G646) — 제품 DB(#9)
- GET  /products/{id}    product.json 하나
- POST /products         product.json 새로 넣기 (같은 id 가 있으면 409)
- PUT  /products/{id}    product.json 넣거나 바꾸기
  (ARFIT_READONLY=1 이면 두 쓰기는 403 — 공개 시연 서버)
- GET  /ar.usdz?req=     판정 결과를 아이폰 AR Quick Look 용 USDZ 로 (#33, usd-core 필요)
- POST /fit              {room, spot} → 그 자리에 제품 DB 의 모든 제품을 놓아 판정한 목록 (자리부터 찾기)
- POST /scan             아이폰 LiDAR 스캔(RoomPlan JSON) → {room, notes, hints} (#59). 저장하지 않는다
- /web/, /examples/      화면과 샘플 파일도 같이 내보낸다 — 화면과 API 가 같은 주소라 따로 설정할 게 없다

요청 몸통은 1MB 까지(넘으면 413).
제품 DB 파일은 환경 변수 ARFIT_DB, 없으면 data/products.db. 켤 때 샘플 두 개와 extraction/products 의 제품 중 없는 것을 채운다.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import pathlib
import threading
from collections import OrderedDict
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import scan as scan_mod
from .fit import SpotError, fit_all
from .judge import judge
from .productdb import (
    DEFAULT_PATH,
    SAMPLES,
    AlreadyExists,
    ProductDB,
    check_product,
    make_id,
)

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


def require_writable():
    """공개 시연 서버(ARFIT_READONLY=1)에서는 누구나 제품을 바꿀 수 있으면 안 된다 — 시연 중에 샘플이 바뀌는 것을 막는다"""
    if os.environ.get("ARFIT_READONLY", "").strip().lower() in ("1", "true", "yes"):
        raise HTTPException(403, "이 서버는 읽기 전용입니다 — 제품을 넣거나 바꿀 수 없습니다 (ARFIT_READONLY)")


MAX_BODY_BYTES = 1_000_000    # 요청 몸통 상한. 방 하나·가구 수십 개면 수십 KB 다


class BodyLimit:
    """몸통이 MAX_BODY_BYTES 를 넘으면 읽기 전에 413 으로 끊는다.
    판정기에도 장애물·벽 점 개수 상한이 있지만, 그 전에 몇 MB 짜리 JSON 을 읽고 푸는 데서 서버가 붙잡히지 않게."""

    def __init__(self, app, max_bytes: int = MAX_BODY_BYTES):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        length = dict(scope["headers"]).get(b"content-length")
        if length is not None:
            if length.isdigit() and int(length) > self.max_bytes:
                return await self._reject(send)
            return await self.app(scope, receive, send)
        if scope["method"] in ("GET", "HEAD", "OPTIONS", "DELETE"):
            return await self.app(scope, receive, send)
        # 길이를 안 밝히고(chunked) 조각으로 오는 몸통은 상한까지만 먼저 읽어 둔다.
        # 읽는 도중에 예외를 던지면 FastAPI 가 "몸통을 못 읽음" 400 으로 바꿔 버려서, 앱에 넘기기 전에 413 으로 끊는다
        messages, seen = [], 0
        while True:
            message = await receive()
            messages.append(message)
            if message["type"] != "http.request":
                break
            seen += len(message.get("body", b""))
            if seen > self.max_bytes:
                return await self._reject(send)
            if not message.get("more_body"):
                break

        async def replay():
            # 읽어 둔 조각을 순서대로 다시 건네고, 다 건넨 뒤에는 원래 receive 로 (연결 끊김 알림 등)
            return messages.pop(0) if messages else await receive()

        await self.app(scope, replay, send)

    async def _reject(self, send):
        body = json.dumps({"detail": f"요청이 너무 큽니다 (최대 {self.max_bytes // 1000}KB)"}, ensure_ascii=False).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json; charset=utf-8"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})



app = FastAPI(title="arfit 판정 API", description="가전이 들어가는지, 문을 끝까지 열 수 있는지 판정한다.")
app.add_middleware(BodyLimit)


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
def post_product(product: dict[str, Any], id: str | None = None, db: ProductDB = Depends(get_db),
                 _: None = Depends(require_writable)):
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
def put_product(pid: str, product: dict[str, Any], response: Response, db: ProductDB = Depends(get_db),
                _: None = Depends(require_writable)):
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


def _product_of(req: JudgeRequest, db: ProductDB) -> dict:
    return _find_product(db, req.product) if isinstance(req.product, str) else req.product


def _run_judge(product: dict, req: JudgeRequest) -> dict:
    """판정기의 입력 오류는 400 으로"""
    try:
        return judge(product, req.room, req.placement)
    except KeyError as e:
        raise HTTPException(400, f"필요한 칸이 없습니다: {e.args[0]}") from e
    except (ValueError, TypeError, OverflowError) as e:
        raise HTTPException(400, str(e)) from e


@app.post("/judge", summary="판정")
def post_judge(req: JudgeRequest, db: ProductDB = Depends(get_db)):
    return _run_judge(_product_of(req, db), req)


class FitRequest(BaseModel):
    room: dict[str, Any] = Field(description="room.json")
    # 모양 검사는 직접 한다 — 자리가 잘못되면 400 이 아니라 422 와 이유로 답하려고
    spot: Any = Field(default=None, description='{"x": 1600, "y": 0, "rotation": 0} — 자리 뒷면 가운데와 놓는 방향(placement 의 rotation 과 같음)')

    ids: list[str] | None = Field(default=None, max_length=500, description="이 id 의 제품만 본다(GET /products 의 id). 없으면 전부. "
                                  "제품 하나에 0.3~0.5초쯤 걸려서, 화면은 몇 개씩 나눠 물어 목록을 차례로 채운다")

    model_config = {
        "json_schema_extra": {
            "examples": [{
                "room": {"walls": [[0, 0], [3200, 0], [3200, 2800], [0, 2800]],
                         "obstacles": [{"name": "식탁", "rect": [1500, 1250, 900, 800], "height": 740}], "measure_error": 30},
                "spot": {"x": 1600, "y": 0, "rotation": 0},
            }]
        }
    }


@app.post("/fit", summary="자리에 맞는 제품 찾기")
def post_fit(req: FitRequest, db: ProductDB = Depends(get_db)):
    """방과 자리 하나를 받아, 제품 DB 의 모든 제품을 그 자리에 놓고 판정한다(판정은 POST /judge 와 같은 판정기).

    제품마다 id·제조사·모델·크기(판정기가 쓴 값), 등급(level: pass / warn / fail), 한 줄 결과(headline)와 이유(reason),
    통과한 항목 수(passed / total), 놓은 위치(placement — 그대로 POST /judge 에 보내면 같은 결과)를 돌려준다.
    순서는 통과 → 확인 → 실패, 같은 등급 안에서는 모델명 순. 자리가 잘못되면 422, 방이 잘못되면 400.
    ids 를 주면 그 제품만 본다.
    아무것도 저장하지 않는다."""
    # 샘플(examples/samples: s836, rm70f90)은 실제 판매 모델과 같은 냉장고의 옛 값이라 목록에서 뺀다 — rm70f90 은 높이를
    # 제품 페이지 값(1853) 없이 도면 값(1830)으로 판정해, 위 장 1840 같은 자리에서 틀린 "들어감"이 나올 수 있다 (#81 리뷰)
    samples = {f.stem.removeprefix("product_") for f in SAMPLES.glob("product_*.json")}
    ids = [s["id"] for s in db.search() if s["id"] not in samples]
    if req.ids is not None:
        want = set(req.ids)
        ids = [i for i in ids if i in want]       # 없는 id 는 그냥 빠진다
    products = [(i, db.get_by_id(i)) for i in ids]
    try:
        return fit_all([(pid, p) for pid, p in products if p is not None], req.room, req.spot)
    except SpotError as e:
        raise HTTPException(422, str(e)) from e
    except KeyError as e:
        raise HTTPException(400, f"필요한 칸이 없습니다: {e.args[0]}") from e
    except (ValueError, TypeError, OverflowError) as e:
        raise HTTPException(400, str(e)) from e


@app.post("/scan", summary="LiDAR 스캔 → room.json")
def post_scan(raw: dict[str, Any]):
    """RoomPlan 의 CapturedRoom JSON (Room Scanner 앱 파일 그대로도 됨) → room.json 과 알릴 말, 화면이 쓸 hints.
    스캔 파일에는 집 주소·위도·경도도 들어 있다. 웹 화면은 브라우저에서 먼저 걸러 보내지만, 여기서도 모양만 남기고
    나머지는 바로 버린다. 아무것도 저장하지 않고 기록(로그)에도 남기지 않는다 — 그래서 읽기 전용 서버에서도 된다."""
    try:
        hints: dict = {}
        room, notes = scan_mod.convert(scan_mod.strip(raw), hints=hints)
    except (KeyError, IndexError, TypeError) as e:
        raise HTTPException(400, f"스캔 파일 모양이 예상과 다릅니다 ({type(e).__name__})") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    # strip() 이 앱 포장을 이미 벗겼다 — "포장을 풀었습니다" 는 화면에 알릴 필요 없다
    return {"room": room, "notes": [n for n in notes if "roomData" not in n], "hints": hints}


# 판정기·AR 장면 코드의 지문 — 다시 배포해 코드가 바뀌면 같은 주소라도 ETag 가 바뀌어 새 파일을 받게 (#54 리뷰)
CODE_VERSION = hashlib.sha256(b"".join(f.read_bytes() for f in sorted(pathlib.Path(__file__).parent.glob("*.py")))).hexdigest()[:12]

_ar_cache: OrderedDict[str, bytes] = OrderedDict()
_ar_lock = threading.Lock()          # 요청은 여러 스레드에서 처리된다 — 캐시를 고치는 동안은 한 번에 하나만
AR_CACHE_SIZE = 32
AR_REQ_MAX = 16_000                  # 주소에 담는 판정 입력 길이 상한 (글자) — 방 하나·가구 수십 개면 몇 KB


@app.get("/ar.usdz", summary="판정 결과를 AR 파일(USDZ)로", response_class=Response,
         responses={200: {"content": {"model/vnd.usdz+zip": {}}}, 304: {"description": "바뀐 것 없음"}})
def ar_usdz(req: str, request: Request, db: ProductDB = Depends(get_db)):
    """req = POST /judge 몸통 JSON 을 base64url 로 감싼 것.
    아이폰 Safari 의 AR Quick Look 은 링크를 누른 순간 GET 으로 파일을 받아야 해서, 판정 입력을 주소에 담는다.
    냉장고 본체(반투명 상자, 판정기가 쓴 크기)와 문이 도는 영역(바닥 판, 판정 색)을 담는다. 원점은 냉장고 바닥 가운데.

    캐시 열쇠는 주소가 아니라 **실제 제품 내용 + 방 + 배치** 다. 주소에는 제품 id 만 있어서, 누가 PUT 으로
    제품을 고치면 같은 주소라도 다른 파일이 나와야 한다. 같은 이유로 브라우저에는 오래 담아 두라고 하지 않고
    ETag 로 "바뀌었나?" 만 묻게 한다(바뀐 것 없으면 304, 파일을 다시 보내지 않음)."""
    if len(req) > AR_REQ_MAX:
        raise HTTPException(414, f"판정 입력이 너무 깁니다 ({len(req)}자, 최대 {AR_REQ_MAX}자)")
    try:
        body = JudgeRequest.model_validate(json.loads(base64.urlsafe_b64decode(req + "=" * (-len(req) % 4))))
    except (ValueError, ValidationError) as e:
        raise HTTPException(400, "req 를 읽지 못했습니다 — POST /judge 몸통 JSON 을 base64url 로 감싸 주세요") from e
    product = _product_of(body, db)
    from .arscene import look_of
    look = look_of(product)          # 겉모습을 아는 모델은 실물처럼 (#84). looks.json 이 바뀌어도 새 파일이 나오게 열쇠에 넣는다
    key = hashlib.sha256(json.dumps([CODE_VERSION, product, body.room, body.placement, look], sort_keys=True,
                                    ensure_ascii=False).encode()).hexdigest()[:32]
    headers = {"ETag": f'"{key}"', "Cache-Control": "no-cache",
               "Content-Disposition": 'inline; filename="arfit.usdz"'}
    if request.headers.get("if-none-match") == headers["ETag"]:
        return Response(status_code=304, headers=headers)
    with _ar_lock:
        data = _ar_cache.get(key)
        if data is not None:
            _ar_cache.move_to_end(key)
    if data is None:
        verdict = _run_judge(product, body)
        try:
            from .arscene import build_usdz
        except ImportError as e:
            raise HTTPException(503, "AR 파일을 만들 도구(usd-core)가 서버에 없습니다 — pip install usd-core") from e
        # 판정기가 실제로 쓴 크기(도면과 제품 페이지 중 큰 값)로 세운다 — 원본 높이를 쓰면 판정과 AR 이 달라진다
        data = build_usdz(verdict, verdict["meta"]["product_size"]["height"], float(body.placement.get("rotation", 0) or 0), look)
        with _ar_lock:
            _ar_cache[key] = data
            _ar_cache.move_to_end(key)
            while len(_ar_cache) > AR_CACHE_SIZE:
                _ar_cache.popitem(last=False)
    return Response(data, media_type="model/vnd.usdz+zip", headers=headers)


# 첫 화면은 재봄(room.html). 1주차 샘플 보기(index.html)는 /web/index.html 로 직접 열 때만
APP_PAGE = "/web/room.html"


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse(APP_PAGE)


@app.get("/web/", include_in_schema=False)
def web_home():
    return RedirectResponse(APP_PAGE)


for _name in ("web", "examples"):
    if (REPO / _name).is_dir():
        app.mount(f"/{_name}", StaticFiles(directory=REPO / _name, html=True), name=_name)
