"""자리부터 찾기 — POST /fit 과 arfit.fit (제품을 자리에 놓는 규칙)."""
import json
import pathlib

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient

from arfit import judge
from arfit.api import app, get_db
from arfit.fit import place_at_spot
from arfit.productdb import ProductDB

REPO = pathlib.Path(__file__).resolve().parents[1]
KITCHEN = json.loads((REPO / "examples" / "samples" / "room_kitchen.json").read_text(encoding="utf-8"))
SPOT = {"x": 1600, "y": 0, "rotation": 0}      # 위쪽 벽 가운데에 등을 대고 아래(식탁 쪽)를 본다

client = TestClient(app)


@pytest.fixture(autouse=True)
def library_db(tmp_path):
    # 샘플 두 개 + 실제 판매 모델 30개 — data/products.db 는 건드리지 않는다
    db = ProductDB(tmp_path / "products.db")
    db.seed_samples()
    db.seed_library()
    app.dependency_overrides[get_db] = lambda: db
    yield db
    app.dependency_overrides.clear()


_seen = {}


def fit(room=KITCHEN, spot=SPOT):
    # 제품 32개를 다 놓아 보면 10초쯤 걸린다 — 같은 물음은 한 번만 (DB 내용은 테스트마다 같다)
    key = json.dumps([room, spot], sort_keys=True, ensure_ascii=False)
    if key not in _seen:
        _seen[key] = client.post("/fit", json={"room": room, "spot": spot})
    return _seen[key]


def test_예시_주방의_자리에_모든_제품을_놓아_본다(library_db):
    r = fit()
    assert r.status_code == 200, r.text
    body = r.json()
    # DB 에는 샘플 두 개 + 실제 판매 모델 30개가 있지만, /fit 은 샘플을 뺀다(#81 리뷰)
    assert library_db.count() == 32
    assert len(body["products"]) + len(body["skipped"]) == 30
    assert sum(body["counts"].values()) == len(body["products"])
    # 식탁이 앞에 있는 자리라 되는 것과 안 되는 것이 섞여 나온다
    assert len({p["level"] for p in body["products"]}) >= 2
    for p in body["products"]:
        assert set(p) >= {"id", "maker", "model", "size", "level", "headline", "reason", "passed", "total", "placement"}
        assert p["size"]["width"] > 0 and p["size"]["depth"] > 0
        assert 0 <= p["passed"] <= p["total"] and p["headline"] and p["reason"]
        assert (p["level"] == "pass") == (p["passed"] == p["total"])


def test_통과_확인_실패_순이고_같은_등급은_모델명_순():
    products = fit().json()["products"]
    order = {"pass": 0, "warn": 1, "fail": 2}
    keys = [(order[p["level"]], p["model"], p["id"]) for p in products]
    assert keys == sorted(keys)


def test_목록의_결과는_그_위치로_판정기를_직접_부른_것과_같다(library_db):
    # /fit 은 판정을 새로 하지 않는다 — 놓을 위치만 정하고 judge() 를 그대로 부른다
    for p in fit().json()["products"]:
        verdict = judge(library_db.get_by_id(p["id"]), KITCHEN, p["placement"])
        assert p["overall"] == verdict["overall"]
        assert p["checks"] == json.loads(json.dumps(verdict["checks"]))
        assert p["passed"] == sum(c["outcome"] == "통과" for c in verdict["checks"])


def test_제품은_자리_뒷면_가운데에_맞추고_뒤_여유만큼_앞으로_낸다(library_db):
    for p in fit().json()["products"]:
        assert p["placement"]["rotation"] == 0
        assert p["placement"]["x"] + p["size"]["width"] / 2 == pytest.approx(1600, abs=0.1)
        # 벽(y=0)에서 제조사 뒤 여유 + 재는 오차(30) + 1mm — 그래서 벽에 등을 댄 자리에서도 설치 여유가 통과한다
        rear = (library_db.get_by_id(p["id"]).get("clearance") or {}).get("rear") or 0
        assert p["placement"]["y"] >= rear + 31
        zone = next(c for c in p["checks"] if c["rule"] == "설치 여유")
        assert zone["outcome"] == "통과", (p["model"], zone["detail"])


def test_구석에_찍은_자리에서는_벽_안으로_밀어_넣는다():
    # 왼쪽 벽에 붙여 찍은 자리 — 가운데를 맞추면 벽을 뚫으니 벽에 붙여 놓는다 (화면의 clampInRoom 과 같은 규칙)
    assert place_at_spot({"x": 100, "y": 0, "rotation": 0}, 900, 700, KITCHEN) == {"x": 0, "y": 0, "rotation": 0}
    # 오른쪽 벽을 등지고 왼쪽을 보는 자리(90°): 뒷면 왼쪽 모서리가 오른쪽 벽 위, 발자국은 x 2500~3200
    assert place_at_spot({"x": 3200, "y": 1400, "rotation": 90}, 900, 700, KITCHEN) == {"x": 3200, "y": 950, "rotation": 90}


def test_자리가_냉장고장_안이면_냉장고장_안에_놓는다():
    room = dict(KITCHEN, alcoves=[{"name": "냉장고장", "rect": [1000, -800, 1000, 800], "top": 2000}])
    assert place_at_spot({"x": 1100, "y": -800, "rotation": 0}, 900, 700, room) == {"x": 1000, "y": -800, "rotation": 0}
    # 뒤 81mm, 옆 40mm 를 띄우면: 안쪽 벽에서 81mm 앞, 냉장고장 옆 벽에서 40mm
    assert place_at_spot({"x": 1100, "y": -800, "rotation": 0}, 900, 700, room, rear_gap=81, side_gap=40) == {"x": 1040, "y": -719, "rotation": 0}
    r = fit(room, {"x": 1500, "y": -800, "rotation": 0})
    assert r.status_code == 200 and r.json()["products"]


def test_냉장고장보다_넓은_제품은_장_앞에_놓아_통과시키지_않고_안_들어감():
    # 폭 850 장 — 폭 900 넘는 제품을 장 앞(방 안)에 놓고 "들어감"을 내면 사람이 물은 것과 다른 답이 된다
    room = dict(KITCHEN, alcoves=[{"name": "냉장고장", "rect": [1000, -700, 850, 700]}])
    products = fit(room, {"x": 1425, "y": -700, "rotation": 0}).json()["products"]
    wide = [p for p in products if p["size"]["width"] > 850]
    assert wide and all(p["level"] == "fail" and p["overall"] == "안 들어감" and "넓어서" in p["headline"] for p in wide)
    assert any(p["level"] != "fail" for p in products if p["size"]["width"] <= 850)


@pytest.mark.parametrize("spot, word", [
    (None, "spot"),
    ({"x": 1600}, "spot.y"),
    ({"x": "1600", "y": 0}, "spot.x"),
    ({"x": 1600, "y": 0, "rotation": 45}, "rotation"),
    ({"x": 9000, "y": 0, "rotation": 0}, "방 밖"),
])
def test_자리가_잘못되면_422_와_이유(spot, word):
    r = fit(spot=spot)
    assert r.status_code == 422 and word in r.json()["detail"]


def test_방이_잘못되면_400_과_이유():
    r = fit(room={"obstacles": []})
    assert r.status_code == 400 and "walls" in r.json()["detail"]
    r = fit(room=dict(KITCHEN, route=[{"kind": "window"}]))
    assert r.status_code == 400 and "route" in r.json()["detail"]


def test_ids_를_주면_그_제품만_보고_결과는_전체에서_본_것과_같다():
    # 화면은 몇 개씩 나눠 물어 목록을 차례로 채운다 — 나눠 물어도 같은 답이어야 한다
    whole = {p["id"]: p for p in fit().json()["products"]}
    pick = sorted(whole)[:2]
    r = client.post("/fit", json={"room": KITCHEN, "spot": SPOT, "ids": [*pick, "없는것"]})
    assert r.status_code == 200
    part = r.json()["products"]
    assert sorted(p["id"] for p in part) == pick
    assert all(p == whole[p["id"]] for p in part)


def test_샘플_제품은_목록에서_뺀다():
    # 샘플 rm70f90·s836 은 실제 RM70F90M2D·S836MDS002 의 옛 값 — rm70f90 은 높이 1830 으로 판정돼 틀린 "들어감"이 날 수 있다
    ids = {p["id"] for p in fit().json()["products"]}
    assert not ids & {"s836", "rm70f90"}
    r = client.post("/fit", json={"room": KITCHEN, "spot": SPOT, "ids": ["s836", "rm70f90"]})
    assert r.status_code == 200 and r.json()["products"] == []


def test_냉장고장_자리면_장_밖으로_나오는_길이를_준다():
    # 깊이 560 장(위쪽 벽 뒤) — 깊이 560 넘는 제품은 앞면이 장 입구(y=0)보다 나온다
    room = dict(KITCHEN, alcoves=[{"name": "냉장고장", "rect": [1000, -560, 1230, 560], "top": 1935}])
    products = fit(room, {"x": 1615, "y": -560, "rotation": 0}).json()["products"]
    inside = [p for p in products if p["overall"] != "안 들어감" or "넓어서" not in p["headline"]]
    assert inside and all(p["protrude_mm"] is not None for p in inside)
    for p in inside:
        front = p["placement"]["y"] + p["size"]["depth"]
        assert p["protrude_mm"] == round(front - 0, 1)
    assert any(p["protrude_mm"] > 50 for p in inside)
    # 냉장고장이 아닌 자리는 None
    assert all(p["protrude_mm"] is None for p in fit().json()["products"])
