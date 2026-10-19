import json
import math
import pathlib

from shapely.geometry import Point, shape

from arfit import judge

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "examples" / "samples"
RM70 = json.loads((SAMPLES / "product_rm70f90.json").read_text(encoding="utf-8"))
ROOM = {"walls": [[0, 0], [3200, 0], [3200, 2800], [0, 2800]], "obstacles": [], "measure_error": 30}


def poly(coords):
    return shape({"type": "Polygon", "coordinates": [coords]}) if not isinstance(coords[0][0], list) else \
        shape({"type": "MultiPolygon", "coordinates": [[c] for c in coords]})


def test_문마다_경첩과_호를_준다():
    for rot in (0, 90, 180, 270):
        v = judge(RM70, ROOM, {"x": 1500, "y": 1400, "rotation": rot})
        doors = v["geometry"]["doors"]
        assert set(doors) == set(v["geometry"]["sweeps"])
        for name, d in doors.items():
            hx, hy = d["hinge"]
            radii = [math.dist((hx, hy), p) for p in d["arc"]]
            assert max(radii) - min(radii) <= 2  # 호는 경첩에서 같은 거리(문 폭) — 반올림 1mm 씩
            assert d["angles"][0] == 0 and d["angles"][-1] == d["max"]
            sweep = poly(v["geometry"]["sweeps"][name]).buffer(3)
            assert all(sweep.contains(Point(p)) for p in d["arc"]), (rot, name)  # 호는 문이 쓸고 가는 영역 안


def test_못_여는_문은_reach_가_그_각도():
    table = {"name": "식탁", "rect": [1400, 1242, 800, 700], "height": 740}
    v = judge(RM70, dict(ROOM, obstacles=[table]), {"x": 1000, "y": 100, "rotation": 0})
    d = v["geometry"]["doors"]["냉장실 오른쪽"]
    assert d["reach"] == v["meta"]["achievable_angles"]["냉장실 오른쪽"] < d["max"]
