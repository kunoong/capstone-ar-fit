"""홈 화면에 추가(PWA) — manifest 와 아이콘이 있고 서버가 내주는지"""
import json
import pathlib

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient

from arfit.api import app

WEB = pathlib.Path(__file__).resolve().parents[1] / "web"
client = TestClient(app)


def test_manifest_은_설치에_필요한_칸을_갖고_아이콘이_있다():
    m = json.loads((WEB / "manifest.json").read_text(encoding="utf-8"))
    assert m["short_name"] == "재봄" and m["display"] == "standalone"
    assert m["start_url"] == "/web/room.html" and m["scope"] == "/web/"
    sizes = {i["sizes"] for i in m["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(i.get("purpose") == "maskable" for i in m["icons"])
    for i in m["icons"]:
        assert (WEB / i["src"]).is_file()
    assert (WEB / "icons" / "apple-touch-icon.png").is_file()


def test_room_html_이_manifest_와_아이콘을_가리킨다():
    html = (WEB / "room.html").read_text(encoding="utf-8")
    for needle in ('rel="manifest" href="manifest.json"', 'rel="apple-touch-icon"', 'apple-mobile-web-app-title" content="재봄"', 'src="install.js"'):
        assert needle in html


@pytest.mark.parametrize("path", ["/web/manifest.json", "/web/sw.js", "/web/install.js", "/web/icons/icon-192.png"])
def test_서버가_파일을_내준다(path):
    assert client.get(path).status_code == 200
