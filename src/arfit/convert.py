from __future__ import annotations

from fractions import Fraction

RESULT_KEYS = ("depth_open90", "width_open_max", "width_open90", "door_side_protrusion_max", "side_clearance_open90")
PLAUSIBLE_OPEN90_RATIO = 0.7


MAKERS = {"삼성": ("삼성", "삼성전자", "samsung", "samsung electronics"), "LG": ("lg", "lg전자", "엘지", "lg electronics")}


def canonical_maker(name) -> str | None:
    """제조사 표기를 "삼성" / "LG" 로 맞춘다. 모르는 이름은 그대로, 없으면 None."""
    if not name:
        return None
    key = str(name).strip().lower()
    for canon, names in MAKERS.items():
        if key in names:
            return canon
    return str(name).strip()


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


def _single(angle, width: float, hinge: str, name: str = "문") -> dict:
    return {"name": name, "hinge": hinge, "width": width, "thickness": None, "max_angle": angle}


def _angle(angles, i):
    if isinstance(angles, dict):
        angles = list(angles.values())
    if not angles:
        return None
    return angles[min(i, len(angles) - 1)]


def from_layout(layout: str, angles, width: float, widths, used: list[str]) -> list[dict] | None:
    half = round(width / 2, 1)
    if layout.startswith("1문"):
        hinge = "right" if "오른" in layout else "left"
        return [_single(_angle(angles, 0), width, hinge)]
    if layout.startswith("상하 1문씩"):
        hinge = "right" if "오른" in layout else "left"
        return [_single(_angle(angles, 0), width, hinge, "상단 문"), _single(_angle(angles, 1), width, hinge, "하단 문")]
    if layout == "양문형":
        if widths and len(widths) == 2:
            lw, rw = widths
        else:
            lw = rw = half
            used.append("doors[].width=본체 폭/2 (양문형인데 문 폭이 없음 — 실제로는 냉장실 문이 더 넓다)")
        left, right = _pair("", _angle(angles, 0), half)
        left["width"], right["width"], right["max_angle"] = lw, rw, _angle(angles, 1)
        return [left, right]
    if layout.startswith("상하 좌우 4문"):
        if not widths:
            used.append("doors[].width=본체 폭/2")
        return _pair("상단 ", _angle(angles, 0), half) + _pair("하단 ", _angle(angles, 1), half)
    if layout.startswith(("좌우 2문", "상 좌우 2문")):
        if not widths:
            used.append("doors[].width=본체 폭/2")
        left, right = _pair("", _angle(angles, 0), half)
        right["max_angle"] = _angle(angles, 1)
        return [left, right]
    return None


def build_doors(ext: dict, width: float, used: list[str]) -> list[dict]:
    angles = ext.get("open_angle_max")
    note = ext.get("note") or ""
    half = round(width / 2, 1)

    layout = ext.get("door_layout")
    if layout:
        doors = from_layout(layout, angles, width, ext.get("door_widths"), used)
        if doors is not None:
            if all(d["max_angle"] is None for d in doors):
                used.append("문 최대 각도 없음 (도면에 각도 없음)")
            return doors
        used.append(f"door_layout='{layout}' 를 알 수 없어 각도 수로 추정")

    if isinstance(angles, list) and len(angles) == 1 and ("1도어" in note or "1문" in note):
        used.append("문 구성=1문 (note 의 '1도어'로 추정), 경첩 방향 모름 — 왼쪽으로 둠")
        return [_single(angles[0], width, "left")]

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
    widths = ext.get("door_widths")
    if widths and len(widths) == len(doors) == 2:
        for d, w in zip(doors, widths):
            d["width"] = to_mm(w, unit)
    elif widths and len(widths) == 2 and len(doors) == 4:
        for d, w in zip(doors, widths * 2):
            d["width"] = to_mm(w, unit)
    thickness = mm("door_thickness")
    if thickness is not None:
        for d in doors:
            d["thickness"] = thickness

    result = {k: mm(k) for k in RESULT_KEYS if mm(k) is not None}
    angles = [d["max_angle"] for d in doors if d["max_angle"] is not None]
    one_side = {d["hinge"] for d in doors} != {"left", "right"}
    if "door_side_protrusion_max" not in result and "width_open_max" in result and angles and max(angles) > 90:
        if one_side:
            result["door_side_protrusion_max"] = round(result["width_open_max"] - width, 1)
            used.append("result_values.door_side_protrusion_max=최대 폭에서 계산 (한쪽으로만 열림)")
        else:
            result["door_side_protrusion_max"] = round((result["width_open_max"] - width) / 2, 1)
            used.append("result_values.door_side_protrusion_max=최대 폭에서 계산 (좌우 대칭 가정)")

    front = mm("door_front_protrusion_open90")
    if "depth_open90" not in result and front is not None:
        result["depth_open90"] = round(depth_total + front, 1)
        used.append(f"result_values.depth_open90=전체 깊이 {depth_total:.0f} + 90° 앞 돌출 {front:.0f} 로 계산")

    unused = {}
    if mm("depth_open_unspecified") is not None:
        unused["depth_open_unspecified"] = mm("depth_open_unspecified")
    at = ext.get("depth_open_at_angle")
    if isinstance(at, dict) and at.get("depth") is not None:
        result["depth_open_at_angle"] = {"angle": at.get("angle"), "depth": to_mm(at["depth"], unit)}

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
        "maker": canonical_maker(ext.get("maker")),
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
