import json
import pathlib
from types import SimpleNamespace

import pytest

from arfit import judge
from arfit.autoextract import (
    NUM_FIELDS,
    content_blocks,
    extract,
    load_prompt,
    request,
    schema,
    to_record,
)
from arfit.convert import from_extraction

REPO = pathlib.Path(__file__).resolve().parents[1]
PROMPT = load_prompt(REPO / "extraction" / "README.md")
ROOM = {"walls": [[0, 0], [4000, 0], [4000, 4000], [0, 4000]], "obstacles": [], "measure_error": 30}


def answer(**kw):
    d = {k: "" for k in schema()["properties"]}
    d.update(unit="mm", maker="LG", note="", width="913", height="1790", depth_total="913", door_thickness="111",
             open_angle_max=[{"name": "왼쪽", "angle": 143}, {"name": "오른쪽", "angle": 144}],
             door_layout="좌우 2문", door_widths=[], depth_open_at_angle={"angle": 0, "depth": ""})
    d.update(kw)
    return d


class FakeClient:
    def __init__(self, data, stop="end_turn"):
        self.sent = None
        text = SimpleNamespace(type="text", text=json.dumps(data, ensure_ascii=False))
        self.resp = SimpleNamespace(stop_reason=stop, stop_details=None, content=[text], model="claude-opus-5-5",
                                    usage=SimpleNamespace(input_tokens=5000, output_tokens=500))
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **kw):
        self.sent = kw
        resp = self.resp

        class Stream:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get_final_message(self):
                return resp

        return Stream()


def test_프롬프트는_README_의_것을_그대로_쓴다():
    assert PROMPT.startswith("이 냉장고 설치 도면에서")
    assert "door_layout" in PROMPT and "서랍 인출 기준" in PROMPT


def test_스키마는_모든_칸을_요구하고_다른_칸은_막는다():
    s = schema()
    assert s["additionalProperties"] is False
    assert set(s["required"]) == set(s["properties"])
    assert set(NUM_FIELDS) <= set(s["properties"])


def test_그림_형식은_확장자가_아니라_내용으로_정한다(tmp_path):
    fake_png = tmp_path / "lg.png"
    fake_png.write_bytes(b"RIFF\x00\x00\x00\x00WEBPVP8 ")
    assert content_blocks([fake_png])[0]["source"]["media_type"] == "image/webp"
    jpg_named_png = tmp_path / "x.png"
    jpg_named_png.write_bytes(b"\xff\xd8\xff\xe0")
    assert content_blocks([jpg_named_png])[0]["source"]["media_type"] == "image/jpeg"


def test_PDF_는_문서로_그림은_이미지로_보낸다(tmp_path):
    pdf, png = tmp_path / "a.pdf", tmp_path / "b.png"
    pdf.write_bytes(b"%PDF-1.4"), png.write_bytes(b"\x89PNG")
    blocks = content_blocks([pdf, png])
    assert [b["type"] for b in blocks] == ["document", "image"]
    with pytest.raises(ValueError, match="PDF"):
        content_blocks([tmp_path / "c.txt"])


def test_요청은_opus_5_5_구조화_출력_서버_대체를_쓴다(tmp_path):
    png = tmp_path / "b.png"
    png.write_bytes(b"\x89PNG")
    req = request([png], PROMPT)
    assert req["model"] == "claude-opus-5-5"
    assert req["fallbacks"] == "default" and req["betas"] == ["server-side-fallback-2026-07-01"]
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert req["messages"][0]["content"][-1]["type"] == "text"


def test_유니언_칸은_API_한도_16개를_넘지_않는다():
    text = json.dumps(schema())
    assert text.count("anyOf") + text.count('"type": [') <= 16


def test_글자로_받은_값을_숫자와_null_로_되돌린다():
    r = to_record(answer(width="913", depth_body="35 3/4", rear_clearance="16.5", top_clearance=""), "x")
    assert r["width"] == 913 and r["depth_body"] == "35 3/4" and r["rear_clearance"] == 16.5
    assert to_record(answer(height="1,830", depth_open90="1,292.5"), "x")["height"] == 1830
    assert to_record(answer(depth_open90="1,292.5"), "x")["depth_open90"] == 1292.5
    assert r["top_clearance"] is None and r["door_widths"] is None and r["depth_open_at_angle"] is None
    r = to_record(answer(depth_open_at_angle={"angle": 105, "depth": "1240"}, door_layout=""), "x")
    assert r["depth_open_at_angle"] == {"angle": 105, "depth": 1240} and r["door_layout"] is None


def test_숫자로_못_읽는_값은_빼고_note_에_남긴다():
    r = to_record(answer(depth_body=":", depth_open90="51 5/16″", rear_clearance="50mm"), "us_rt21m")
    assert r["depth_body"] is None and "depth_body=':'" in r["note"]
    assert r["depth_open90"] == "51 5/16" and r["rear_clearance"] == 50


def test_글자로_적은_null_은_빈_값이다():
    r = to_record(answer(width="null", depth_open_at_angle={"angle": 105, "depth": "null"}, top_clearance="없음"), "x")
    assert r["width"] is None and r["top_clearance"] is None and r["depth_open_at_angle"] is None


def test_문별_각도_목록은_문_이름_사전으로_바뀐다():
    r = to_record(answer(), "lg_S836")
    assert r["open_angle_max"] == {"왼쪽": 143, "오른쪽": 144}
    r = to_record(answer(open_angle_max=[{"name": "", "angle": 125}]), "ss_x")
    assert r["open_angle_max"] == [125]
    assert to_record(answer(open_angle_max=[]), "x")["open_angle_max"] is None


def test_답을_받아_비용과_함께_기록하고_판정기까지_간다(tmp_path):
    png = tmp_path / "b.png"
    png.write_bytes(b"\x89PNG")
    client = FakeClient(answer())
    rec = extract(client, [png], PROMPT, "lg_S836")
    assert rec["doc"] == "lg_S836" and rec["width"] == 913
    assert rec["_run"]["usd"] == pytest.approx((5000 * 4 + 500 * 20) / 1e6)
    v = judge(from_extraction(rec), ROOM, {"x": 1500, "y": 100, "rotation": 0})
    assert v["overall"].startswith("들어감")


def test_거절이나_잘린_답은_오류로_알린다(tmp_path):
    png = tmp_path / "b.png"
    png.write_bytes(b"\x89PNG")
    with pytest.raises(RuntimeError, match="거절"):
        extract(FakeClient(answer(), stop="refusal"), [png], PROMPT, "x")
    with pytest.raises(RuntimeError, match="max_tokens"):
        extract(FakeClient(answer(), stop="max_tokens"), [png], PROMPT, "x")
