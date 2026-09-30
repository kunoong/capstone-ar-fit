import json
from types import SimpleNamespace

import pytest

from arfit import judge, pipeline
from arfit.autoextract import schema

CATALOG = [{"maker": "LG", "code": "Z509", "title": "김치톡톡 (Z509)", "size_mm": [835, 1787, 730],
            "files": ["https://www.lge.co.kr/kr/story/setup-guide/images/refrigerator/Z509_01.png",
                      "https://www.lge.co.kr/kr/story/setup-guide/images/refrigerator/Z509_02.png"]}]
ROOM = {"walls": [[0, 0], [4000, 0], [4000, 4000], [0, 4000]], "obstacles": [], "measure_error": 30}


class FakeClient:
    def __init__(self):
        d = {k: "" for k in schema()["properties"]}
        d.update(unit="mm", maker="LG", note="", width="835", height="1,787", depth_total="730", door_thickness="66",
                 open_angle_max=[{"name": "왼쪽", "angle": 135}, {"name": "오른쪽", "angle": 135}],
                 door_layout="좌우 2문", door_widths=[], depth_open_at_angle={"angle": 0, "depth": ""})
        text = SimpleNamespace(type="text", text=json.dumps(d, ensure_ascii=False))
        self.resp = SimpleNamespace(stop_reason="end_turn", stop_details=None, content=[text], model="claude-opus-5-5",
                                    usage=SimpleNamespace(input_tokens=16000, output_tokens=1000))
        self.calls = 0
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **kw):
        self.calls += 1
        resp = self.resp

        class S:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get_final_message(self):
                return resp

        return S()


@pytest.fixture
def no_network(monkeypatch):
    got = []
    monkeypatch.setattr(pipeline, "download", lambda url, dest: (got.append(url), dest.write_bytes(b"\x89PNG")))
    return got


def test_모델명_하나로_도면을_받아_product_를_만든다(tmp_path, no_network):
    client = FakeClient()
    p = pipeline.product_from_model(" z509meef33 ", CATALOG, client, "프롬프트", tmp_path / "Z509MEEF33")
    assert p["model"] == "Z509MEEF33" and p["body"]["width"] == 835 and p["body"]["height"] == 1787
    assert p["provenance"]["matched_by"] == "Z509" and p["provenance"]["cost_usd"] > 0
    assert len(no_network) == 2 and client.calls == 1
    assert judge(p, ROOM, {"x": 1500, "y": 100, "rotation": 0})["overall"].startswith("들어감")


def test_이미_받은_도면은_다시_받지_않는다(tmp_path, no_network):
    folder = tmp_path / "Z509MEEF33"
    pipeline.fetch_drawing("Z509MEEF33", CATALOG, folder)
    pipeline.fetch_drawing("Z509MEEF33", CATALOG, folder)
    assert len(no_network) == 2


def test_도면이_없으면_추측하지_않고_알린다(tmp_path, no_network):
    with pytest.raises(pipeline.DrawingNotFound, match="직접 올려"):
        pipeline.product_from_model("B502S33", CATALOG, FakeClient(), "프롬프트", tmp_path)
    assert no_network == []


def test_제품_페이지_크기를_주면_product_에_담기고_판정이_큰_값을_쓴다(tmp_path, no_network):
    p = pipeline.product_from_model("Z509MEEF33", CATALOG, FakeClient(), "프롬프트", tmp_path / "Z509MEEF33",
                                    page_size=[835, 1800, 730], page_url="https://www.lge.co.kr/x")
    assert p["body"]["page_size_mm"] == [835, 1800, 730] and p["provenance"]["page_url"].endswith("/x")
    v = judge(p, ROOM, {"x": 1500, "y": 100, "rotation": 0})
    assert any("1787" in n and "1800" in n for n in v["meta"]["notes"])
