"""도면 파일 → Claude API → 추출 JSON. 프롬프트는 extraction/README.md 의 것을 그대로 쓴다."""
from __future__ import annotations

import base64
import json
import pathlib
import re
from fractions import Fraction

MODEL = "claude-opus-5-5"
EFFORT = "high"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# 1M 토큰당 달러 (claude-opus-5-5). 비용 기록용
PRICE_IN, PRICE_OUT = 4.0, 20.0

NUM_FIELDS = [
    "width", "height", "depth_total", "depth_body", "depth_without_door",
    "depth_open90", "width_open_max", "width_open90", "door_thickness",
    "door_side_protrusion_max", "side_clearance_open90", "depth_open_unspecified",
    "door_front_protrusion_open90", "rear_clearance", "top_clearance", "side_clearance", "drawer_pullout",
]
LAYOUTS = ["좌우 2문", "상하 좌우 4문", "상 좌우 2문 + 하 서랍", "양문형",
           "1문 왼쪽 경첩", "1문 오른쪽 경첩", "상하 1문씩 왼쪽 경첩", "상하 1문씩 오른쪽 경첩"]
MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}

# API 는 "숫자·글자·null 중 하나" 같은 칸을 16개까지만 받는다. 그래서 값은 모두 글자로 받고
# 없으면 "" 로 받은 뒤 to_record 에서 숫자·null 로 되돌린다. 글자로 받으면 "35 3/4" 같은 분수도 그대로 온다
_STR = {"type": "string"}
FORMAT_NOTE = ("(출력 형식: 숫자 칸은 도면에 적힌 그대로 글자로 쓰고, 값이 없으면 null 대신 빈 글자 \"\". "
               "각도가 없으면 open_angle_max 는 빈 목록 [], 문 구성을 모르면 door_layout 은 \"\", "
               "90° 가 아닌 각도의 열린 깊이가 없으면 depth_open_at_angle 은 angle 0, depth \"\".)")


def schema() -> dict:
    props = {k: _STR for k in NUM_FIELDS}
    props.update({
        "maker": _STR,
        "unit": {"type": "string", "enum": ["mm", "in"]},
        # 이름이 정해지지 않은 키는 못 받으므로 {"문 이름": 각도} 대신 목록으로 받고 뒤에서 바꾼다
        "open_angle_max": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": _STR, "angle": {"type": "number"}},
            "required": ["angle", "name"], "additionalProperties": False}},
        "depth_open_at_angle": {
            "type": "object",
            "properties": {"angle": {"type": "number"}, "depth": _STR},
            "required": ["angle", "depth"], "additionalProperties": False},
        "door_layout": {"type": "string", "enum": [*LAYOUTS, ""]},
        "door_widths": {"type": "array", "items": _STR},
        "note": _STR,
    })
    return {"type": "object", "properties": props, "required": sorted(props), "additionalProperties": False}


def _value(v):
    if not isinstance(v, str):
        return v
    v = v.strip()
    if v == "" or v.lower() in ("null", "none", "n/a", "-") or v in ("없음", "해당 없음"):
        return None
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", v):
        v = v.replace(",", "")
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    if re.fullmatch(r"-?\d+\.\d+", v):
        return float(v)
    return v


def load_prompt(readme: pathlib.Path) -> str:
    text = readme.read_text(encoding="utf-8")
    m = re.search(r"## 추출 프롬프트.*?```\n(.*?)```", text, re.DOTALL)
    if not m:
        raise ValueError(f"{readme} 에서 '## 추출 프롬프트' 아래 코드 블록을 찾지 못했습니다")
    return m.group(1).strip()


def sniff(raw: bytes, ext: str) -> str:
    """확장자가 아니라 파일 앞부분으로 그림 형식을 정한다. LG 도면은 이름이 .png 인데 실제로는 webp 다."""
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:4] == b"GIF8":
        return "image/gif"
    return MEDIA[ext]


def content_blocks(files: list[pathlib.Path]) -> list[dict]:
    blocks = []
    for f in files:
        ext = f.suffix.lower()
        if ext != ".pdf" and ext not in MEDIA:
            raise ValueError(f"{f.name}: 도면은 PDF 나 그림(png·jpg·webp·gif)이어야 합니다")
        raw = f.read_bytes()
        data = base64.standard_b64encode(raw).decode("ascii")
        if ext == ".pdf":
            blocks.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}})
        else:
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": sniff(raw, ext), "data": data}})
    return blocks


def request(files: list[pathlib.Path], prompt: str) -> dict:
    names = ", ".join(f.name for f in files)
    return {
        "model": MODEL,
        "max_tokens": 64000,
        "betas": [FALLBACK_BETA],
        "fallbacks": "default",
        "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": schema()}},
        "messages": [{"role": "user", "content": content_blocks(files) + [
            {"type": "text", "text": f"{prompt}\n\n(도면 파일: {names}. 여러 장이면 모두 한 제품의 도면이다.)"}]}],
    }


def _numberish(v) -> bool:
    try:
        sum(Fraction(p) for p in str(v).split())
    except (ValueError, ZeroDivisionError):
        return False
    return True


def _clean_number(v):
    """숫자 칸 값. 단위 표시(″, ", mm)는 떼고, 그래도 숫자로 못 읽으면 None (이유는 note 로)."""
    v = _value(v)
    if isinstance(v, str):
        v = _value(re.sub(r'\s*(″|"|mm|in)$', "", v.strip()))
    if isinstance(v, str) and not _numberish(v):
        raise ValueError(v)
    return v


def to_record(data: dict, doc: str) -> dict:
    """모델 답을 수동 추출과 같은 모양(runs/*/blind_*.json)으로 바꾼다."""
    out = {"doc": doc}
    dropped = []
    for k, v in data.items():
        if k in NUM_FIELDS:
            try:
                out[k] = _clean_number(v)
            except ValueError:
                out[k] = None
                dropped.append(f"{k}={v!r}")
        else:
            out[k] = _value(v)
    out["note"] = data.get("note") or ""
    if dropped:
        out["note"] += f" | 자동 추출: 숫자로 못 읽어 뺀 값 {', '.join(dropped)}"
    out["door_layout"] = data.get("door_layout") or None
    out["door_widths"] = [_value(w) for w in data.get("door_widths") or []] or None
    at = data.get("depth_open_at_angle") or {}
    try:
        depth = _clean_number(at.get("depth"))
    except ValueError:
        depth = None
        out["note"] += f" | 자동 추출: depth_open_at_angle 깊이 {at.get('depth')!r} 을 숫자로 못 읽어 뺐다"
    out["depth_open_at_angle"] = {"angle": at["angle"], "depth": depth} if at.get("angle") and depth is not None else None
    angles = data.get("open_angle_max") or []
    names = [a.get("name", "").strip() for a in angles]
    if not angles:
        out["open_angle_max"] = None
    elif all(names) and len(set(names)) == len(names):
        out["open_angle_max"] = {n: a["angle"] for n, a in zip(names, angles)}
    else:
        # 이름이 겹치거나 비면 사전으로 못 바꾸니 각도 목록으로 둔다 (변환기는 둘 다 받는다)
        out["open_angle_max"] = [a["angle"] for a in angles]
    return out


def extract(client, files: list[pathlib.Path], prompt: str, doc: str) -> dict:
    # 생각이 길어지는 문서가 있어 max_tokens 를 크게 두고, 그만큼 길어질 수 있으니 스트리밍으로 받는다
    with client.beta.messages.stream(**request(files, prompt)) as stream:
        resp = stream.get_final_message()
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"{doc}: 모델이 답을 거절했습니다 ({getattr(resp.stop_details, 'category', None)})")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError(f"{doc}: 답이 max_tokens 에서 잘렸습니다")
    text = next(b.text for b in resp.content if b.type == "text")
    record = to_record(json.loads(text), doc)
    u = resp.usage
    record["_run"] = {
        "model": resp.model,
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "usd": round((u.input_tokens * PRICE_IN + u.output_tokens * PRICE_OUT) / 1e6, 4),
        "request_id": getattr(resp, "_request_id", None),
    }
    return record
