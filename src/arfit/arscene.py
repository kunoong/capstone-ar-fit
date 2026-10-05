"""판정 결과 → USDZ (#33) — 아이폰 Safari 의 AR Quick Look 으로 실제 자리 위에 띄운다.

장면: 냉장고 본체(반투명 상자, 제품 높이)와 문이 도는 영역·서랍(바닥에 깐 얇은 판, 판정 결과 색).
단위 m, Y 가 위. 평면 (x, y)mm → (X, Z)m — 스캔 변환(#10)과 같은 방향이라 거울상이 아니다.
원점은 냉장고 본체 바닥의 가운데: Quick Look 에서 놓으면 냉장고가 손가락 밑에 온다.

usd-core(pxr) 가 필요하다 — pip install usd-core
"""

from __future__ import annotations

import os
import pathlib
import tempfile

import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.polygon import orient

# 판정 결과 → (색 RGB, 불투명도). 화면(web/style.css)의 통과·제한/경계·실패 색과 맞춘다
COLORS = {
    "통과": ((0.12, 0.37, 0.68), 0.45),
    "제한": ((0.85, 0.6, 0.1), 0.5),
    "경계": ((0.85, 0.6, 0.1), 0.5),
    "실패": ((0.7, 0.15, 0.12), 0.55),
}
BODY_COLOR = ((0.93, 0.94, 0.95), 0.6)
SLAB_M = 0.015           # 바닥에 까는 판 두께 — 바닥과 겹쳐 깜빡이지 않게 살짝 띄운다
LIFT_M = 0.003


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


def build_stage(verdict: dict, height_mm: float | None, path: pathlib.Path):
    from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade

    stage = Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    root = UsdGeom.Xform.Define(stage, "/arfit")
    stage.SetDefaultPrim(root.GetPrim())
    UsdGeom.Scope.Define(stage, "/arfit/Materials")

    materials = {}

    def material(name, rgb, opacity):
        if name not in materials:
            m = UsdShade.Material.Define(stage, f"/arfit/Materials/{name}")
            s = UsdShade.Shader.Define(stage, f"/arfit/Materials/{name}/Surface")
            s.CreateIdAttr("UsdPreviewSurface")
            s.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*rgb))
            s.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(opacity)
            s.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.8)
            m.CreateSurfaceOutput().ConnectToSource(s.ConnectableAPI(), "surface")
            materials[name] = m
        return materials[name]

    geo = verdict["geometry"]
    body = _shapes(geo["body"])
    if not body:
        raise ValueError("verdict 에 본체 모양이 없습니다")
    c = body[0].centroid
    origin = (c.x, c.y)

    def mesh(path_, polys, bottom, top, mat):
        pts, counts, idx = [], [], []
        for poly in polys:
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

    outcome = {c_["rule"].split("— ", 1)[1]: c_["outcome"] for c_ in verdict["checks"] if c_["rule"].startswith("문 열림")}
    for i, (name, coords) in enumerate((geo.get("sweeps") or {}).items()):
        rgb, alpha = COLORS.get(outcome.get(name, "통과"), COLORS["통과"])
        kind = outcome.get(name, "통과")
        mesh(f"/arfit/Door{i}", _shapes(coords), LIFT_M, LIFT_M + SLAB_M, material(f"Door_{list(COLORS).index(kind)}", rgb, alpha))
    drawer_out = {c_["rule"].split("— ", 1)[1]: c_["outcome"] for c_ in verdict["checks"] if c_["rule"].startswith("서랍")}
    for i, (name, coords) in enumerate((geo.get("drawers") or {}).items()):
        rgb, alpha = COLORS.get(drawer_out.get(name, "통과"), COLORS["통과"])
        mesh(f"/arfit/Drawer{i}", _shapes(coords), LIFT_M * 2, LIFT_M * 2 + SLAB_M, material(f"Drawer_{i}", rgb, alpha))
    top = (height_mm or 1800) / 1000
    mesh("/arfit/Body", body, 0.0, top, material("Body", *BODY_COLOR))
    stage.GetRootLayer().Save()
    return stage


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


def build_usdz(verdict: dict, height_mm: float | None) -> bytes:
    """판정 결과 → USDZ 파일 내용"""
    from pxr import UsdUtils

    with tempfile.TemporaryDirectory(dir=_ascii_tmpdir()) as tmp:
        src, dst = pathlib.Path(tmp) / "arfit.usdc", pathlib.Path(tmp) / "arfit.usdz"
        build_stage(verdict, height_mm, src)
        if not UsdUtils.CreateNewARKitUsdzPackage(str(src), str(dst)):
            raise RuntimeError("USDZ 를 만들지 못했습니다")
        return dst.read_bytes()
