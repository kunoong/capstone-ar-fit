import importlib.util
import json
import pathlib

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient

from arfit import judge
from arfit.api import app

REPO = pathlib.Path(__file__).resolve().parents[1]
SAMPLES = REPO / "examples" / "samples"

client = TestClient(app)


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


def test_없는_제품은_404_와_있는_제품_목록():
    r = client.post("/judge", json={"product": "없는제품", "room": load("room_kitchen.json"), "placement": {"x": 0, "y": 0}})
    assert r.status_code == 404
    assert "s836" in r.json()["detail"]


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
    assert client.get("/", follow_redirects=False).headers["location"] == "/web/"
