from __future__ import annotations

import math

from shapely import affinity
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from .model import Door, Product

SWEEP_STEP = 2.0
AREA_EPS = 1.0


def door_at(door: Door, product: Product, angle: float) -> Polygon:
    leaf = _leaf_at(door, product, angle)
    if door.front_margin <= 0:
        return leaf
    push = door.front_margin * math.sin(math.radians(min(angle, 90.0)))
    return unary_union([leaf, affinity.translate(leaf, 0, push)]).convex_hull


def _leaf_at(door: Door, product: Product, angle: float) -> Polygon:
    a = door.inset
    if door.hinge == "left":
        leaf = box(-a, -door.pivot, door.length - a, door.thickness - door.pivot)
        return affinity.translate(affinity.rotate(leaf, angle, origin=(0, 0)), a, door.axis_y)
    leaf = box(-(door.length - a), -door.pivot, a, door.thickness - door.pivot)
    return affinity.translate(affinity.rotate(leaf, -angle, origin=(0, 0)), product.width - a, door.axis_y)


def door_hinge(door: Door, product: Product) -> tuple[float, float]:
    """문이 도는 축(경첩) — 제품 좌표(뒷면 왼쪽 모서리가 원점)."""
    x = door.inset if door.hinge == "left" else product.width - door.inset
    return (x, door.axis_y)


def door_tip(door: Door, product: Product, angle: float) -> tuple[float, float]:
    """문 끝(경첩 반대쪽 모서리)이 angle 도만큼 열렸을 때 있는 곳. 화면에서 문 열림 호를 그리는 데 쓴다."""
    hx, hy = door_hinge(door, product)
    r = door.length - door.inset
    t = math.radians(angle if door.hinge == "left" else -angle)
    sign = 1 if door.hinge == "left" else -1
    return (hx + sign * r * math.cos(t), hy + sign * r * math.sin(t))


def door_sweep(door: Door, product: Product, upto: float):
    angles = []
    a = 0.0
    while a < upto:
        angles.append(a)
        a += SWEEP_STEP
    angles.append(upto)
    return unary_union([door_at(door, product, x) for x in angles])


def body(product: Product) -> Polygon:
    return box(0, 0, product.width, product.depth_total)


def clearance_zone(product: Product) -> Polygon:
    left = product.side
    right = product.side
    if product.side_hinge_extra:
        if any(d.hinge == "left" for d in product.doors):
            left = max(left, product.side_hinge_extra)
        if any(d.hinge == "right" for d in product.doors):
            right = max(right, product.side_hinge_extra)
    return box(-left, -product.rear, product.width + right, product.depth_total)


def drawer_zone(product: Product, pullout: float) -> Polygon:
    return box(0, product.depth_front, product.width, product.depth_total + pullout)


def place(geom, x: float, y: float, rotation: int):
    if rotation not in (0, 90, 180, 270):
        raise ValueError("rotation 은 0, 90, 180, 270 중 하나여야 합니다")
    return affinity.translate(affinity.rotate(geom, rotation, origin=(0, 0)), x, y)


def collides(geom, room: Polygon, obstacles: list[Polygon]) -> bool:
    if geom.difference(room).area > AREA_EPS:
        return True
    return any(geom.intersection(o).area > AREA_EPS for o in obstacles)


def clearance_to(geom, room: Polygon, obstacles: list[Polygon]) -> float:
    ds = [room.exterior.distance(geom)] + [o.distance(geom) for o in obstacles]
    return min(ds)


def coords(geom) -> list:
    if geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [[round(x, 1), round(y, 1)] for x, y in geom.exterior.coords]
    return [coords(g) for g in geom.geoms]
