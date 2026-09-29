import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from arfit import judge

SAMPLES = ROOT / "examples" / "samples"
OUT = ROOT / "examples" / "out"
SCALE = 0.2
PAD = 20

CASES = {
    "01_빈자리": ({"x": 1000, "y": 100, "rotation": 0}, []),
    "02_옆벽_가까움": ({"x": 100, "y": 100, "rotation": 0}, []),
    "03_식탁_앞": ({"x": 1000, "y": 100, "rotation": 0}, [{"name": "식탁", "rect": [1400, 1242, 800, 700]}]),
    "04_식탁_오차안": ({"x": 1000, "y": 100, "rotation": 0}, [{"name": "식탁", "rect": [1400, 1412, 800, 700]}]),
}

COLORS = {"통과": "#2a78d6", "제한": "#b07d12", "경계": "#b07d12", "실패": "#e34948"}


def path(coords):
    if not coords:
        return ""
    if isinstance(coords[0][0], list):
        return "".join(path(c) for c in coords)
    pts = " ".join(f"{PAD + x * SCALE:.1f},{PAD + y * SCALE:.1f}" for x, y in coords)
    return f"M{pts}Z"


def svg(room, verdict, title):
    w, h = 3200 * SCALE + 2 * PAD, 2800 * SCALE + 2 * PAD + 60
    door_rules = {c["rule"].split("— ", 1)[1]: c["outcome"] for c in verdict["checks"] if c["rule"].startswith("문 열림")}
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" font-family="sans-serif">',
             f'<rect width="100%" height="100%" fill="#fff"/>',
             f'<path d="{path(room["walls"])}" fill="#f5f5f2" stroke="#333" stroke-width="3"/>']
    for o in room.get("obstacles", []):
        x, y, ow, oh = o["rect"]
        parts.append(f'<rect x="{PAD + x * SCALE}" y="{PAD + y * SCALE}" width="{ow * SCALE}" height="{oh * SCALE}" fill="#c9c9c4"/>')
        parts.append(f'<text x="{PAD + (x + ow / 2) * SCALE}" y="{PAD + (y + oh / 2) * SCALE}" font-size="12" text-anchor="middle">{o["name"]}</text>')
    for name, coords in verdict["geometry"]["sweeps"].items():
        col = COLORS.get(door_rules.get(name, "통과"), "#2a78d6")
        parts.append(f'<path d="{path(coords)}" fill="{col}" fill-opacity="0.18" stroke="{col}" stroke-width="1"/>')
    parts.append(f'<path d="{path(verdict["geometry"]["clearance"])}" fill="none" stroke="#666" stroke-dasharray="4 3"/>')
    parts.append(f'<path d="{path(verdict["geometry"]["body"])}" fill="#1a1d1f" fill-opacity="0.85"/>')
    parts.append(f'<text x="{PAD}" y="{h - 34}" font-size="14" font-weight="bold">{title} → {verdict["overall"]}</text>')
    details = " / ".join(f'{c["rule"]}: {c["outcome"]}' for c in verdict["checks"])
    parts.append(f'<text x="{PAD}" y="{h - 14}" font-size="11" fill="#555">{details}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def main():
    OUT.mkdir(exist_ok=True)
    product = json.loads((SAMPLES / "product_rm70f90.json").read_text(encoding="utf-8"))
    base = json.loads((SAMPLES / "room_kitchen.json").read_text(encoding="utf-8"))
    for name, (placement, obstacles) in CASES.items():
        room = dict(base, obstacles=obstacles)
        v = judge(product, room, placement)
        (OUT / f"verdict_{name}.json").write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
        (OUT / f"room_{name}.json").write_text(json.dumps(room, ensure_ascii=False, indent=1), encoding="utf-8")
        (OUT / f"plan_{name}.svg").write_text(svg(room, v, name), encoding="utf-8")
        print(name, "→", v["overall"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
