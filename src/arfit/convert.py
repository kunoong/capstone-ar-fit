from __future__ import annotations

from fractions import Fraction

RESULT_KEYS = ("depth_open90", "width_open_max", "width_open90", "door_side_protrusion_max", "side_clearance_open90")
PLAUSIBLE_OPEN90_RATIO = 0.7


def to_mm(value, unit: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        v = float(value)
    else:
        v = float(sum(Fraction(p) for p in str(value).split()))
    return round(v * 25.4, 1) if unit == "in" else v


def _hinge_of(name: str, index: int) -> str:
    if "오른" in name or "right" in name.lower():
        return "right"
    if "왼" in name or "left" in name.lower():
        return "left"
    return "left" if index % 2 == 0 else "right"


def _pair(prefix: str, angle, half: float) -> list[dict]:
    return [
        {"name": f"{prefix}왼쪽".strip(), "hinge": "left", "width": half, "thickness": None, "max_angle": angle},
        {"name": f"{prefix}오른쪽".strip(), "hinge": "right", "width": half, "thickness": None, "max_angle": angle},
    ]


def build_doors(ext: dict, width: float, used: list[str]) -> list[dict]:
    angles = ext.get("open_angle_max")
    note = ext.get("note") or ""
    half = round(width / 2, 1)

    if isinstance(angles, dict):
        doors = []
        for i, (name, a) in enumerate(angles.items()):
            doors.append({"name": name, "hinge": _hinge_of(name, i), "width": half, "thickness": None, "max_angle": a})
        used.append("doors[].width=본체 폭/2")
        return doors

    if isinstance(angles, list) and len(angles) == 2 and ("상단" in note or "하단" in note):
        used.append("문 구성=상·하 2단, 좌우 대칭으로 추정")
        used.append("doors[].width=본체 폭/2")
        return _pair("상단 ", angles[0], half) + _pair("하단 ", angles[1], half)

    if isinstance(angles, list) and len(angles) == 2:
        used.append("doors[].width=본체 폭/2")
        left, right = _pair("", angles[0], half)
        right["max_angle"] = angles[1]
        return [left, right]

    if isinstance(angles, list) and len(angles) == 1:
        used.append("문 구성=좌우 2문, 같은 각도로 추정")
        used.append("doors[].width=본체 폭/2")
        return _pair("", angles[0], half)

    used.append("문 구성=좌우 2문으로 추정 (도면에 각도 없음)")
    used.append("doors[].width=본체 폭/2")
    return _pair("", None, half)


def from_extraction(ext: dict, source: str | None = None, run: str | None = None) -> dict:
    unit = ext.get("unit", "mm")
    used: list[str] = []

    def mm(key):
        return to_mm(ext.get(key), unit)

    width = mm("width")
    depth_total = mm("depth_total")
    if depth_total is None:
        depth_total = mm("depth_body")
        if depth_total is not None:
            used.append("body.depth_total=손잡이 뺀 깊이로 대신함")
    if width is None or depth_total is None:
        raise ValueError(f"{ext.get('doc')}: 폭과 깊이가 없어 product.json 을 만들 수 없습니다")

    doors = build_doors(ext, width, used)
    thickness = mm("door_thickness")
    if thickness is not None:
        for d in doors:
            d["thickness"] = thickness

    result = {k: mm(k) for k in RESULT_KEYS if mm(k) is not None}
    angles = [d["max_angle"] for d in doors if d["max_angle"] is not None]
    if "door_side_protrusion_max" not in result and "width_open_max" in result and angles and max(angles) > 90:
        result["door_side_protrusion_max"] = round((result["width_open_max"] - width) / 2, 1)
        used.append("result_values.door_side_protrusion_max=최대 폭에서 계산 (좌우 대칭 가정)")

    unused = {}
    if mm("depth_open_unspecified") is not None:
        unused["depth_open_unspecified"] = mm("depth_open_unspecified")

    if "depth_open90" in result:
        base = mm("depth_without_door")
        if base is None:
            base = depth_total - (thickness or 150.0)
        door_len = min(d["width"] for d in doors)
        least = base + PLAUSIBLE_OPEN90_RATIO * door_len
        if result["depth_open90"] < least:
            unused["depth_open90_rejected"] = result.pop("depth_open90")
            used.append(
                f"result_values.depth_open90={unused['depth_open90_rejected']:.0f}mm 는 90° 로 열었다고 보기엔 너무 작아"
                f" (최소 {least:.0f}mm) 판정에서 뺌 — 각도 없는 값을 90° 칸에 넣었을 가능성"
            )

    drawers = []
    if mm("drawer_pullout") is not None:
        drawers.append({"name": "서랍", "pullout": mm("drawer_pullout")})

    return {
        "model": ext.get("model") or ext.get("doc"),
        "maker": ext.get("maker"),
        "body": {
            "width": width,
            "depth_total": depth_total,
            "depth_without_door": mm("depth_without_door"),
            "height": mm("height"),
        },
        "doors": doors,
        "drawers": drawers,
        "result_values": result,
        "clearance": {"rear": mm("rear_clearance"), "side": mm("side_clearance"), "top": mm("top_clearance")},
        "unused": unused,
        "provenance": {
            "source": source,
            "extracted_by": run,
            "human_checked": False,
            "defaults_used": used,
            "note": ext.get("note"),
        },
    }
