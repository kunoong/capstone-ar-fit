import base64
import io
import json
import pathlib
import shutil
import struct
import tempfile
import zipfile

import pytest

pytest.importorskip("pxr")
from pxr import Usd, UsdGeom, UsdShade, UsdValidation

from arfit import judge
from arfit.arscene import COLORS, _ascii_tmpdir, build_usdz

REPO = pathlib.Path(__file__).resolve().parents[1]
SAMPLES = REPO / "examples" / "samples"


def load(name):
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def kitchen_verdict(obstacles=()):
    room = dict(load("room_kitchen.json"), obstacles=list(obstacles))
    return judge(load("product_rm70f90.json"), room, {"x": 1000, "y": 100, "rotation": 0})


_tmp_dirs = []


@pytest.fixture(scope="module", autouse=True)
def _cleanup():
    yield
    for d in _tmp_dirs:
        shutil.rmtree(d, ignore_errors=True)


def open_usdz(data: bytes):
    # USD 는 Windows 에서 한글 경로를 못 열어서 영문 경로의 임시 폴더에 (모듈이 끝나면 지운다)
    tmp = pathlib.Path(tempfile.mkdtemp(dir=_ascii_tmpdir()))
    _tmp_dirs.append(tmp)
    f = tmp / "t.usdz"
    f.write_bytes(data)
    return Usd.Stage.Open(str(f))


def test_ARKit_규칙대로_만든다():
    # usd-core 26 에는 예전 ARKit 검사기(ComplianceChecker)가 없어서, 그 검사가 보던 것을 직접 본다
    data = build_usdz(kitchen_verdict(), 1830)
    z = zipfile.ZipFile(io.BytesIO(data))
    infos = z.infolist()
    assert infos[0].filename.endswith(".usdc")                       # 첫 파일(루트 레이어)은 usdc
    assert all(i.compress_type == zipfile.ZIP_STORED for i in infos)   # 압축하지 않음
    for i in infos:                                                    # 각 파일 데이터가 64바이트 경계에서 시작
        name_len, extra_len = struct.unpack("<HH", data[i.header_offset + 26:i.header_offset + 30])
        assert (i.header_offset + 30 + name_len + extra_len) % 64 == 0
    stage = open_usdz(data)
    assert {p.GetTypeName() for p in stage.Traverse()} <= {"Xform", "Scope", "Mesh", "Material", "Shader"}
    assert {UsdShade.Shader(p).GetIdAttr().Get() for p in stage.Traverse() if p.GetTypeName() == "Shader"} == {"UsdPreviewSurface"}
    assert UsdGeom.GetStageUpAxis(stage) == "Y" and UsdGeom.GetStageMetersPerUnit(stage) == 1.0


def test_USD_일반_검사를_통과한다():
    stage = open_usdz(build_usdz(kitchen_verdict(), 1830))
    reg = UsdValidation.ValidationRegistry()
    validators = [reg.GetOrLoadValidatorByName(m.name) for m in reg.GetAllValidatorMetadata() if not m.isSuite]
    assert UsdValidation.ValidationContext(validators).Validate(stage) == []


def test_냉장고는_원점에_서고_문_영역은_바닥에_깔린다():
    stage = open_usdz(build_usdz(kitchen_verdict(), 1830))
    root = stage.GetDefaultPrim()
    assert [p.GetName() for p in root.GetChildren()] == ["Materials", "Door0", "Door1", "Clearance", "Body"]
    lo, hi = UsdGeom.Mesh(root.GetChild("Body")).GetExtentAttr().Get()
    # RM70F90M2D: 폭 912 × 깊이 922mm, 높이 1830mm. 원점은 바닥 가운데
    assert lo == pytest.approx((-0.456, 0, -0.461), abs=1e-3)
    assert hi == pytest.approx((0.456, 1.83, 0.461), abs=1e-3)
    for door in ("Door0", "Door1"):
        lo, hi = UsdGeom.Mesh(root.GetChild(door)).GetExtentAttr().Get()
        assert 0 < lo[1] and hi[1] < 0.03                               # 바닥에 얇게
        assert hi[2] > 0.461                                             # 냉장고 앞(방 안쪽, +Z)으로 나온다


def test_문_결과에_따라_색이_다르다():
    v = kitchen_verdict([{"name": "식탁", "rect": [1400, 1242, 800, 700]}])
    outcomes = [c["outcome"] for c in v["checks"] if c["rule"].startswith("문 열림")]
    stage = open_usdz(build_usdz(v, 1830))
    root = stage.GetDefaultPrim()
    colors = []
    for door in ("Door0", "Door1"):
        mat, _ = UsdShade.MaterialBindingAPI(root.GetChild(door)).ComputeBoundMaterial()
        shader = UsdShade.Shader(stage.GetPrimAtPath(mat.GetPath().AppendChild("Surface")))
        colors.append(tuple(shader.GetInput("diffuseColor").Get()))
    assert (colors[0] == colors[1]) == (outcomes[0] == outcomes[1])



def stage_of(verdict, height=1830, rotation=0):
    return open_usdz(build_usdz(verdict, height, rotation))


def color_of(stage, prim):
    mat, _ = UsdShade.MaterialBindingAPI(stage.GetDefaultPrim().GetChild(prim)).ComputeBoundMaterial()
    shader = UsdShade.Shader(stage.GetPrimAtPath(mat.GetPath().AppendChild("Surface")))
    return tuple(round(v, 2) for v in shader.GetInput("diffuseColor").Get()), round(shader.GetInput("opacity").Get(), 2)


def test_냉장고_상자는_본체_설치여유_위여유_중_가장_나쁜_결과_색():
    # #50 리뷰 4: 상자가 늘 흰색이라 본체·설치 여유가 실패여도 AR 에서는 몰랐던 것
    room = dict(load("room_kitchen.json"), obstacles=[])
    ok = judge(load("product_rm70f90.json"), room, {"x": 1000, "y": 100, "rotation": 0})
    tight = judge(load("product_rm70f90.json"), room, {"x": 0, "y": 0, "rotation": 0})          # 벽에 딱 붙임 → 설치 여유 실패
    assert {c["rule"]: c["outcome"] for c in tight["checks"]}["설치 여유"] == "실패"
    assert color_of(stage_of(ok), "Body") == ((0.93, 0.94, 0.95), 0.6)
    assert color_of(stage_of(tight), "Body") == (COLORS["실패"][0], 0.6)  # 색값은 화면과 함께 바뀐다(docs/10) — 실패 색인지만 본다


def test_설치_여유는_본체_둘레_바닥_띠로():
    stage = stage_of(kitchen_verdict())
    lo, hi = UsdGeom.Mesh(stage.GetDefaultPrim().GetChild("Clearance")).GetExtentAttr().Get()
    assert hi[1] < 0.003                                                   # 문 판보다 낮게
    # 뒤 50mm, 옆 50mm — 본체(±0.456, ±0.461)보다 그만큼 넓다
    assert lo[0] == pytest.approx(-0.506, abs=2e-3) and hi[0] == pytest.approx(0.506, abs=2e-3)
    assert lo[2] == pytest.approx(-0.511, abs=2e-3)


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_돌려_놓은_냉장고도_앞면이_나를_보게(rotation):
    # #50 리뷰 5: 방에서 돌려 놓으면 처음 볼 때 옆면·뒷면이 보이던 것
    room = dict(load("room_kitchen.json"), obstacles=[])
    v = judge(load("product_rm70f90.json"), room, {"x": 1500, "y": 1500, "rotation": rotation})
    stage = stage_of(v, rotation=rotation)
    root = stage.GetDefaultPrim()
    lo, hi = UsdGeom.Mesh(root.GetChild("Body")).GetExtentAttr().Get()
    assert lo == pytest.approx((-0.456, 0, -0.461), abs=1e-3) and hi == pytest.approx((0.456, 1.83, 0.461), abs=1e-3)
    for door in ("Door0", "Door1"):
        assert UsdGeom.Mesh(root.GetChild(door)).GetExtentAttr().Get()[1][2] > 0.461     # 문 판이 앞(+Z)으로
    # 왼쪽 경첩 문은 −X 쪽 — 거울상이 아니다
    assert UsdGeom.Mesh(root.GetChild("Door0")).GetExtentAttr().Get()[0][0] < 0


pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from arfit.api import app, get_db  # noqa: E402
from arfit.productdb import ProductDB  # noqa: E402

client = TestClient(app)


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    db = ProductDB(tmp_path / "products.db")
    db.seed_samples()
    app.dependency_overrides[get_db] = lambda: db
    yield
    app.dependency_overrides.clear()


def req_of(body) -> str:
    return base64.urlsafe_b64encode(json.dumps(body, ensure_ascii=False).encode()).decode().rstrip("=")


def test_주소에_판정_입력을_담아_보내면_USDZ():
    body = {"product": "rm70f90", "room": load("room_kitchen.json"), "placement": {"x": 1000, "y": 100, "rotation": 0}}
    r = client.get("/ar.usdz", params={"req": req_of(body)})
    assert r.status_code == 200
    assert r.headers["content-type"] == "model/vnd.usdz+zip"
    assert r.content[:2] == b"PK"
    assert client.get("/ar.usdz", params={"req": req_of(body)}).content == r.content    # 같은 입력은 같은 파일


def test_AR_도_판정과_같은_이유로_거절한다():
    assert client.get("/ar.usdz", params={"req": "!!!"}).status_code == 400
    body = {"product": "rm70f90", "room": load("room_kitchen.json"), "placement": {"x": 0, "y": 0, "rotation": 45}}
    r = client.get("/ar.usdz", params={"req": req_of(body)})
    assert r.status_code == 400 and "rotation" in r.json()["detail"]


def body_of(product="rm70f90"):
    return {"product": product, "room": load("room_kitchen.json"), "placement": {"x": 1000, "y": 100, "rotation": 0}}


def body_height(data: bytes) -> float:
    stage = open_usdz(data)          # stage 를 붙잡아 둔다 — 놓치면 prim 이 먼저 사라진다
    return UsdGeom.Mesh(stage.GetDefaultPrim().GetChild("Body")).GetExtentAttr().Get()[1][1]


def test_AR_상자는_판정기가_쓴_크기로_선다():
    # #50 리뷰: 제품 페이지 높이(page_size_mm)가 더 크면 판정은 그 값으로 하는데 AR 은 도면 높이로 그리던 것
    product = dict(load("product_rm70f90.json"))
    product["body"] = dict(product["body"], page_size_mm=[912, 1950, 922])
    client.put("/products/rm70f90", json=product)
    r = client.get("/ar.usdz", params={"req": req_of(body_of())})
    assert body_height(r.content) == pytest.approx(1.95, abs=1e-3)


def test_제품을_고치면_같은_주소라도_새_AR_파일():
    # #50 리뷰: 캐시 열쇠가 주소 글자뿐이라 PUT 으로 높이를 바꿔도 예전 1.83m 가 나오던 것
    req = req_of(body_of())
    first = client.get("/ar.usdz", params={"req": req})
    product = dict(load("product_rm70f90.json"))
    product["body"] = dict(product["body"], height=2000)
    client.put("/products/rm70f90", json=product)
    second = client.get("/ar.usdz", params={"req": req})
    assert body_height(first.content) == pytest.approx(1.83, abs=1e-3)
    assert body_height(second.content) == pytest.approx(2.0, abs=1e-3)
    assert first.headers["etag"] != second.headers["etag"]


def test_바뀐_것이_없으면_304_로_파일을_다시_안_보낸다():
    req = req_of(body_of())
    r = client.get("/ar.usdz", params={"req": req})
    assert r.headers["cache-control"] == "no-cache"
    again = client.get("/ar.usdz", params={"req": req}, headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304 and again.content == b""


def test_AR_주소가_너무_길면_414():
    assert client.get("/ar.usdz", params={"req": "a" * 20_000}).status_code == 414


def test_AR_주소도_회전을_되돌린다():
    body = {"product": "rm70f90", "room": load("room_kitchen.json"), "placement": {"x": 1500, "y": 1500, "rotation": 90}}
    stage = open_usdz(client.get("/ar.usdz", params={"req": req_of(body)}).content)
    lo, hi = UsdGeom.Mesh(stage.GetDefaultPrim().GetChild("Body")).GetExtentAttr().Get()
    assert hi[0] == pytest.approx(0.456, abs=1e-3) and hi[2] == pytest.approx(0.461, abs=1e-3)


@pytest.mark.parametrize("placement", [{"x": 1000, "y": 100, "rotation": 0},      # 통과
                                       {"x": 0, "y": 0, "rotation": 0},           # 벽에 딱 붙임 — 설치 여유 실패
                                       {"x": 1000, "y": 1300, "rotation": 90}])   # 식탁 쪽
def test_AR_파일_안_이름은_모두_영문_숫자(placement):
    # #57 리뷰: 재질 이름에 한글(Body_실패)이 들어가 오래된 OpenUSD(아이폰)에서 경계·실패 상자만 안 열릴 수 있던 것.
    # 통과 배치만 보던 ARKit 규칙 테스트로는 못 잡아서, 결과가 다른 배치마다 모든 경로를 본다
    room = dict(load("room_kitchen.json"), obstacles=[{"name": "식탁", "rect": [100, 1900, 800, 700]}])
    v = judge(load("product_rm70f90.json"), room, placement)
    stage = stage_of(v, rotation=placement["rotation"])
    paths = [str(p.GetPath()) for p in stage.Traverse()]
    assert all(path.isascii() for path in paths), [p for p in paths if not p.isascii()]


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_되돌린_문_판은_판정기의_문_영역을_같은_회전으로_되돌린_것과_같다(rotation):
    # #57 리뷰: 회전 테스트가 범위(앞쪽에 있나)만 봐서 — 문마다 판정기 sweeps 를 직접 되돌려 AR 문 판과 맞춰 본다
    from shapely import affinity
    from shapely.geometry import Polygon

    room = dict(load("room_kitchen.json"), obstacles=[])
    v = judge(load("product_rm70f90.json"), room, {"x": 1500, "y": 1500, "rotation": rotation})
    stage = stage_of(v, rotation=rotation)          # stage 를 붙잡아 둔다
    root = stage.GetDefaultPrim()
    c = Polygon(v["geometry"]["body"]).centroid
    for i, coords in enumerate(v["geometry"]["sweeps"].values()):
        want = affinity.rotate(Polygon(coords), -rotation, origin=(c.x, c.y))
        x0, z0, x1, z1 = ((b - o) / 1000 for b, o in zip(want.bounds, (c.x, c.y, c.x, c.y)))
        lo, hi = UsdGeom.Mesh(root.GetChild(f"Door{i}")).GetExtentAttr().Get()
        assert (lo[0], lo[2], hi[0], hi[2]) == pytest.approx((x0, z0, x1, z1), abs=1e-4)


def test_코드가_바뀌면_같은_주소라도_ETag_가_바뀐다(monkeypatch):
    # #54 리뷰: ETag 에 코드 버전이 없어 다시 배포해도 브라우저가 예전 파일을 쓸 수 있던 것
    import arfit.api as api

    req = req_of(body_of())
    first = client.get("/ar.usdz", params={"req": req}).headers["etag"]
    monkeypatch.setattr(api, "CODE_VERSION", "다른버전")
    second = client.get("/ar.usdz", params={"req": req})
    assert second.headers["etag"] != first
    assert client.get("/ar.usdz", params={"req": req}, headers={"If-None-Match": first}).status_code == 200


# ---- 실물처럼 (#84): looks.json 의 색·마감·앞면 칸 ----

from arfit.arscene import FINISH, HANDLES, front_rows, linear, load_looks, look_of


def look_stage(verdict, model="RM70F90M2D", product=None, rotation=0):
    product = product or json.loads((REPO / "extraction" / "products" / f"{model}.json").read_text(encoding="utf-8"))
    return open_usdz(build_usdz(verdict, 1830, rotation, look_of(product)))


def test_겉모습_표는_칸이_다_맞다():
    looks = load_looks()
    assert len(looks) >= 29
    for model, look in looks.items():
        assert len(look["rgb"]) == 7 and int(look["rgb"][1:], 16) >= 0, model
        assert look["finish"] in FINISH and look["handle"] in HANDLES, model
        assert look["source"].startswith("https://"), model
        if "front" in look:
            assert sum(w for _, w in look["front"]) == pytest.approx(1.0), model


def test_앞면_칸은_문_이름과_서랍으로():
    four = {"doors": [{"name": n} for n in ("상단 왼쪽", "상단 오른쪽", "하단 왼쪽", "하단 오른쪽")]}
    assert front_rows(four) == [[2, 0.55], [2, 0.45]]
    assert front_rows({"doors": [{"name": "왼쪽"}, {"name": "오른쪽"}]}) == [[2, 1.0]]
    assert front_rows({"doors": [{"name": "문"}], "drawers": [{"name": "서랍"}]}) == [[1, 0.75], [1, 0.25]]


def test_모르는_모델은_예전처럼_반투명_상자():
    assert look_of({"model": "NOPE123", "doors": []}) is None


def test_실물처럼이면_본체는_제품_색으로_불투명하고_크기는_그대로():
    stage = look_stage(kitchen_verdict())
    root = stage.GetDefaultPrim()
    names = [p.GetName() for p in root.GetChildren()]
    assert {"Status", "Body", "Seams"} <= set(names)
    rgb, alpha = color_of(stage, "Body")
    assert alpha == 1.0 and rgb == tuple(round(v, 2) for v in linear(load_looks()["RM70F90M2D"]["rgb"]))
    lo, hi = UsdGeom.Mesh(root.GetChild("Body")).GetExtentAttr().Get()
    assert lo == pytest.approx((-0.456, 0, -0.461), abs=1e-3) and hi == pytest.approx((0.456, 1.83, 0.461), abs=1e-3)


def test_실물처럼이면_판정_색은_바닥_테두리에():
    room = dict(load("room_kitchen.json"), obstacles=[])
    ok = judge(load("product_rm70f90.json"), room, {"x": 1000, "y": 100, "rotation": 0})
    tight = judge(load("product_rm70f90.json"), room, {"x": 0, "y": 0, "rotation": 0})
    assert color_of(look_stage(ok), "Status")[0] == tuple(round(v, 2) for v in COLORS["통과"][0])
    assert color_of(look_stage(tight), "Status")[0] == tuple(round(v, 2) for v in COLORS["실패"][0])
    stage = look_stage(ok)                                      # stage 를 붙잡아 둔다
    lo, hi = UsdGeom.Mesh(stage.GetDefaultPrim().GetChild("Status")).GetExtentAttr().Get()
    assert hi[1] < 0.003 and hi[0] == pytest.approx(0.456 + 0.04, abs=2e-3)       # 문 판보다 낮게, 본체보다 40mm 넓게


def test_4도어는_가로_틈과_세로_틈():
    stage = look_stage(kitchen_verdict())                       # RM70F90M2D: 상단·하단 각 2문
    lo, hi = UsdGeom.Mesh(stage.GetDefaultPrim().GetChild("Seams")).GetExtentAttr().Get()
    assert hi[2] == pytest.approx(0.461 + 0.002, abs=1e-4)     # 앞면에 붙어 있다
    assert lo[1] < 0.1 and hi[1] > 1.7                          # 아래 칸부터 위 칸까지 세로 틈


def test_스퀘어_핸들만_손잡이를_그린다():
    lg_stage, ss_stage = look_stage(kitchen_verdict(), "M876GBB231"), look_stage(kitchen_verdict(), "RM70F90M2D")
    lg, ss = lg_stage.GetDefaultPrim(), ss_stage.GetDefaultPrim()
    assert lg.GetChild("Handles") and not ss.GetChild("Handles")
    lo, hi = UsdGeom.Mesh(lg.GetChild("Handles")).GetExtentAttr().Get()
    assert lo[2] > 0.461                                        # 앞면보다 앞으로 나온다


def test_뚜껑형은_윗면에_뚜껑_틈():
    product = json.loads((REPO / "extraction" / "products" / "RP22C3231Z3.json").read_text(encoding="utf-8"))
    room = dict(load("room_kitchen.json"), obstacles=[])
    v = judge(product, room, {"x": 1000, "y": 100, "rotation": 0})
    stage = open_usdz(build_usdz(v, 973, 0, look_of(product)))
    lo, hi = UsdGeom.Mesh(stage.GetDefaultPrim().GetChild("Seams")).GetExtentAttr().Get()
    assert hi[1] == pytest.approx(0.975, abs=1e-3)              # 윗면 위로 2mm


@pytest.mark.parametrize("model", ["RM70F90M2D", "M876GBB231", "Z334GBB122", "RP22C3231Z3"])
def test_실물처럼도_USD_검사를_통과하고_이름은_영문(model):
    product = json.loads((REPO / "extraction" / "products" / f"{model}.json").read_text(encoding="utf-8"))
    room = dict(load("room_kitchen.json"), obstacles=[])
    v = judge(product, room, {"x": 1000, "y": 100, "rotation": 0})
    stage = open_usdz(build_usdz(v, product["body"]["height"], 0, look_of(product)))
    reg = UsdValidation.ValidationRegistry()
    validators = [reg.GetOrLoadValidatorByName(m.name) for m in reg.GetAllValidatorMetadata() if not m.isSuite]
    assert UsdValidation.ValidationContext(validators).Validate(stage) == []
    assert all(str(p.GetPath()).isascii() for p in stage.Traverse())


def test_AR_주소로_받으면_아는_모델은_실물처럼():
    stage = open_usdz(client.get("/ar.usdz", params={"req": req_of(body_of())}).content)
    assert stage.GetDefaultPrim().GetChild("Status")             # 샘플 rm70f90 = RM70F90M2D
