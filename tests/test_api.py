import importlib.util
import json
import pathlib

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient

from arfit import judge
from arfit.api import app, get_db
from arfit.productdb import ProductDB

REPO = pathlib.Path(__file__).resolve().parents[1]
SAMPLES = REPO / "examples" / "samples"

client = TestClient(app)


def test_스캔을_room_json_으로_바꾸고_아무것도_남기지_않는다(monkeypatch):
    # #59: 웹 화면의 "스캔한 주방" — 판정기처럼 저장하지 않으니 읽기 전용 서버에서도 된다
    from test_scan import ALCOVE_DOOR, ENTRY_DOOR, FRIDGE_FRONT, KITCHEN_FLOOR, KITCHEN_WALLS, make_room
    monkeypatch.setenv("ARFIT_READONLY", "1")
    scan = make_room(KITCHEN_WALLS, KITCHEN_FLOOR, size=(3.6, 3.0), objects=[FRIDGE_FRONT], doors=[ALCOVE_DOOR, ENTRY_DOOR])
    scan["address"] = "서울시 어딘가"
    r = client.post("/scan", json=scan)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["room"]["walls"] == [[0, 0], [3600, 0], [3600, 3000], [0, 3000]]
    assert body["hints"]["fridge"]["faces"] == "아래쪽"
    assert any("냉장고장 입구" in n for n in body["notes"])
    assert "서울" not in r.text


def test_스캔이_아니면_400():
    r = client.post("/scan", json={"hello": 1})
    assert r.status_code == 400 and "RoomPlan" in r.json()["detail"]


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    # 테스트마다 빈 DB 에 샘플 두 개만 — data/products.db 는 건드리지 않는다
    db = ProductDB(tmp_path / "products.db")
    db.seed_samples()
    app.dependency_overrides[get_db] = lambda: db
    yield db
    app.dependency_overrides.clear()


def load(name):
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def example_cases():
    # examples/run_example.py 의 4가지 상황을 그대로 쓴다
    spec = importlib.util.spec_from_file_location("run_example", REPO / "examples" / "run_example.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.CASES


@pytest.mark.parametrize("name", list(example_cases()))
def test_예제_4가지_상황이_판정기를_직접_부른_것과_같다(name):
    placement, obstacles = example_cases()[name]
    product = load("product_rm70f90.json")
    room = dict(load("room_kitchen.json"), obstacles=obstacles)
    r = client.post("/judge", json={"product": product, "room": room, "placement": placement})
    assert r.status_code == 200
    assert r.json() == json.loads(json.dumps(judge(product, room, placement)))


def test_제품을_id_나_모델명으로_보내도_같은_결과():
    room, placement = load("room_kitchen.json"), {"x": 1000, "y": 100, "rotation": 0}
    whole = client.post("/judge", json={"product": load("product_s836.json"), "room": room, "placement": placement}).json()
    for key in ("s836", "S836"):
        assert client.post("/judge", json={"product": key, "room": room, "placement": placement}).json() == whole


def test_없는_제품은_404_와_찾는_법():
    r = client.post("/judge", json={"product": "없는제품", "room": load("room_kitchen.json"), "placement": {"x": 0, "y": 0}})
    assert r.status_code == 404
    assert "GET /products" in r.json()["detail"]


def test_회전_45도는_400_과_이유():
    r = client.post("/judge", json={"product": "s836", "room": load("room_kitchen.json"),
                                    "placement": {"x": 1000, "y": 100, "rotation": 45}})
    assert r.status_code == 400
    assert "rotation" in r.json()["detail"]


def test_방에_walls_가_없으면_400_과_이유():
    r = client.post("/judge", json={"product": "s836", "room": {"obstacles": []}, "placement": {"x": 0, "y": 0}})
    assert r.status_code == 400
    assert "walls" in r.json()["detail"]


def test_몸통에_칸이_빠지면_422_가_아니라_400():
    r = client.post("/judge", json={"product": "s836", "room": load("room_kitchen.json")})
    assert r.status_code == 400
    assert any(reason.startswith("placement") for reason in r.json()["reasons"])


def test_제품_목록과_하나_가져오기():
    items = client.get("/products").json()
    assert {p["id"] for p in items} == {"s836", "rm70f90"}
    assert all(p["human_checked"] is False for p in items)
    assert client.get("/products/rm70f90").json() == load("product_rm70f90.json")


def test_화면도_같은_주소에서_열린다():
    assert client.get("/web/room.html").status_code == 200
    assert client.get("/", follow_redirects=False).headers["location"] == "/web/room.html"
    assert client.get("/web/", follow_redirects=False).headers["location"] == "/web/room.html"
    assert client.get("/web/index.html").status_code == 200   # 샘플 보기는 직접 열면 그대로


def test_제품_찾기는_제조사와_모델명_일부로():
    assert [p["id"] for p in client.get("/products", params={"maker": "lg"}).json()] == ["s836"]
    assert [p["id"] for p in client.get("/products", params={"q": "F90"}).json()] == ["rm70f90"]
    assert client.get("/products", params={"maker": "LG", "q": "F90"}).json() == []


def test_제품을_넣으면_찾을_수_있고_판정에도_쓴다():
    product = dict(load("product_s836.json"), model="NEW-1")
    r = client.post("/products", json=product)
    assert r.status_code == 201
    assert r.json() == {"id": "new-1", "model": "NEW-1", "maker": "LG", "human_checked": False}
    assert client.get("/products/new-1").json() == product
    v = client.post("/judge", json={"product": "new-1", "room": load("room_kitchen.json"),
                                    "placement": {"x": 1000, "y": 100, "rotation": 0}})
    assert v.status_code == 200


def test_POST_는_있는_제품을_덮어쓰지_않고_409():
    # 리뷰 4번: model "S836" 을 id 없이 넣으면 샘플 s836 이 조용히 바뀌던 것
    product = load("product_s836.json")
    for kwargs in ({}, {"params": {"id": "s836"}}):
        r = client.post("/products", json=dict(product, maker="바뀜"), **kwargs)
        assert r.status_code == 409
        assert "PUT /products/s836" in r.json()["detail"]
    assert client.get("/products/s836").json()["maker"] == "LG"


def test_PUT_은_없으면_201_있으면_바꾸고_200():
    product = load("product_s836.json")
    assert client.put("/products/s836", json=dict(product, maker="엘지")).status_code == 200
    assert client.get("/products/s836").json()["maker"] == "엘지"
    assert client.put("/products/new-2", json=dict(product, model="NEW-2")).status_code == 201
    assert len(client.get("/products").json()) == 3
    r = client.put("/products/Big Id", json=product)
    assert r.status_code == 400 and "big_id" in r.json()["detail"]


@pytest.mark.parametrize("change, reason", [
    ({"body": "x"}, "body"),
    ({"provenance": None}, None),
    ({"provenance": "x"}, "provenance"),
    ({"doors": ["x"]}, "doors"),
    ({"model": 123}, "model"),
    ({"model": ""}, "model"),
    ({"maker": 3}, "maker"),
    ({"body": {"width": float("nan"), "depth_total": 900, "height": 1800}}, "NaN"),
    ({"result_values": {"x": float("inf")}}, "NaN"),
    ({"body": {"width": 0, "depth_total": 900, "height": 1800}}, "0 보다"),
    ({"body": {"width": -600, "depth_total": 900, "height": 1800}}, "0 보다"),
])
def test_이상한_제품은_500_이_아니라_400_이고_저장되지_않는다(change, reason):
    # 리뷰 1~3번의 재현 입력. provenance null 은 "없음"으로 보고 받아 준다
    product = dict(load("product_s836.json"), model="T1", **{k: v for k, v in change.items() if k != "model"})
    if "model" in change:
        product["model"] = change["model"]
    r = client.post("/products", content=json.dumps(product, allow_nan=True), headers={"Content-Type": "application/json"})
    if reason is None:
        assert r.status_code == 201
        assert client.get("/products/t1").status_code == 200
        return
    assert r.status_code == 400, r.text
    assert reason in r.json()["detail"]
    assert client.get("/products/t1").status_code == 404
    assert len(client.get("/products").json()) == 2


def test_한글_모델명도_id_가_된다():
    r = client.post("/products", json=dict(load("product_s836.json"), model="삼성 냉장고"))
    assert r.status_code == 201 and r.json()["id"] == "삼성_냉장고"
    assert client.get("/products/삼성_냉장고").status_code == 200


def test_판정기가_못_읽는_제품은_넣지_않는다():
    r = client.post("/products", json={"model": "X", "body": {"width": 900}})
    assert r.status_code == 400
    assert "판정기가 읽을 수 없는" in r.json()["detail"]
    r = client.post("/products", json={"body": {"width": 900}})
    assert r.status_code == 400 and "model" in r.json()["detail"]
    assert len(client.get("/products").json()) == 2


def test_읽기_전용_서버에서는_제품을_넣거나_바꿀_수_없다(monkeypatch):
    # #48 리뷰: 공개 주소에서 누구나 PUT /products/s836 으로 샘플을 바꿀 수 있던 것
    monkeypatch.setenv("ARFIT_READONLY", "1")
    product = load("product_s836.json")
    assert client.post("/products", json=dict(product, model="NEW-9")).status_code == 403
    r = client.put("/products/s836", json=dict(product, maker="바뀜"))
    assert r.status_code == 403 and "읽기 전용" in r.json()["detail"]
    assert client.get("/products/s836").json()["maker"] == "LG"
    # 읽기·판정은 그대로
    assert client.post("/judge", json={"product": "s836", "room": load("room_kitchen.json"),
                                       "placement": {"x": 1000, "y": 100, "rotation": 0}}).status_code == 200


def test_1MB_넘는_요청은_읽기_전에_413():
    # #48 리뷰: 장애물 5,000개(244KB)짜리 하나가 28초 — 몇 MB 짜리는 읽고 푸는 데서부터 붙잡힌다
    big = {"product": "s836", "room": {"walls": [[0, 0], [1, 0], [1, 1]], "pad": "x" * 1_100_000},
           "placement": {"x": 0, "y": 0}}
    r = client.post("/judge", json=big)
    assert r.status_code == 413 and "너무 큽니다" in r.json()["detail"]


def test_길이를_안_밝힌_큰_몸통도_413():
    # #54 리뷰: 예전 테스트는 가짜 앱으로 검사해서, 실제로는 FastAPI 가 400 "There was an error parsing the body" 로
    # 바꾸는 것을 못 잡았다 — 실제 서버에 chunked(길이 없음) 요청을 보낸다
    def chunks():
        for _ in range(12):
            yield b"x" * 100_000

    r = client.post("/judge", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.request.headers.get("content-length") is None
    assert r.status_code == 413 and "너무 큽니다" in r.json()["detail"]


def test_길이를_안_밝힌_작은_몸통은_그대로_판정한다():
    body = json.dumps({"product": "s836", "room": load("room_kitchen.json"),
                       "placement": {"x": 1000, "y": 100, "rotation": 0}}).encode()

    def chunks():
        yield body[:40]
        yield body[40:]

    r = client.post("/judge", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 200 and r.json()["overall"]


def test_human_checked_는_참거짓만_받는다():
    # #29 리뷰: "no" 같은 글자가 bool() 로 참이 되어 "확인됨"으로 저장되던 것
    product = dict(load("product_s836.json"), model="HC-1")
    bad = dict(product, provenance=dict(product["provenance"], human_checked="no"))
    r = client.post("/products", json=bad)
    assert r.status_code == 400 and "human_checked" in r.json()["detail"]
    ok = dict(product, provenance=dict(product["provenance"], human_checked=None))
    assert client.post("/products", json=ok).json()["human_checked"] is False
