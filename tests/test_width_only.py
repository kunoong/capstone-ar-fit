"""evaluation/width_only.py — 실측을 필요성 근거로 쓰는 계산이 예시 자리에서 끝까지 도는지"""
import importlib.util
import pathlib

REPO = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("width_only", REPO / "evaluation" / "width_only.py")
wo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wo)


def test_example_site_runs_and_counts_every_pair(tmp_path):
    # 실측 자리(S01…)가 늘어도 이 테스트는 예시 자리 하나만 본다
    import shutil
    shutil.copytree(REPO / "evaluation" / "sites" / "_예시", tmp_path / "_예시")
    res = wo.run(tmp_path, REPO / "extraction" / "products", with_example=True, limit=3)
    s = res["summary"]
    assert s["제품 수"] == 3
    table = s["나. 표 (쌍 수)"]
    assert sum(table["폭만 재면 통과"].values()) + sum(table["폭만 재도 실패"].values()) == 3
    assert s["가. 본 것"]["자리 수"] == 1
    assert s["가. 본 것"]["그중 살 때 몰랐음"] <= s["가. 본 것"]["문이 끝까지 안 열리는 냉장고"]


def test_real_sites_only_by_default():
    res = wo.run(REPO / "evaluation" / "sites", REPO / "extraction" / "products", limit=1)
    assert all(not s["site"].startswith("_") for s in res["sites"])


def test_width_only_rule_and_alignment():
    class P:
        width, side = 900.0, 4.0
    assert wo.width_only_pass(908.0, P)
    assert not wo.width_only_pass(907.0, P)
    assert wo.aligned({"x": 1000, "y": 50, "rotation": 0}, 900, 800)["x"] == 1050
    assert wo.aligned({"x": 1000, "y": 50, "rotation": 90}, 900, 800)["y"] == 100


def test_door_limit_counts_as_failure_with_door_reason():
    assert wo.level("들어감 — 문 제한") == "실패"
    v = {"checks": [{"rule": "문 열림 — 왼쪽", "outcome": "제한"}, {"rule": "본체", "outcome": "통과"}]}
    assert wo.reasons(v) == ["문"]


def test_width_only_skip_flag_excludes_site(tmp_path):
    import json
    import shutil
    src = REPO / "evaluation" / "sites" / "_예시"
    dst = tmp_path / "_예시"
    shutil.copytree(src, dst)
    site = json.loads((dst / "site.json").read_text(encoding="utf-8"))
    site["width_only_skip"] = "냉장고장 하나에 두 대 나란히"
    (dst / "site.json").write_text(json.dumps(site, ensure_ascii=False), encoding="utf-8")
    res = wo.run(tmp_path, REPO / "extraction" / "products", with_example=True, limit=1)
    assert res["sites"] == []
    assert any("두 대 나란히" in r for s in res["skipped"] for r in s["이유"])
