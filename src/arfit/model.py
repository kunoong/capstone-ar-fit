from __future__ import annotations

import math
from dataclasses import dataclass, field

DEFAULT_DOOR_THICKNESS = 60.0
DEFAULT_MAX_ANGLE = 90.0


@dataclass
class Door:
    name: str
    hinge: str
    length: float
    thickness: float
    max_angle: float
    axis_y: float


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
    side_hinge_extra: float
    defaults_used: list[str] = field(default_factory=list)
    calibration: dict = field(default_factory=dict)


def _num(v):
    return None if v is None else float(v)


def normalize(raw: dict) -> Product:
    body = raw.get("body", {})
    rv = raw.get("result_values", {}) or {}
    clr = raw.get("clearance", {}) or {}
    used: list[str] = []
    calib: dict = {}

    width = _num(body.get("width"))
    depth_total = _num(body.get("depth_total"))
    if width is None or depth_total is None:
        raise ValueError("body.width 와 body.depth_total 은 반드시 있어야 합니다")
    depth_wo_door = _num(body.get("depth_without_door"))

    raw_doors = raw.get("doors") or []
    if not raw_doors:
        raw_doors = [{"name": "문", "hinge": "left"}]
        used.append("doors")
    door_count = len(raw_doors)

    doors: list[Door] = []
    for i, d in enumerate(raw_doors):
        thickness = _num(d.get("thickness"))
        if thickness is None:
            if depth_wo_door is not None:
                thickness = depth_total - depth_wo_door
                used.append(f"doors[{i}].thickness=깊이 차이")
            else:
                thickness = DEFAULT_DOOR_THICKNESS
                used.append(f"doors[{i}].thickness=기본값")
        max_angle = _num(d.get("max_angle"))
        if max_angle is None:
            max_angle = DEFAULT_MAX_ANGLE
            used.append(f"doors[{i}].max_angle=기본값")
        length = _num(d.get("width"))
        if length is None:
            length = width / door_count
            used.append(f"doors[{i}].width=본체 폭/문 수")
        doors.append(Door(
            name=d.get("name", f"문{i + 1}"),
            hinge=d.get("hinge", "left"),
            length=length,
            thickness=thickness,
            max_angle=max_angle,
            axis_y=depth_total,
        ))

    depth_open90 = _num(rv.get("depth_open90"))
    protrusion = _num(rv.get("door_side_protrusion_max"))
    if depth_open90 is not None:
        for door in doors:
            if protrusion is not None and door.max_angle > 90:
                door.length = protrusion / -math.cos(math.radians(door.max_angle))
                door.axis_y = depth_open90 - door.length
                calib[door.name] = "90° 깊이와 최대 각도 돌출로 문 길이·경첩 위치 보정"
            else:
                door.length = depth_open90 - door.axis_y
                calib[door.name] = "90° 깊이로 문 길이 보정"

    front = min(d.axis_y - d.thickness for d in doors)
    if depth_wo_door is not None:
        front = min(front, depth_wo_door)

    rear = _num(clr.get("rear"))
    if rear is None:
        rear = 0.0
        used.append("clearance.rear=0")
    side = _num(clr.get("side")) or 0.0
    side_hinge_extra = _num(rv.get("side_clearance_open90")) or 0.0

    drawers = [Drawer(x.get("name", "서랍"), float(x["pullout"]))
               for x in (raw.get("drawers") or []) if x.get("pullout") is not None]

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
        side_hinge_extra=side_hinge_extra,
        defaults_used=used + list((raw.get("provenance") or {}).get("defaults_used", [])),
        calibration=calib,
    )
