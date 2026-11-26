import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "evaluation"))

import alcove_sim  # noqa: E402


def _products(*ids):
    d = REPO / "extraction" / "products"
    return [(i, json.loads((d / f"{i}.json").read_text(encoding="utf-8"))) for i in ids]


def test_flush_fridge_doors_hit_alcove_but_protruding_one_opens():
    # 폭 950 × 깊이 700 장: 거의 벽선에 맞는 프렌치도어는 문이 옆벽에 닿고, 앞으로 튀어나오는 제품은 문이 열린다
    c = alcove_sim.cell(_products("RM70F63M2A", "RK80F58B1A"), 950, 700, None)
    by = {r["id"]: r for r in c["products"]}
    assert by["RM70F63M2A"]["door_blocked"] and abs(by["RM70F63M2A"]["protrude_mm"]) <= 10
    assert by["RK80F58B1A"]["level"] == "pass" and by["RK80F58B1A"]["protrude_mm"] > 200


def test_wider_than_alcove_counts_as_fail_not_placed_in_room():
    # 폭 914 냉장고는 850 장에 못 들어간다 — fit_all 이 장 앞(방 안)에 놓아 "통과"를 내도 실패로 센다
    c = alcove_sim.cell(_products("D646GBB021"), 850, 700, None)
    assert c["products"][0]["overall"] == "장에 안 들어감" and c["counts"]["fail"] == 1
