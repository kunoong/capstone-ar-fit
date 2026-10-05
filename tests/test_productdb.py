import json
import pathlib

import pytest

from arfit.convert import from_extraction
from arfit.productdb import AlreadyExists, ProductDB, main, make_id

REPO = pathlib.Path(__file__).resolve().parents[1]
MAIN_RUN = REPO / "extraction" / "runs" / "2026-09-28_claude_blind_main_v2"


@pytest.fixture
def db(tmp_path):
    return ProductDB(tmp_path / "products.db")


def main_products():
    return [from_extraction(json.loads(p.read_text(encoding="utf-8"))) for p in sorted(MAIN_RUN.glob("*.json"))]


def test_본시험_20개를_넣고_제조사와_모델명으로_찾는다(db):
    # 이슈 #9 의 끝났다는 기준 — #12 변환기가 만든 product.json 20개
    products = main_products()
    assert len(products) == 20
    for p in products:
        db.put(p)
    assert db.count() == 20
    assert len(db.search(maker="LG")) == 11
    assert len(db.search(maker="삼성")) == 9
    assert [r["id"] for r in db.search(q="g646")] == ["lg_g646"]
    assert [r["id"] for r in db.search(maker="삼성", q="rf2")] == ["us_rf22a", "us_rf23a"]
    assert all(r["human_checked"] is False for r in db.search())
    # 꺼낸 것은 넣은 것과 똑같다 (칸을 쪼개지 않고 JSON 그대로)
    assert db.get("lg_g646") == next(p for p in products if p["model"] == "lg_G646")


def test_모델명으로도_찾고_대소문자는_가리지_않는다(db):
    db.put(main_products()[0])
    assert db.get("LG_G646") is not None
    assert db.get("없음") is None


def test_q_의_퍼센트와_밑줄은_글자_그대로(db):
    for p in main_products():
        db.put(p)
    assert db.search(q="%") == []
    assert len(db.search(q="us_")) == 7


def test_사람이_확인한_제품은_표시된다(db):
    p = main_products()[0]
    p["provenance"]["human_checked"] = True
    assert db.put(p)["human_checked"] is True
    assert db.search()[0]["human_checked"] is True


def test_id_만들기():
    assert make_id("RM70F90M2D") == "rm70f90m2d"
    assert make_id(" LG S836 / 2024 ") == "lg_s836_2024"
    assert make_id("삼성 비스포크") == "삼성_비스포크"
    with pytest.raises(ValueError):
        make_id("///")


def test_replace_가_아니면_있는_id_는_AlreadyExists(db):
    p = main_products()[0]
    db.put(p)
    with pytest.raises(AlreadyExists):
        db.put(dict(p, maker="바뀜"), replace=False)
    assert db.get("lg_g646")["maker"] == "LG"


def test_샘플은_없는_것만_채우고_고친_것은_덮어쓰지_않는다(db):
    # 추출 결과를 먼저 넣어도 화면이 쓰는 샘플 id 는 있어야 한다
    for p in main_products():
        db.put(p)
    db.seed_samples()
    assert db.count() == 22
    assert db.get_by_id("s836") is not None and db.get_by_id("rm70f90") is not None
    db.put(dict(db.get_by_id("s836"), maker="엘지"), "s836")
    db.seed_samples()
    assert db.get_by_id("s836")["maker"] == "엘지"


def test_명령줄로_추출_결과를_넣고_찾는다(tmp_path, capsys):
    path = str(tmp_path / "cli.db")
    main(["--db", path, "import", "--extraction", str(MAIN_RUN)])
    assert "20개 넣음, DB 에 모두 20개" in capsys.readouterr().out
    main(["--db", path, "list", "--maker", "삼성", "--q", "rf"])
    out = capsys.readouterr().out
    assert "ss_rf75c" in out and "확인 전" in out and out.rstrip().endswith("4개")


def test_제품_목록_폴더는_없는_것만_채운다(db, tmp_path):
    folder = tmp_path / "products"
    folder.mkdir()
    for p in main_products()[:3]:
        (folder / f"{p['model']}.json").write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    (folder / "broken.json").write_text("{", encoding="utf-8")                 # 못 읽는 파일은 건너뜀
    db.put(dict(main_products()[0], maker="고친 것"))
    assert db.seed_library(folder) == 2
    assert db.count() == 3
    assert db.get("lg_g646")["maker"] == "고친 것"


def test_같은_회사의_다른_이름은_찾기용_칸에서_하나로(db):
    # 추출 결과에 "Samsung", "삼성전자", "삼성" 이 섞여 있다 — product.json 원본은 그대로 둔다
    for i, maker in enumerate(["Samsung", "삼성전자", "삼성", "LG전자", None]):
        assert db.put(dict(main_products()[i], maker=maker))["maker"] in ("삼성", "LG", "")
    assert len(db.search(maker="삼성")) == 3
    assert len(db.search(maker="SAMSUNG")) == 3
    assert len(db.search(maker="lg")) == 1
    assert db.get("lg_g646")["maker"] == "Samsung"
