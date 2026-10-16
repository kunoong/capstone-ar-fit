// 냉장고 배치 → placement — 화면(DOM)과 상관없는 계산만 모았다 (Node 에서도 시험할 수 있게).
// 약속은 docs/02_설계.md 의 placement: x, y 는 제품 뒷면 왼쪽 모서리, rotation 은 0/90/180/270.
// 회전은 판정기(src/arfit/geometry.py 의 place)와 같다 — (x, y) 를 축으로 돌린 뒤 옮긴다.
// y 가 아래로 커지는 평면이라 90° 는 화면에서 시계 방향이다.

import { alcoveRect, rectInRoom } from "./room-data.js";

export const ROTATIONS = [0, 90, 180, 270];
export const SAMPLE_PRODUCTS = ["product_s836.json", "product_rm70f90.json"];

// product.json → 평면에서 차지하는 크기. 폭 × 전체 깊이(문 포함)
// 판정기처럼 도면 크기와 제조사 제품 페이지 크기(page_size_mm = [가로, 높이, 깊이]) 중 큰 값을 쓴다.
// 판정 결과가 오면 판정기가 실제로 쓴 크기(meta.product_size)로 다시 맞춘다 — sizeFromVerdict
export function productBox(raw) {
  const page = Array.isArray(raw?.body?.page_size_mm) && raw.body.page_size_mm.length === 3
    ? raw.body.page_size_mm.map(Number) : [NaN, NaN, NaN];
  const bigger = (a, b) => (Number.isFinite(b) && b > (a || 0) ? b : a);
  const w = bigger(Number(raw?.body?.width), page[0]);
  const d = bigger(Number(raw?.body?.depth_total), page[2]);
  if (!(w > 0 && d > 0)) throw new Error("product.json 에 body.width 와 body.depth_total 이 없습니다");
  const height = raw.body.height == null && !Number.isFinite(page[1]) ? null : bigger(Number(raw.body.height), page[1]);
  return { model: String(raw.model ?? ""), maker: String(raw.maker ?? ""), w, d, height };
}

// 판정기가 실제로 쓴 크기로 바꾼 box (다르지 않으면 null)
export function sizeFromVerdict(box, verdict) {
  const s = verdict?.meta?.product_size;
  if (!s || !(s.width > 0 && s.depth > 0)) return null;
  const height = s.height ?? box.height;
  if (s.width === box.w && s.depth === box.d && height === box.height) return null;
  return { ...box, w: s.width, d: s.depth, height };
}

// 배치된 제품이 평면에서 차지하는 사각형 [x0, y0, x1, y1]
export function footprint(p, box) {
  const { x, y } = p;
  const { w, d } = box;
  switch (p.rotation) {
    case 0: return [x, y, x + w, y + d];
    case 90: return [x - d, y, x, y + w];
    case 180: return [x - w, y - d, x, y];
    case 270: return [x, y - w, x + d, y];
    default: throw new Error("rotation 은 0, 90, 180, 270 중 하나여야 합니다");
  }
}

// 사각형 왼쪽 위가 (x0, y0) 이 되게 하는 뒷면 왼쪽 모서리 — footprint 의 반대
export function anchorAt(x0, y0, rotation, box) {
  const { w, d } = box;
  switch (rotation) {
    case 0: return { x: x0, y: y0 };
    case 90: return { x: x0 + d, y: y0 };
    case 180: return { x: x0 + w, y: y0 + d };
    case 270: return { x: x0, y: y0 + w };
    default: throw new Error("rotation 은 0, 90, 180, 270 중 하나여야 합니다");
  }
}

// 문이 있는 앞면이 향하는 쪽 — 0° 면 아래(방 안쪽)
export function frontSide(rotation) {
  return { 0: "아래", 90: "왼쪽", 180: "위", 270: "오른쪽" }[rotation];
}

// 사각형을 방(0,0 ~ width,depth) 안으로 밀어 넣는다. 방보다 크면 왼쪽 위에 붙인다
export function clampInRoom(p, box, room) {
  const [x0, y0, x1, y1] = footprint(p, box);
  const W = room.width, D = room.depth;
  const shift = (a, b, min, max) => (a < min || b - a > max - min ? min - a : b > max ? max - b : 0);
  // 벽을 넘어 냉장고장 쪽으로 가면(마우스가 냉장고장을 지나 멀리 가도) 그 냉장고장 안으로 — 벽 따라 방향은 냉장고장 폭 안,
  // 벽에 수직 방향은 냉장고장 안쪽 벽 ~ 방 반대쪽 벽. 냉장고가 냉장고장보다 넓으면 못 들어가니 방 안으로 가둔다
  for (const { alcove, rect: [rx, ry, rw, rd] } of validAlcoves(room)) {
    const side = alcove.side;
    const alongX = side === "위쪽" || side === "아래쪽";
    const beyond = { 위쪽: y0 < 0, 아래쪽: y1 > D, 왼쪽: x0 < 0, 오른쪽: x1 > W }[side];
    const overlaps = alongX ? x0 < rx + rw && rx < x1 : y0 < ry + rd && ry < y1;
    const fits = alongX ? x1 - x0 <= rw : y1 - y0 <= rd;
    if (!beyond || !overlaps || !fits) continue;
    const [nx, ny] = {
      위쪽: [[rx, rx + rw], [ry, D]], 아래쪽: [[rx, rx + rw], [0, ry + rd]],
      왼쪽: [[rx, W], [ry, ry + rd]], 오른쪽: [[0, rx + rw], [ry, ry + rd]],
    }[side];
    return { ...p, x: p.x + shift(x0, x1, nx[0], nx[1]), y: p.y + shift(y0, y1, ny[0], ny[1]) };
  }
  return { ...p, x: p.x + shift(x0, x1, 0, W), y: p.y + shift(y0, y1, 0, D) };
}

// 방에 붙은 냉장고장들의 rect [x, y, 폭, 깊이]
export function alcoveRects(room) {
  return validAlcoves(room).map(({ rect }) => rect);
}

// 다 적힌 냉장고장과 그 rect 를 짝지어 — 걸러 낸 목록과 원래 목록의 번호가 어긋나지 않게 한 번에 만든다
export function validAlcoves(room) {
  return (room.alcoves ?? []).filter((a) => a.width > 0 && a.depth > 0 && Number.isFinite(a.pos))
    .map((a) => ({ alcove: a, rect: alcoveRect(a, room.width, room.depth) }));
}

// 가운데를 그대로 두고 돌린다 (돌린 뒤 방 밖으로 나가면 안으로 민다).
// 10mm 로 맞추지 않는다 — 폭과 깊이 차이가 10mm 로 안 나눠지면 돌릴 때마다 조금씩 밀려서
export function rotateTo(p, rotation, box, room) {
  const [x0, y0, x1, y1] = footprint(p, box);
  const [cx, cy] = [(x0 + x1) / 2, (y0 + y1) / 2];
  const [bw, bd] = rotation % 180 === 0 ? [box.w, box.d] : [box.d, box.w];
  const a = anchorAt(cx - bw / 2, cy - bd / 2, rotation, box);
  return clampInRoom({ ...p, ...a, rotation }, box, room);
}

// 처음 놓는 자리 — 위쪽 벽(y = 0)에 뒷면을 붙이고 가로 가운데
export function initialPlacement(box, room, snap = (v) => v) {
  return clampInRoom({ x: snap((room.width - box.w) / 2), y: 0, rotation: 0 }, box, room);
}

// 스캔의 지금 냉장고 자리(앞면 가운데, 문이 보는 쪽 — arfit.scan 의 hints.fridge)에 새 냉장고의 앞면 가운데를 맞춘다
const FACING = { 아래쪽: 0, 왼쪽: 90, 위쪽: 180, 오른쪽: 270 };
export function placeAtScan(hint, box, room) {
  const rotation = FACING[hint?.faces];
  if (rotation == null || !Number.isFinite(hint.x) || !Number.isFinite(hint.y)) return null;
  const [bw, bd] = rotation % 180 === 0 ? [box.w, box.d] : [box.d, box.w];
  const x0 = { 0: hint.x - bw / 2, 180: hint.x - bw / 2, 90: hint.x, 270: hint.x - bw }[rotation];
  const y0 = { 0: hint.y - bd, 180: hint.y, 90: hint.y - bd / 2, 270: hint.y - bd / 2 }[rotation];
  const a = anchorAt(Math.round(x0), Math.round(y0), rotation, box);
  return clampInRoom({ ...a, rotation }, box, room);
}

// 판정기로 보낼 placement (docs/02_설계.md)
export function toPlacementJson(p, box) {
  return { product: box.model, x: p.x, y: p.y, rotation: p.rotation };
}

export function fromPlacementJson(raw) {
  const x = Number(raw?.x);
  const y = Number(raw?.y);
  const rotation = Number(raw?.rotation ?? 0);
  if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error("placement 의 x, y 가 숫자가 아닙니다");
  if (!ROTATIONS.includes(rotation)) throw new Error("rotation 은 0, 90, 180, 270 중 하나여야 합니다");
  return { product: raw.product == null ? null : String(raw.product), x, y, rotation };
}

// 알려 주기만 할 것 — 들어가는지는 판정기가 정한다
export function checkPlacement(p, box, room) {
  const warnings = [];
  const [x0, y0, x1, y1] = footprint(p, box);
  // 방 + 냉장고장들이 냉장고 바닥을 다 덮는지 — 덮인 넓이를 더해 본다. 냉장고장은 방 밖에 붙지만,
  // 냉장고장끼리는 겹칠 수 있어(같은 벽 모서리 등) 겹친 넓이는 한 번 빼 준다
  const cut = ([x, y, w, d], [ax0, ay0, ax1, ay1]) => [Math.max(ax0, x), Math.max(ay0, y), Math.min(ax1, x + w), Math.min(ay1, y + d)];
  const area = ([a, b, c, e]) => Math.max(0, c - a) * Math.max(0, e - b);
  const fpBox = [x0, y0, x1, y1];
  const pairs = validAlcoves(room);
  // 꺾인 방(outline)은 감싸는 사각형 안 부분이 실제 방 안인지 한 번 더 본다
  const inBox = cut([0, 0, room.width, room.depth], fpBox);
  const boxOk = !room.outline || !area(inBox) || rectInRoom([inBox[0], inBox[1], inBox[2] - inBox[0], inBox[3] - inBox[1]], room);
  let covered = boxOk ? area(inBox) : 0;
  pairs.forEach(({ rect }, i) => {
    const mine = cut(rect, fpBox);
    covered += area(mine);
    for (const other of pairs.slice(0, i)) covered -= area(cut(other.rect, mine));
  });
  if (covered < (x1 - x0) * (y1 - y0) - 1) warnings.push(pairs.length ? "냉장고가 방과 냉장고장 밖으로 나가 있습니다" : "냉장고가 방 밖으로 나가 있습니다");
  for (const { alcove: a, rect } of pairs) {
    if (a.top == null || box.height == null || !(box.height > a.top) || !area(cut(rect, fpBox))) continue;
    warnings.push(`냉장고 높이(${box.height}mm)가 ${a.name || "냉장고장"} 위 장 아랫면(${a.top}mm)보다 높습니다`);
  }
  for (const o of room.obstacles ?? []) {
    // 냉장고 높이보다 위에 뜬 가구(상부장)는 평면에서 겹쳐도 된다
    const bottom = o.bottom ?? 0;
    if (box.height != null && bottom >= box.height) continue;
    if (x0 < o.x + o.w && o.x < x1 && y0 < o.y + o.d && o.y < y1) warnings.push(`냉장고가 ${o.name || "가구"}와(과) 겹칩니다`);
  }
  return warnings;
}
