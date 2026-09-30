"""도면 파일 → Claude API → 추출 JSON. 프롬프트는 extraction/README.md 의 것을 그대로 쓴다."""
from __future__ import annotations

import base64
import json
import pathlib
import re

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

_NUM = {"anyOf": [{"type": "number"}, {"type": "string"}, {"type": "null"}]}


def schema() -> dict:
    props = {k: _NUM for k in NUM_FIELDS}
    props.update({
        "maker": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "unit": {"type": "string", "enum": ["mm", "in"]},
        # 구조화 출력은 이름이 정해지지 않은 키를 못 받으므로 {"문 이름": 각도} 대신 목록으로 받고 뒤에서 바꾼다
        "open_angle_max": {"anyOf": [{"type": "null"}, {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "angle": {"type": "number"}},
            "required": ["name", "angle"], "additionalProperties": False}}]},
        "depth_open_at_angle": {"anyOf": [{"type": "null"}, {
            "type": "object",
            "properties": {"angle": {"type": "number"}, "depth": _NUM},
            "required": ["angle", "depth"], "additionalProperties": False}]},
        "door_layout": {"anyOf": [{"type": "string", "enum": LAYOUTS}, {"type": "null"}]},
        "door_widths": {"anyOf": [{"type": "null"}, {"type": "array", "items": _NUM}]},
        "note": {"type": "string"},
    })
    return {"type": "object", "properties": props, "required": sorted(props), "additionalProperties": False}


def load_prompt(readme: pathlib.Path) -> str:
    text = readme.read_text(encoding="utf-8")
    m = re.search(r"## 추출 프롬프트.*?```\n(.*?)```", text, re.DOTALL)
    if not m:
        raise ValueError(f"{readme} 에서 '## 추출 프롬프트' 아래 코드 블록을 찾지 못했습니다")
    return m.group(1).strip()


def content_blocks(files: list[pathlib.Path]) -> list[dict]:
    blocks = []
    for f in files:
        ext = f.suffix.lower()
        if ext != ".pdf" and ext not in MEDIA:
            raise ValueError(f"{f.name}: 도면은 PDF 나 그림(png·jpg·webp·gif)이어야 합니다")
        data = base64.standard_b64encode(f.read_bytes()).decode("ascii")
        if ext == ".pdf":
            blocks.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}})
        else:
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": MEDIA[ext], "data": data}})
    return blocks


def request(files: list[pathlib.Path], prompt: str) -> dict:
    names = ", ".join(f.name for f in files)
    return {
        "model": MODEL,
        "max_tokens": 16000,
        "betas": [FALLBACK_BETA],
        "fallbacks": "default",
        "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": schema()}},
        "messages": [{"role": "user", "content": content_blocks(files) + [
            {"type": "text", "text": f"{prompt}\n\n(도면 파일: {names}. 여러 장이면 모두 한 제품의 도면이다.)"}]}],
    }


def to_record(data: dict, doc: str) -> dict:
    """모델 답을 수동 추출과 같은 모양(runs/*/blind_*.json)으로 바꾼다."""
    out = {"doc": doc, **data}
    angles = data.get("open_angle_max")
    if angles:
        names = [a["name"] for a in angles]
        # 이름이 겹치거나 비면 dict 로 못 바꾸니 각도 목록으로 둔다 (변환기는 둘 다 받는다)
        out["open_angle_max"] = ({a["name"]: a["angle"] for a in angles}
                                 if len(set(names)) == len(names) and all(names) else [a["angle"] for a in angles])
    return out


def extract(client, files: list[pathlib.Path], prompt: str, doc: str) -> dict:
    resp = client.beta.messages.create(**request(files, prompt))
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
