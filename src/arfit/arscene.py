"""판정 결과 → USDZ (#33) — 아이폰 Safari 의 AR Quick Look 으로 실제 자리 위에 띄운다.

장면: 냉장고 본체(반투명 상자, 제품 높이 — 본체·설치 여유·위 여유 중 가장 나쁜 결과 색), 설치 여유(본체 둘레 바닥 띠),
문이 도는 영역·서랍(바닥에 깐 얇은 판, 판정 결과 색).
겉모습(looks.json)을 아는 모델은 본체를 실물처럼 그린다 (#84): 제품 색의 불투명 본체(세로 모서리 둥글게), 문 사이 틈,
손잡이. 그때 판정 색은 본체 대신 본체 둘레 바닥 테두리(Status)에 칠한다.
단위 m, Y 가 위. 평면 (x, y)mm → (X, Z)m — 스캔 변환(#10)과 같은 방향이라 거울상이 아니다.
원점은 냉장고 본체 바닥의 가운데: Quick Look 에서 놓으면 냉장고가 손가락 밑에 온다.
방에서 냉장고를 돌려 놓았어도(rotation 90·180·270) 장면은 되돌려서 냉장고 앞면이 늘 +Z(처음 볼 때 나를 보는 쪽)를 향한다.

usd-core(pxr) 가 필요하다 — pip install usd-core
"""

from __future__ import annotations

import json
import os
import pathlib
import tempfile

import shapely
from shapely import affinity
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.ops import unary_union
from shapely.geometry.polygon import orient

# 판정 결과 → (색 RGB, 불투명도). 화면(web/style.css)의 통과·제한/경계·실패 색과 맞춘다
# 경계(주황)와 실패(진한 빨강)는 밝기를 벌려 색약에서도 구분되게 (docs/10_화면_다듬기.md)
COLORS = {
    "통과": ((0.11, 0.31, 0.85), 0.45),
    "제한": ((0.68, 0.33, 0.09), 0.5),
    "경계": ((0.68, 0.33, 0.09), 0.5),
    "실패": ((0.50, 0.11, 0.11), 0.55),
}
BODY_COLOR = ((0.93, 0.94, 0.95), 0.6)
SEVERITY = ["통과", "제한", "경계", "실패"]
BODY_RULES = ("본체", "설치 여유", "위 여유")    # 냉장고 상자 색을 정하는 판정 — 반입은 AR 에 안 나온다
CLEARANCE_ALPHA = 0.3
SLAB_M = 0.015           # 바닥에 까는 판 두께 — 바닥과 겹쳐 깜빡이지 않게 살짝 띄운다
LIFT_M = 0.003

# 실물처럼 그릴 때 (#84)
LOOKS_PATH = pathlib.Path(__file__).with_name("looks.json")
FINISH = {"glass": (0.2, 0.0), "matte": (0.55, 0.0), "metal": (0.35, 0.4), "steel": (0.3, 0.5)}   # (거칠기, 금속성)
HANDLES = {"bar", "pocket", "hidden", "none"}   # 그리는 건 bar(밖으로 나온 막대)뿐. 포켓·숨은형은 문 안에 있다
CORNER_MM = 25           # 본체 세로 모서리 둥글기
SEAM_MM = 6              # 문 사이 틈 폭
SEAM_RGB = (0.16, 0.17, 0.18)
HANDLE_RGB = (0.6, 0.61, 0.62)
STATUS_MM = 40           # 판정 색 바닥 테두리 폭
CHEST_MM = 1100          # 이보다 낮으면 뚜껑형(위로 여는 김치냉장고)


def load_looks() -> dict:
    return json.loads(LOOKS_PATH.read_text(encoding="utf-8"))["models"]


def front_rows(product: dict) -> list[list]:
    """앞면 칸 [문 개수, 높이 비율] (위에서부터) — 문 이름의 상단·하단과 서랍 수로. looks.json 에 front 가 없을 때"""
    doors = product.get("doors") or []
    top = [d for d in doors if "상단" in str(d.get("name", ""))]
    bottom = [d for d in doors if "하단" in str(d.get("name", ""))]
    rows = [[len(top), 0.55], [len(bottom), 0.45]] if top and bottom else [[max(len(doors), 1), 1.0]]
    drawers = min(len(product.get("drawers") or []), 2)
    if drawers:
        rows = [[n, w * (1 - 0.25 * drawers)] for n, w in rows] + [[1, 0.25]] * drawers
    return rows


def look_of(product: dict) -> dict | None:
    """제품 → 겉모습 (모르는 모델은 None — 예전처럼 반투명 상자)"""
    look = load_looks().get(str(product.get("model", "")).upper())
    if look is None:
        return None
    return {**look, "front": look.get("front") or front_rows(product), "lids": max(len(product.get("doors") or []), 1)}


def linear(hex_rgb: str) -> tuple:
    """'#D0D3D4' → UsdPreviewSurface 의 선형 색 (화면의 sRGB 값을 그대로 넣으면 AR 에서 더 밝게 보인다)"""
    c = [int(hex_rgb[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)


def _shapes(coords) -> list[Polygon]:
    """verdict.geometry 의 좌표(점 목록, 또는 점 목록의 목록) → 다각형들"""
    if not coords:
        return []
    rings = coords if isinstance(coords[0][0], (list, tuple)) else [coords]
    out = []
    for ring in rings:
        if len(ring) >= 3:
            p = Polygon(ring).buffer(0)
            out += list(p.geoms) if isinstance(p, MultiPolygon) else [p] if not p.is_empty else []
    return out


def _prism(poly: Polygon, bottom: float, top: float, origin) -> tuple[list, list, list]:
    """평면 다각형(mm)을 bottom~top(m) 높이로 세운 기둥 → (points, faceVertexCounts, faceVertexIndices)"""
    ox, oy = origin
    points, counts, indices = [], [], []

    def add(p3):
        points.append(p3)
        return len(points) - 1

    def face(ids, want):
        # 면의 법선이 want 쪽을 보게 감는 방향을 맞춘다 (뒤집힌 면은 Quick Look 에서 안 보일 수 있다)
        a, b, c = (points[i] for i in ids[:3])
        u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        if n[0] * want[0] + n[1] * want[1] + n[2] * want[2] < 0:
            ids = list(reversed(ids))
        counts.append(len(ids))
        indices.extend(ids)

    def xz(p):
        return ((p[0] - ox) / 1000, (p[1] - oy) / 1000)

    # 위·아래 면 — 오목한 모양(문이 도는 부채꼴)도 되도록 제약 들로네 삼각분할
    for tri in shapely.constrained_delaunay_triangles(poly).geoms:
        ring = list(tri.exterior.coords)[:3]
        for y, want in ((top, (0, 1, 0)), (bottom, (0, -1, 0))):
            face([add((x, y, z)) for x, z in map(xz, ring)], want)
    # 옆면 — 바깥 고리를 반시계로 맞추면 변 p→q 의 바깥쪽은 (dy, -dx)
    ccw = orient(poly, 1.0)
    for ring in [ccw.exterior, *ccw.interiors]:
        pts = list(ring.coords)
        for p, q in zip(pts, pts[1:]):
            (px, pz), (qx, qz) = xz(p), xz(q)
            out = (qz - pz, 0, -(qx - px))
            ids = [add((px, bottom, pz)), add((qx, bottom, qz)), add((qx, top, qz)), add((px, top, pz))]
            face(ids, out)
    return points, counts, indices


def build_stage(verdict: dict, height_mm: float | None, path: pathlib.Path, rotation: float = 0, look: dict | None = None):
    from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade

    stage = Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    root = UsdGeom.Xform.Define(stage, "/arfit")
    stage.SetDefaultPrim(root.GetPrim())
    UsdGeom.Scope.Define(stage, "/arfit/Materials")

    materials = {}

    def material(name, rgb, opacity, roughness=0.8, metallic=0.0):
        if name not in materials:
            m = UsdShade.Material.Define(stage, f"/arfit/Materials/{name}")
            s = UsdShade.Shader.Define(stage, f"/arfit/Materials/{name}/Surface")
            s.CreateIdAttr("UsdPreviewSurface")
            s.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*rgb))
            s.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(opacity)
            s.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(roughness)
            if metallic:
                s.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(metallic)
            m.CreateSurfaceOutput().ConnectToSource(s.ConnectableAPI(), "surface")
            materials[name] = m
        return materials[name]

    geo = verdict["geometry"]
    body = _shapes(geo["body"])
    if not body:
        raise ValueError("verdict 에 본체 모양이 없습니다")
    c = body[0].centroid
    origin = (c.x, c.y)

    def upright(polys):
        # 방에서 돌려 놓은 만큼 되돌린다 — 판정기의 place 와 같은 회전(shapely rotate)을 반대로
        return [affinity.rotate(poly, -rotation, origin=origin) for poly in polys] if rotation else polys

    body = upright(body)

    def mesh(path_, polys, bottom, top, mat):
        parts(path_, [(poly, bottom, top) for poly in polys], mat)

    def parts(path_, pieces, mat):
        # 높이가 서로 다른 기둥 여러 개(문 틈·손잡이)를 Mesh 하나로
        pts, counts, idx = [], [], []
        for poly, bottom, top in pieces:
            p, n, i = _prism(poly, bottom, top, origin)
            idx += [k + len(pts) for k in i]
            pts += p
            counts += n
        if not pts:
            return
        m = UsdGeom.Mesh.Define(stage, path_)
        m.CreatePointsAttr([Gf.Vec3f(*p) for p in pts])
        m.CreateFaceVertexCountsAttr(counts)
        m.CreateFaceVertexIndicesAttr(idx)
        m.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
        m.CreateExtentAttr(UsdGeom.PointBased.ComputeExtent(m.GetPointsAttr().Get()))
        UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(mat)

    rules = {c_["rule"]: c_["outcome"] for c_ in verdict["checks"]}
    outcome = {r.split("— ", 1)[1]: o for r, o in rules.items() if r.startswith("문 열림")}
    for i, (name, coords) in enumerate((geo.get("sweeps") or {}).items()):
        rgb, alpha = COLORS.get(outcome.get(name, "통과"), COLORS["통과"])
        kind = outcome.get(name, "통과")
        mesh(f"/arfit/Door{i}", upright(_shapes(coords)), LIFT_M, LIFT_M + SLAB_M, material(f"Door_{list(COLORS).index(kind)}", rgb, alpha))
    drawer_out = {r.split("— ", 1)[1]: o for r, o in rules.items() if r.startswith("서랍")}
    for i, (name, coords) in enumerate((geo.get("drawers") or {}).items()):
        rgb, alpha = COLORS.get(drawer_out.get(name, "통과"), COLORS["통과"])
        mesh(f"/arfit/Drawer{i}", upright(_shapes(coords)), LIFT_M * 2, LIFT_M * 2 + SLAB_M, material(f"Drawer_{i}", rgb, alpha))
    # 설치 여유 — 본체 둘레의 이격 공간을 바닥 띠로 (문 판보다 얇고 아래에)
    clear = upright(_shapes(geo.get("clearance")))
    ring = unary_union(clear).difference(unary_union(body)) if clear else Polygon()
    ring_polys = [g for g in getattr(ring, "geoms", [ring]) if isinstance(g, Polygon) and not g.is_empty]
    if ring_polys:
        kind = rules.get("설치 여유", "통과")
        rgb, _ = COLORS.get(kind, COLORS["통과"])
        mesh("/arfit/Clearance", ring_polys, LIFT_M / 3, LIFT_M * 2 / 3, material(f"Clearance_{SEVERITY.index(kind) if kind in SEVERITY else 0}", rgb, CLEARANCE_ALPHA))
    # 본체 — 본체·설치 여유·위 여유 중 가장 나쁜 결과의 색. 다 통과면 흰색
    worst = max((rules[r] for r in BODY_RULES if r in rules), key=lambda o: SEVERITY.index(o) if o in SEVERITY else 0, default="통과")
    top = (height_mm or 1800) / 1000
    if look:
        _real_body(look, body, top, worst, mesh, parts, material)
    else:
        body_rgb, body_alpha = (BODY_COLOR if worst == "통과" else (COLORS[worst][0], 0.6))
        # 재질 이름(USD 경로)은 영문·숫자만 — 한글(Body_실패)은 OpenUSD 24.03 이전에서 잘못된 이름이라 아이폰에서 안 열릴 수 있다
        body_mat = "Body" if worst == "통과" else f"Body_{SEVERITY.index(worst) if worst in SEVERITY else 0}"
        mesh("/arfit/Body", body, 0.0, top, material(body_mat, body_rgb, body_alpha))
    stage.GetRootLayer().Save()
    return stage


def _real_body(look: dict, body: list[Polygon], top: float, worst: str, mesh, parts, material):
    """실물처럼: 판정 색 바닥 테두리(Status), 제품 색 본체(Body), 문 틈(Seams), 손잡이(Handles). 앞면은 평면 +y(장면 +Z)"""
    shape = unary_union(body)
    rgb, _ = COLORS.get(worst, COLORS["통과"])
    ring = shape.buffer(STATUS_MM, join_style="mitre").difference(shape)
    # 설치 여유 띠(LIFT 의 1/3~2/3)와 문 판(LIFT 부터) 사이 높이 — 겹쳐 깜빡이지 않게
    mesh("/arfit/Status", [g for g in getattr(ring, "geoms", [ring]) if not g.is_empty], LIFT_M * 0.75, LIFT_M * 0.95,
         material(f"Status_{SEVERITY.index(worst) if worst in SEVERITY else 0}", rgb, 0.85))

    rough, metal = FINISH.get(look.get("finish"), FINISH["matte"])
    rounded = [p.buffer(-CORNER_MM).buffer(CORNER_MM) if min(_size(p)) > 4 * CORNER_MM else p for p in body]
    mesh("/arfit/Body", rounded, 0.0, top, material("Look", linear(look["rgb"]), 1.0, rough, metal))

    x0, y0, x1, y1 = shape.bounds
    front, half, inset = y1, SEAM_MM / 2, CORNER_MM
    proud = lambda xa, xb: box(xa, front - 1, xb, front + 2)            # 앞면에 1mm 묻고 2mm 나오게 — 겹쳐 깜빡이지 않게
    seams, handles = [], []
    if top * 1000 < CHEST_MM:
        # 뚜껑형: 윗면을 뚜껑 수만큼 나누고, 앞면에 뚜껑 아랫선
        lids = look.get("lids", 1)
        for k in range(1, lids):
            xs = x0 + (x1 - x0) * k / lids
            seams.append((box(xs - half, y0 + inset, xs + half, y1 - inset), top - 0.001, top + 0.002))
        seams.append((proud(x0 + inset, x1 - inset), top - 0.06 - half / 1000, top - 0.06 + half / 1000))
    else:
        rows = look["front"]
        total = sum(w for _, w in rows) or 1
        hi = top
        for r, (cols, w) in enumerate(rows):
            h = top * w / total
            lo = hi - h
            if r:                                                          # 칸 사이 가로 틈
                seams.append((proud(x0 + inset, x1 - inset), hi - half / 1000, hi + half / 1000))
            for k in range(1, cols):                                       # 한 칸 안의 세로 틈 (양문)
                xs = x0 + (x1 - x0) * k / cols
                seams.append((proud(xs - half, xs + half), lo + 0.005, hi - 0.005))
            if look.get("handle") == "bar":
                handles += _handles(cols, w / total, lo, hi, r == 0, x0, x1, front)
            hi = lo
    parts("/arfit/Seams", seams, material("Seam", SEAM_RGB, 1.0, 0.6))
    if handles:
        parts("/arfit/Handles", handles, material("Handle", HANDLE_RGB, 1.0, 0.35, 0.4))


def _size(poly: Polygon) -> tuple[float, float]:
    x0, y0, x1, y1 = poly.bounds
    return x1 - x0, y1 - y0


def _handles(cols: int, share: float, lo: float, hi: float, first: bool, x0: float, x1: float, front: float) -> list:
    """스퀘어 핸들: 문은 세로 막대(맨 위 칸은 아래쪽, 나머지는 위쪽 — 손이 가는 높이), 서랍은 위쪽 가로 막대"""
    bar = lambda xa, xb: box(xa, front + 5, xb, front + 30)               # 앞으로 25mm 나온 막대
    h = hi - lo
    if cols == 1 and share < 0.3:                                          # 서랍
        cx, half = (x0 + x1) / 2, (x1 - x0) * 0.2
        return [(bar(cx - half, cx + half), hi - 0.07, hi - 0.05)]
    length = min(0.35 * h, 0.4)
    b, t = (lo + 0.1 * h, lo + 0.1 * h + length) if first else (hi - 0.1 * h - length, hi - 0.1 * h)
    if cols >= 2:
        cx = (x0 + x1) / 2
        return [(bar(cx - 60, cx - 40), b, t), (bar(cx + 40, cx + 60), b, t)]
    return [(bar(x0 + 50, x0 + 70), b, t)]


def _ascii_tmpdir() -> str | None:
    """USD 는 Windows 에서 한글이 든 경로(C:\\Users\\이예건\\...)로 USDZ 를 못 만든다.
    임시 폴더가 그렇다면 영문만으로 된 공용 폴더(C:\\Users\\Public 등)에 잠깐 만들고 지운다. 리눅스(배포)에선 그대로"""
    base = tempfile.gettempdir()
    if base.isascii():
        return None
    for d in (os.environ.get("PUBLIC"), os.environ.get("PROGRAMDATA")):
        if d and d.isascii() and os.path.isdir(d) and os.access(d, os.W_OK):
            return d
    return None


def build_usdz(verdict: dict, height_mm: float | None, rotation: float = 0, look: dict | None = None) -> bytes:
    """판정 결과 → USDZ 파일 내용. rotation 은 placement 의 회전 — 되돌려서 앞면이 +Z 를 보게. look 은 look_of(제품)"""
    from pxr import UsdUtils

    with tempfile.TemporaryDirectory(dir=_ascii_tmpdir()) as tmp:
        src, dst = pathlib.Path(tmp) / "arfit.usdc", pathlib.Path(tmp) / "arfit.usdz"
        build_stage(verdict, height_mm, src, rotation, look)
        if not UsdUtils.CreateNewARKitUsdzPackage(str(src), str(dst)):
            raise RuntimeError("USDZ 를 만들지 못했습니다")
        return dst.read_bytes()
