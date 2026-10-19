// room.json 만들기·읽기·검사 — 화면(DOM)과 상관없는 부분만 모았다 (Node 에서도 시험할 수 있게).
// 모양은 docs/02_설계.md 의 room.json. 단위 mm, 좌표는 위에서 본 평면(x 오른쪽, y 안쪽).

// 측정 방식 → measure_error (issue #5: 직접 줄자 10mm / 기타 30mm)
export const METHODS = [
  { id: "tape", label: "줄자로 쟀어요", error: 10 },
  { id: "other", label: "눈대중·스캔 앱", error: 30 },
];
// 결과 화면 "줄자로 여기만"에서 잰 가구·냉장고장 하나의 오차 (#71 — 그 항목만 이 오차로 판정)
export const TAPE_ERROR = 10;

// outline: 사각형이 아닌 방(스캔한 ㄱ자 주방 등)의 꼭짓점 [[x, y], …] — 사각형 방이면 null.
// 있으면 width·depth 는 방을 감싸는 사각형 크기이고, 화면에서 바꿀 수 없다
export function newRoom() {
  return { width: 3200, depth: 2800, ceiling: null, outline: null, obstacles: [], alcoves: [], route: [], measureError: 30, source: "직접 입력" };
}

// ── 스캔 파일(아이폰 RoomPlan, #59) — 브라우저에서 판정에 쓰는 모양만 남기고 보낸다 ──
// Room Scanner 같은 앱 파일에는 집 주소·위도·경도·방 이름·메모·사진도 들어 있다. 그런 것은 이 컴퓨터 밖으로 나가지 않게
// 여기서 버린다 (서버의 arfit.scan.strip 도 한 번 더 거른다)
const SCAN_KEYS = ["walls", "floors", "doors", "windows", "openings", "objects"];
const SCAN_ITEM_KEYS = ["category", "dimensions", "transform", "polygonCorners"];

export function stripScan(raw) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("스캔 파일이 JSON 객체가 아닙니다");
  let scan = raw;
  if (typeof raw.roomData === "string") {
    try {
      const bytes = Uint8Array.from(atob(raw.roomData), (c) => c.charCodeAt(0));
      scan = JSON.parse(new TextDecoder().decode(bytes));
    } catch {
      throw new Error("앱 파일 안의 스캔(roomData)을 풀지 못했습니다");
    }
  }
  const out = {};
  for (const key of SCAN_KEYS) {
    if (!Array.isArray(scan?.[key])) continue;
    out[key] = scan[key].filter((it) => it && typeof it === "object")
      .map((it) => Object.fromEntries(SCAN_ITEM_KEYS.filter((k) => k in it).map((k) => [k, it[k]])));
  }
  if (!out.walls?.length && !out.floors?.length) throw new Error("RoomPlan 스캔 파일이 아닙니다 — 벽도 바닥도 없습니다");
  return out;
}

// 점에서 선분까지 거리
function segmentDistance([x, y], [x1, y1], [x2, y2]) {
  const [dx, dy] = [x2 - x1, y2 - y1];
  const t = dx || dy ? Math.max(0, Math.min(1, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy))) : 0;
  return Math.hypot(x - (x1 + t * dx), y - (y1 + t * dy));
}

// 점이 다각형 안에 있나 — 경계에서 tol mm 안이면 안으로 본다
// (스캔한 벽은 1~2mm 기울어 있어서, 벽에 붙은 가구 모서리가 벽 바로 밖으로 잡힌다)
export function insidePolygon([x, y], poly, tol = 0) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (segmentDistance([x, y], poly[i], poly[j]) <= tol + 1e-6) return true;
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

const ROOM_TOL = 20;   // 판정기의 냉장고장 틈 기준과 같은 크기 — 이보다 작은 어긋남은 방 안으로 본다

// 사각형 [x, y, 폭, 깊이] 의 네 모서리가 모두 방 안인가 (사각형 방이면 감싸는 사각형으로)
export function rectInRoom([x, y, w, d], state) {
  const corners = [[x, y], [x + w, y], [x + w, y + d], [x, y + d]];
  // 꺾인 방에서는 네 모서리가 다 안이어도 가운데로 방 모서리가 파고들 수 있다 (ㄷ자 방의 두 팔에 걸친 사각형)
  if (state.outline) {
    const t = ROOM_TOL;
    return corners.every((p) => insidePolygon(p, state.outline, t)) &&
      !state.outline.some(([px, py]) => x + t < px && px < x + w - t && y + t < py && py < y + d - t);
  }
  return x >= 0 && y >= 0 && x + w <= state.width && y + d <= state.depth;
}

// ── 냉장고장(움푹한 자리, alcoves #52) ──
// 화면에서는 "어느 벽에, 벽을 따라 어디서부터, 폭, 깊이, 위 장 아랫면 높이" 로 받는다 — 줄자로 재기 쉬운 값.
// room.json 에는 판정기가 받는 rect [x, y, 폭(x), 깊이(y)] 로 쓴다. 방 밖에 붙은 칸이라 좌표가 음수일 수 있다
export const SIDES = ["위쪽", "아래쪽", "왼쪽", "오른쪽"];
const ALCOVE_GAP = 20;   // 판정기(judge.add_alcoves)와 같은 기준 — 방에서 이만큼 안이면 붙은 자리로 받는다

export function alcoveRect(a, W, D) {
  switch (a.side) {
    case "위쪽": return [a.pos, -a.depth, a.width, a.depth];
    case "아래쪽": return [a.pos, D, a.width, a.depth];
    case "왼쪽": return [-a.depth, a.pos, a.depth, a.width];
    case "오른쪽": return [W, a.pos, a.depth, a.width];
    default: throw new Error(`냉장고장의 벽은 ${SIDES.join("·")} 중 하나여야 합니다`);
  }
}

// rect → { shape: { side, pos, width, depth } | null, note }. 방 밖으로 가장 많이 나간 쪽 벽에 붙인다.
// 판정기처럼 방에서 20mm 안이면 받는다: 틈은 메워 벽에 붙이고(알림), 방 쪽으로 겹친 부분은 이미 방이라 뺀다
export function alcoveFromRect([x, y, w, d], W, D) {
  const lateral = (a0, a1, size) => Math.min(a1, size) - Math.max(a0, 0);     // 벽을 따라 겹치는 길이
  const cands = [
    { side: "위쪽", out: -y, gap: -(y + d), along: lateral(x, x + w, W), shape: (o) => ({ pos: x, width: w, depth: o }) },
    { side: "아래쪽", out: y + d - D, gap: y - D, along: lateral(x, x + w, W), shape: (o) => ({ pos: x, width: w, depth: o }) },
    { side: "왼쪽", out: -x, gap: -(x + w), along: lateral(y, y + d, D), shape: (o) => ({ pos: y, width: d, depth: o }) },
    { side: "오른쪽", out: x + w - W, gap: x - W, along: lateral(y, y + d, D), shape: (o) => ({ pos: y, width: d, depth: o }) },
  ].filter((c) => c.out > 0 && c.along > 0);
  if (!cands.length) return { shape: null, note: "방 안에 있어 냉장고장으로 불러오지 않았습니다 (가구로 넣어 주세요)" };
  const c = cands.reduce((a, b) => (b.out * b.along > a.out * a.along ? b : a));
  if (c.gap > ALCOVE_GAP) return { shape: null, note: `방에서 ${Math.round(c.gap)}mm 떨어져 있어 불러오지 않았습니다 (판정기는 ${ALCOVE_GAP}mm 까지 받음)` };
  const note = c.gap > 0 ? `${c.side} 벽과 ${Math.round(c.gap)}mm 틈이 있어 메워서 붙였습니다` : "";
  return { shape: { side: c.side, ...c.shape(c.out) }, note };
}

// ── 반입 경로(route #46) — 현관에서 이 방까지 냉장고가 지나가는 곳, 순서대로 ──
export const ROUTE_KINDS = { door: "문", hall: "복도", corner: "꺾이는 곳" };

function routeJson(r) {
  if (r.kind === "corner") return { kind: "corner", name: r.name, width_in: r.width_in, width_out: r.width_out };
  const out = { kind: r.kind, name: r.name, width: r.width };
  if (r.height != null) out.height = r.height;
  return out;
}

// 가구가 차지하는 높이 범위 [아랫면, 윗면). 윗면이 없으면 천장까지 막는다고 본다 (판정기와 같은 규칙)
export function heightRange(o) {
  return [o.bottom ?? 0, o.height ?? Infinity];
}

// 화면 상태 → room.json 객체 (사각형 방이면 가로 width × 세로 depth, 아니면 outline 그대로)
export function toRoomJson(state) {
  const { width: w, depth: d } = state;
  const room = {
    walls: state.outline ? state.outline.map((p) => [...p]) : [[0, 0], [w, 0], [w, d], [0, d]],
    obstacles: state.obstacles.map((o) => {
      const out = { name: o.name, rect: [o.x, o.y, o.w, o.d] };
      if (o.bottom) out.bottom = o.bottom;
      if (o.measureError != null) out.measure_error = o.measureError;
      if (o.height != null) out.height = o.height;
      return out;
    }),
  };
  if (state.alcoves?.length) {
    room.alcoves = state.alcoves.map((a) => {
      const out = { name: a.name, rect: alcoveRect(a, w, d) };
      if (a.top != null) out.top = a.top;
      if (a.measureError != null) out.measure_error = a.measureError;
      return out;
    });
  }
  if (state.route?.length) room.route = state.route.map(routeJson);
  if (state.ceiling != null) room.ceiling = state.ceiling;
  room.measure_error = state.measureError;
  room.source = state.source;
  return room;
}

// examples/samples/room_kitchen.json 처럼 좌표 목록은 한 줄로, 가구는 한 줄에 하나씩
export function formatRoomJson(room) {
  const one = (v) => JSON.stringify(v).replaceAll(",", ", ").replaceAll(":", ": ");
  const lines = [
    `  "walls": ${JSON.stringify(room.walls).replaceAll(",", ", ")}`,
    room.obstacles.length
      ? `  "obstacles": [\n${room.obstacles.map((o) => "    " + one(o)).join(",\n")}\n  ]`
      : `  "obstacles": []`,
    ...["alcoves", "route"].filter((k) => room[k]?.length)
      .map((k) => `  "${k}": [\n${room[k].map((o) => "    " + one(o)).join(",\n")}\n  ]`),
    ...(room.ceiling != null ? [`  "ceiling": ${room.ceiling}`] : []),
    `  "measure_error": ${room.measure_error}`,
    `  "source": ${JSON.stringify(room.source)}`,
  ];
  return `{\n${lines.join(",\n")}\n}\n`;
}

// room.json 객체 → 화면 상태. 원점이 (0,0)이 아니면 옮긴다. 축에 맞춘 사각형이 아니면 outline 으로 둔다
export function fromRoomJson(raw) {
  const notes = [];
  if (!raw || !Array.isArray(raw.walls) || raw.walls.length < 3) throw new Error("walls 가 없거나 꼭짓점이 3개보다 적습니다");
  const pts = raw.walls.map((p) => p.map(Number));
  if (pts.some((p) => p.length !== 2 || p.some((v) => !Number.isFinite(v)))) throw new Error("walls 의 좌표가 [x, y] 숫자 쌍이 아닙니다");
  // 끝점을 한 번 더 적은 경우(닫힌 목록)는 하나로 본다
  const last = pts[pts.length - 1];
  if (pts.length > 4 && last[0] === pts[0][0] && last[1] === pts[0][1]) pts.pop();
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const corners = new Set([`${x0},${y0}`, `${x1},${y0}`, `${x1},${y1}`, `${x0},${y1}`]);
  const isRect = pts.length === 4 && x1 > x0 && y1 > y0 && pts.every((p) => corners.has(`${p[0]},${p[1]}`));
  if (!(x1 > x0 && y1 > y0)) throw new Error("walls 가 넓이 없는 선입니다");
  const outline = isRect ? null : pts.map(([x, y]) => [x - x0, y - y0]);
  if (x0 !== 0 || y0 !== 0) notes.push(`방 모서리가 (${x0}, ${y0}) 이라 (0, 0) 으로 옮기고 가구도 같이 옮겼습니다`);

  const obstacles = (raw.obstacles ?? []).map((o, i) => {
    const r = (o.rect ?? []).map(Number);
    if (r.length !== 4 || r.some((v) => !Number.isFinite(v))) throw new Error(`obstacles[${i}] 의 rect 가 [x, y, 폭, 깊이] 가 아닙니다`);
    return { name: String(o.name ?? ""), x: r[0] - x0, y: r[1] - y0, w: r[2], d: r[3], bottom: o.bottom ?? null, height: o.height ?? null,
      ...(o.measure_error != null ? { measureError: Number(o.measure_error) } : {}) };
  });
  const alcoves = [];
  (raw.alcoves ?? []).forEach((a, i) => {
    const r = (a.rect ?? []).map(Number);
    if (r.length !== 4 || r.some((v) => !Number.isFinite(v))) throw new Error(`alcoves[${i}] 의 rect 가 [x, y, 폭, 깊이] 가 아닙니다`);
    const { shape, note } = alcoveFromRect([r[0] - x0, r[1] - y0, r[2], r[3]], x1 - x0, y1 - y0);
    const name = String(a.name ?? "냉장고장");
    if (note) notes.push(`${name}: ${note}`);
    if (shape) alcoves.push({ name, ...shape, top: a.top ?? null, ...(a.measure_error != null ? { measureError: Number(a.measure_error) } : {}) });
  });
  const route = (raw.route ?? []).map((r, i) => {
    if (!(r?.kind in ROUTE_KINDS)) throw new Error(`route[${i}].kind 는 door / hall / corner 중 하나여야 합니다`);
    const num_ = (v) => (v == null ? null : Number(v));
    return r.kind === "corner"
      ? { kind: "corner", name: String(r.name ?? ""), width_in: num_(r.width_in), width_out: num_(r.width_out) }
      : { kind: r.kind, name: String(r.name ?? ""), width: num_(r.width), height: num_(r.height) };
  });
  const measureError = raw.measure_error == null ? 30 : Number(raw.measure_error);
  if (!Number.isFinite(measureError) || measureError < 0) throw new Error("measure_error 가 0 이상 숫자가 아닙니다");
  if (raw.measure_error == null) notes.push("measure_error 가 없어서 30mm 로 두었습니다");
  return {
    state: { width: x1 - x0, depth: y1 - y0, ceiling: raw.ceiling ?? null, outline, obstacles, alcoves, route, measureError, source: raw.source ?? "직접 입력" },
    notes,
  };
}

// 저장을 막아야 하는 문제(errors)와 알려 주기만 할 것(warnings)
export function check(state) {
  const errors = [];
  const warnings = [];
  if (!(state.width > 0 && state.depth > 0)) errors.push("방의 가로·세로는 0보다 커야 합니다");
  if (state.ceiling != null && !(state.ceiling > 0)) errors.push("천장 높이는 0보다 커야 합니다");
  state.obstacles.forEach((o, i) => {
    const label = o.name || `가구 ${i + 1}`;
    if (!o.name.trim()) errors.push(`${i + 1}번째 가구의 이름이 비어 있습니다`);
    if (!(o.w > 0 && o.d > 0)) errors.push(`${label}: 폭·깊이는 0보다 커야 합니다`);
    if (![o.x, o.y, o.w, o.d].every(Number.isFinite)) errors.push(`${label}: 위치·크기에 숫자가 아닌 값이 있습니다`);
    else if (!rectInRoom([o.x, o.y, o.w, o.d], state)) warnings.push(`${label}이(가) 방 밖으로 나가 있습니다`);
    const [lo, hi] = heightRange(o);
    if (lo < 0) errors.push(`${label}: 아랫면 높이는 0 이상이어야 합니다`);
    if (hi <= lo) errors.push(`${label}: 윗면이 아랫면보다 높아야 합니다`);
    if (state.ceiling != null && Number.isFinite(hi) && hi > state.ceiling) warnings.push(`${label}의 윗면이 천장보다 높습니다`);
  });
  (state.alcoves ?? []).forEach((a, i) => {
    const label = a.name || `냉장고장 ${i + 1}`;
    const wall = a.side === "위쪽" || a.side === "아래쪽" ? state.width : state.depth;
    if (!(a.width > 0 && a.depth > 0)) errors.push(`${label}: 폭·깊이는 0보다 커야 합니다`);
    else if (!Number.isFinite(a.pos)) errors.push(`${label}: 시작 위치(벽 끝에서 잰 거리)를 적어 주세요`);
    // 판정기는 방에 붙지 않은 자리를 거절한다 — 벽 길이 밖으로 다 나가면 안 붙는다
    else if (a.pos + a.width <= 0 || a.pos >= wall) errors.push(`${label}: ${a.side} 벽(0~${wall}mm) 밖에 있어 방에 붙지 않습니다`);
    else if (a.pos < 0 || a.pos + a.width > wall) warnings.push(`${label}이(가) ${a.side} 벽 끝을 넘어갑니다`);
    if (a.top != null && !(a.top > 0)) errors.push(`${label}: 위 장 아랫면 높이는 0보다 커야 합니다`);
    if (a.top != null && state.ceiling != null && a.top > state.ceiling) warnings.push(`${label}의 위 장 아랫면이 천장보다 높습니다`);
  });
  (state.route ?? []).forEach((r, i) => {
    const label = `반입 경로 ${i + 1}번째(${r.name || ROUTE_KINDS[r.kind]})`;
    if (r.kind === "corner") {
      if (!(r.width_in > 0 && r.width_out > 0)) errors.push(`${label}: 들어오는 폭·나가는 폭은 0보다 커야 합니다`);
    } else {
      if (!(r.width > 0)) errors.push(`${label}: 폭은 0보다 커야 합니다`);
      if (r.height != null && !(r.height > 0)) errors.push(`${label}: 높이는 0보다 커야 합니다`);
    }
  });
  const overlaps = [];
  for (let i = 0; i < state.obstacles.length; i++) {
    for (let j = i + 1; j < state.obstacles.length; j++) {
      const [a, b] = [state.obstacles[i], state.obstacles[j]];
      // 위에서 봐서 겹쳐도 높이가 안 겹치면(싱크대 위 상부장) 정상이다
      const [[alo, ahi], [blo, bhi]] = [heightRange(a), heightRange(b)];
      if (a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.d && b.y < a.y + a.d && alo < bhi && blo < ahi) {
        overlaps.push(`${a.name || `가구 ${i + 1}`}와(과) ${b.name || `가구 ${j + 1}`}`);
      }
    }
  }
  // 스캔한 방은 의자가 식탁 밑에 들어간 것처럼 겹쳐 잡힌 가구가 많다 — 몇 쌍 넘으면 한 줄로
  if (overlaps.length > 3) warnings.push(`가구 ${overlaps.length}쌍이 겹칩니다: ${overlaps.join(", ")}`);
  else warnings.push(...overlaps.map((t) => `${t}이(가) 겹칩니다`));
  return { errors, warnings };
}
