from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

DEFAULT_DOOR_THICKNESS = 60.0
DEFAULT_MAX_ANGLE = 90.0
THICKNESS_RANGE = (30.0, 250.0)
INSET_RANGE = (-30.0, 150.0)
PIVOT_TOLERANCE = 5.0
# 문 열린 값(90° 깊이·앞 돌출·각도별 깊이)이 없는 도면은 기본 모델을 쓰는데, 본 시험 20장에서
# 기본 모델이 문 앞을 21~81mm 작게 잡았다(docs/09_로그.md). 그래서 이런 문은 앞으로 이만큼 더 잡는다.
FRONT_SAFETY = 90.0


@dataclass
class Door:
    name: str
    hinge: str
    length: float
    thickness: float
    max_angle: float
    axis_y: float
    inset: float = 0.0
    pivot: float = 0.0
    front_margin: float = 0.0


@dataclass
class Drawer:
    name: str
    pullout: float


@dataclass
class Product:
    model: str
    width: float
    depth_total: float
    depth_front: float
    height: float | None
    doors: list[Door]
    drawers: list[Drawer]
    rear: float
    side: float
    top: float
    side_hinge_extra: float
    defaults_used: list[str] = field(default_factory=list)
    calibration: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    depth_without_door: float | None = None


class InputError(ValueError):
    """입력 모양이 약속(docs/02_설계.md)과 다를 때. API 는 이것을 400 으로 돌려준다."""


def _num(v, name: str = "숫자 칸"):
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise InputError(f"{name} 은(는) 숫자여야 합니다 (받은 값: {v!r})")
    try:
        f = float(v)
    except OverflowError:
        raise InputError(f"{name} 이(가) 너무 큽니다") from None
    if not math.isfinite(f):
        raise InputError(f"{name} 에 NaN·무한대가 들어 있습니다")
    return f


def _nonneg(v, name: str):
    f = _num(v, name)
    if f is not None and f < 0:
        raise InputError(f"{name} 은(는) 0 이상이어야 합니다 (받은 값: {f:g})")
    return f


def _positive(v, name: str):
    f = _num(v, name)
    if f is not None and f <= 0:
        raise InputError(f"{name} 은(는) 0 보다 커야 합니다 (받은 값: {f:g})")
    return f


def _ok(v, rng):
    return rng[0] <= v <= rng[1]


def calibrate(door: Door, depth_total: float, depth_open90: float, protrusion: float | None,
              thickness_known: bool = False) -> str | None:
    s_sum = depth_total + door.length - depth_open90
    if protrusion is not None and door.max_angle > 90:
        th = math.radians(door.max_angle)
        c, s = -math.cos(th), math.sin(th)
        inset = (door.length * c + s_sum * s - protrusion) / (1 + c + s)
        thickness = s_sum - inset
        # 경첩 축에서 문 앞면까지(thickness)가 도면의 문 두께보다 얇으면, 두께는 그대로 두고 축을 문 안쪽으로 옮긴다.
        # 90° 깊이와 옆 돌출은 축에서 문 앞면까지의 거리만으로 정해지므로 두 값은 그대로 맞는다.
        if thickness_known and -PIVOT_TOLERANCE <= thickness <= door.thickness + PIVOT_TOLERANCE and _ok(inset, INSET_RANGE):
            door.inset, door.pivot = inset, door.thickness - thickness
            door.axis_y = depth_total - thickness
            return (f"90° 깊이·최대 돌출로 경첩 축을 옆에서 {inset:.0f}mm, 문 뒷면에서 {door.pivot:.0f}mm 안쪽에 둠"
                    f" (두께 {door.thickness:.0f}mm · 문 길이 {door.length:.0f}mm 고정)")
        if _ok(thickness, THICKNESS_RANGE) and _ok(inset, INSET_RANGE):
            door.inset, door.thickness = inset, thickness
            door.axis_y = depth_total - thickness
            return f"90° 깊이·최대 돌출로 두께 {thickness:.0f}mm, 경첩 안쪽 {inset:.0f}mm 보정 (문 길이 {door.length:.0f}mm 고정)"
    if _ok(s_sum, THICKNESS_RANGE):
        door.inset, door.thickness = 0.0, s_sum
        door.axis_y = depth_total - s_sum
        return f"90° 깊이로 두께 {s_sum:.0f}mm 보정 (경첩 안쪽 0 가정)"
    door.length = depth_open90 - door.axis_y
    return f"도면 값이 서로 맞지 않아 문 길이를 {door.length:.0f}mm 로 보정 (경첩 모델과 어긋남 — 도면 확인 필요)"


def calibrate_at_angle(door: Door, depth_total: float, angle: float, depth: float) -> str:
    # 90° 보다 크게 연 상태의 전체 깊이 하나로 경첩 축의 앞뒤 위치(pivot)를 푼다. 옆 위치(inset)는 0 으로 둔다.
    # 문 끝의 가장 앞 = 전체 깊이 − 두께 + 문 길이·sinθ + pivot·(1 − cosθ)
    th = math.radians(angle)
    c, s = math.cos(th), math.sin(th)
    base = depth_total - door.thickness + door.length * s
    pivot = (depth - base) / (1 - c)
    if pivot < 0:
        return f"{angle:.0f}° 열린 깊이 {depth:.0f}mm 가 모델보다 작아 보정하지 않음 (공간을 넉넉하게 잡는 쪽)"
    if pivot > door.thickness + PIVOT_TOLERANCE:
        door.pivot = door.thickness
        door.axis_y = depth_total
        door.length = (depth - depth_total + door.thickness * c) / s
        return f"{angle:.0f}° 열린 깊이로 경첩 축을 문 앞면에 두고 문 길이를 {door.length:.0f}mm 로 늘림 (경첩 모델과 어긋남 — 도면 확인 필요)"
    door.pivot = min(pivot, door.thickness)
    door.axis_y = depth_total - door.thickness + door.pivot
    return f"{angle:.0f}° 열린 깊이 {depth:.0f}mm 로 경첩 축을 문 뒷면에서 {door.pivot:.0f}mm 안쪽에 둠"


PAGE_SIZE_TOL = 1.0
MAX_DOORS = 8


def apply_page_size(raw: dict) -> tuple[dict, list[str]]:
    """도면 크기와 제조사 제품 페이지 크기(body.page_size_mm = [가로, 높이, 깊이])가 다르면 큰 쪽을 쓴다.

    작은 값을 쓰면 틀린 "들어갑니다"가 나올 수 있기 때문이다(docs/09_로그.md 2026-09-30, RM70F90M2D 높이 23mm).
    깊이가 커지면 도면의 뒤쪽 기준 깊이 값(문 뺀 깊이, 90° 깊이, 각도별 깊이)도 같은 만큼 민다 — 본체가 뒤로 그만큼
    더 깊다고 보는 것이라, 문이 앞으로 나오는 거리는 도면 그대로이고 뒷벽에서 본 위치만 앞으로 간다.
    가로가 커지면 오른쪽으로 넓힌다(오른쪽 문 경첩도 같이 간다).
    """
    body = raw.get("body") or {}
    page = body.get("page_size_mm")
    if page is None:
        return raw, []
    if not isinstance(page, (list, tuple)) or len(page) != 3:
        raise InputError("body.page_size_mm 은 [가로, 높이, 깊이] 세 숫자여야 합니다")
    if any(v is None for v in page):
        raise InputError("body.page_size_mm 에 빈 값이 있습니다 — [가로, 높이, 깊이] 세 숫자여야 합니다")
    pw, ph, pd = (_positive(v, "body.page_size_mm") for v in page)
    out = json.loads(json.dumps(raw))
    b, rv = out["body"], out.setdefault("result_values", {}) or {}
    notes = []

    def bigger(key, page_v, label):
        cur = _num(b.get(key), f"body.{key}")
        if page_v is None or (cur is not None and page_v <= cur + PAGE_SIZE_TOL):
            return 0.0
        b[key] = page_v
        if cur is None:
            notes.append(f"도면에 {label}가 없어 제품 페이지 값 {page_v:.0f}mm 를 씀")
            return 0.0
        notes.append(f"도면({cur:.0f}mm)과 제품 페이지({page_v:.0f}mm)의 {label}가 달라 큰 값으로 판정함")
        return page_v - cur

    bigger("width", pw, "가로")
    bigger("height", ph, "높이")
    dd = bigger("depth_total", pd, "깊이")
    if dd:
        if b.get("depth_without_door") is not None:
            b["depth_without_door"] = _num(b["depth_without_door"]) + dd
        if rv.get("depth_open90") is not None:
            rv["depth_open90"] = _num(rv["depth_open90"]) + dd
        at = rv.get("depth_open_at_angle")
        if isinstance(at, dict) and at.get("depth") is not None:
            at["depth"] = _num(at["depth"]) + dd
    return out, notes


def normalize(raw: dict) -> Product:
    if not isinstance(raw, dict):
        raise InputError("product 는 {...} 모양이어야 합니다")
    body = raw.get("body", {})
    rv = raw.get("result_values", {}) or {}
    clr = raw.get("clearance", {}) or {}
    for name, part in (("body", body), ("result_values", rv), ("clearance", clr)):
        if not isinstance(part, dict):
            raise InputError(f"{name} 는 {{...}} 모양이어야 합니다")
    if not isinstance(raw.get("doors") or [], list) or not all(isinstance(d, dict) for d in raw.get("doors") or []):
        raise InputError("doors 는 [{...}, ...] 모양이어야 합니다")
    if not isinstance(raw.get("drawers") or [], list) or not all(isinstance(d, dict) for d in raw.get("drawers") or []):
        raise InputError("drawers 는 [{...}, ...] 모양이어야 합니다")
    raw, size_notes = apply_page_size(raw)
    body = raw.get("body", {})
    rv = raw.get("result_values", {}) or {}
    used: list[str] = []
    calib: dict = {}

    width = _positive(body.get("width"), "body.width")
    depth_total = _positive(body.get("depth_total"), "body.depth_total")
    _positive(body.get("height"), "body.height")
    if width is None or depth_total is None:
        raise ValueError("body.width 와 body.depth_total 은 반드시 있어야 합니다")
    depth_wo_door = _positive(body.get("depth_without_door"), "body.depth_without_door")
    if len(raw.get("doors") or []) > MAX_DOORS or len(raw.get("drawers") or []) > MAX_DOORS:
        raise InputError(f"문·서랍은 각각 {MAX_DOORS}개까지입니다")

    raw_doors = raw.get("doors") or []
    if not raw_doors:
        raw_doors = [{"name": "문", "hinge": "left"}]
        used.append("doors")
    door_count = len(raw_doors)

    doors: list[Door] = []
    known: dict[int, bool] = {}
    for i, d in enumerate(raw_doors):
        if d.get("hinge", "left") not in ("left", "right"):
            raise InputError(f"doors[{i}].hinge 는 left 또는 right 여야 합니다 (받은 값: {d.get('hinge')!r})")
        thickness = _positive(d.get("thickness"), f"doors[{i}].thickness")
        known[i] = thickness is not None
        if thickness is None:
            if depth_wo_door is not None and _ok(depth_total - depth_wo_door, THICKNESS_RANGE):
                thickness = depth_total - depth_wo_door
                used.append(f"doors[{i}].thickness=깊이 차이")
            else:
                thickness = DEFAULT_DOOR_THICKNESS
                used.append(f"doors[{i}].thickness=기본값")
        max_angle = _positive(d.get("max_angle"), f"doors[{i}].max_angle")
        if max_angle is not None and max_angle > 180:
            raise InputError(f"doors[{i}].max_angle 은(는) 180° 이하여야 합니다 (받은 값: {max_angle:g})")
        if max_angle is None:
            max_angle = DEFAULT_MAX_ANGLE
            used.append(f"doors[{i}].max_angle=기본값")
        length = _positive(d.get("width"), f"doors[{i}].width")
        if length is None:
            length = width / door_count
            used.append(f"doors[{i}].width=본체 폭/문 수")
        doors.append(Door(
            name=d.get("name", f"문{i + 1}"),
            hinge=d.get("hinge", "left"),
            length=length,
            thickness=thickness,
            max_angle=max_angle,
            axis_y=depth_total - thickness,
            inset=0.0,
        ))

    depth_open90 = _positive(rv.get("depth_open90"), "result_values.depth_open90")
    protrusion = _nonneg(rv.get("door_side_protrusion_max"), "result_values.door_side_protrusion_max")
    if depth_open90 is not None:
        for i, door in enumerate(doors):
            calib[door.name] = calibrate(door, depth_total, depth_open90, protrusion, known[i])
    else:
        at = rv.get("depth_open_at_angle") or {}
        if at.get("angle") and at.get("depth") and _positive(at["angle"], "depth_open_at_angle.angle") > 90:
            for door in doors:
                if door.max_angle >= float(at["angle"]):
                    calib[door.name] = calibrate_at_angle(door, depth_total, float(at["angle"]), float(at["depth"]))

    for i, door in enumerate(doors):
        if door.name not in calib:
            door.front_margin = FRONT_SAFETY
            used.append(f"doors[{i}] 문 앞 안전 여유 {FRONT_SAFETY:.0f}mm (도면에 문 열린 값이 없음)")

    front = min(d.axis_y - d.pivot for d in doors)
    if depth_wo_door is not None:
        front = min(front, depth_wo_door)

    rear = _nonneg(clr.get("rear"), "clearance.rear")
    if rear is None:
        rear = 0.0
        used.append("clearance.rear=0")
    top = _nonneg(clr.get("top"), "clearance.top")
    if top is None:
        top = 0.0
        used.append("clearance.top=0")
    side = _nonneg(clr.get("side"), "clearance.side") or 0.0
    side_hinge_extra = _nonneg(rv.get("side_clearance_open90"), "result_values.side_clearance_open90") or 0.0

    drawers = [Drawer(x.get("name", "서랍"), _positive(x["pullout"], f"drawers[{i}].pullout"))
               for i, x in enumerate(raw.get("drawers") or []) if x.get("pullout") is not None]

    return Product(
        model=raw.get("model", "제품"),
        width=width,
        depth_total=depth_total,
        depth_front=front,
        height=_num(body.get("height")),
        doors=doors,
        drawers=drawers,
        rear=rear,
        side=side,
        top=top,
        side_hinge_extra=side_hinge_extra,
        defaults_used=used + list((raw.get("provenance") or {}).get("defaults_used", [])),
        calibration=calib,
        notes=size_notes,
        depth_without_door=_num(body.get("depth_without_door")),
    )
