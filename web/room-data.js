// room.json 만들기·읽기·검사 — 화면(DOM)과 상관없는 부분만 모았다 (Node 에서도 시험할 수 있게).
// 모양은 docs/02_설계.md 의 room.json. 단위 mm, 좌표는 위에서 본 평면(x 오른쪽, y 안쪽).

// 측정 방식 → measure_error (issue #5: 직접 줄자 10mm / 기타 30mm)
export const METHODS = [
  { id: "tape", label: "직접 줄자", error: 10 },
  { id: "other", label: "기타 (눈대중·앱 등)", error: 30 },
];

export function newRoom() {
  return { width: 3200, depth: 2800, ceiling: null, obstacles: [], measureError: 30, source: "직접 입력" };
}

// 가구가 차지하는 높이 범위 [아랫면, 윗면). 윗면이 없으면 천장까지 막는다고 본다 (판정기와 같은 규칙)
export function heightRange(o) {
  return [o.bottom ?? 0, o.height ?? Infinity];
}

// 화면 상태 → room.json 객체 (사각형 방만: 가로 width × 세로 depth)
export function toRoomJson(state) {
  const { width: w, depth: d } = state;
  const room = {
    walls: [[0, 0], [w, 0], [w, d], [0, d]],
    obstacles: state.obstacles.map((o) => {
      const out = { name: o.name, rect: [o.x, o.y, o.w, o.d] };
      if (o.bottom) out.bottom = o.bottom;
      if (o.height != null) out.height = o.height;
      return out;
    }),
  };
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
    ...(room.ceiling != null ? [`  "ceiling": ${room.ceiling}`] : []),
    `  "measure_error": ${room.measure_error}`,
    `  "source": ${JSON.stringify(room.source)}`,
  ];
  return `{\n${lines.join(",\n")}\n}\n`;
}

// room.json 객체 → 화면 상태. 사각형이 아니면 거절하고, 원점이 (0,0)이 아니면 옮긴다.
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
  if (!isRect) throw new Error("지금은 벽이 축에 맞춘 사각형인 방만 불러올 수 있습니다");
  if (x0 !== 0 || y0 !== 0) notes.push(`방 모서리가 (${x0}, ${y0}) 이라 (0, 0) 으로 옮기고 가구도 같이 옮겼습니다`);

  const obstacles = (raw.obstacles ?? []).map((o, i) => {
    const r = (o.rect ?? []).map(Number);
    if (r.length !== 4 || r.some((v) => !Number.isFinite(v))) throw new Error(`obstacles[${i}] 의 rect 가 [x, y, 폭, 깊이] 가 아닙니다`);
    return { name: String(o.name ?? ""), x: r[0] - x0, y: r[1] - y0, w: r[2], d: r[3], bottom: o.bottom ?? null, height: o.height ?? null };
  });
  const measureError = raw.measure_error == null ? 30 : Number(raw.measure_error);
  if (!Number.isFinite(measureError) || measureError < 0) throw new Error("measure_error 가 0 이상 숫자가 아닙니다");
  if (raw.measure_error == null) notes.push("measure_error 가 없어서 30mm 로 두었습니다");
  return {
    state: { width: x1 - x0, depth: y1 - y0, ceiling: raw.ceiling ?? null, obstacles, measureError, source: raw.source ?? "직접 입력" },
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
    else if (o.x < 0 || o.y < 0 || o.x + o.w > state.width || o.y + o.d > state.depth) warnings.push(`${label}이(가) 방 밖으로 나가 있습니다`);
    const [lo, hi] = heightRange(o);
    if (lo < 0) errors.push(`${label}: 아랫면 높이는 0 이상이어야 합니다`);
    if (hi <= lo) errors.push(`${label}: 윗면이 아랫면보다 높아야 합니다`);
    if (state.ceiling != null && Number.isFinite(hi) && hi > state.ceiling) warnings.push(`${label}의 윗면이 천장보다 높습니다`);
  });
  for (let i = 0; i < state.obstacles.length; i++) {
    for (let j = i + 1; j < state.obstacles.length; j++) {
      const [a, b] = [state.obstacles[i], state.obstacles[j]];
      // 위에서 봐서 겹쳐도 높이가 안 겹치면(싱크대 위 상부장) 정상이다
      const [[alo, ahi], [blo, bhi]] = [heightRange(a), heightRange(b)];
      if (a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.d && b.y < a.y + a.d && alo < bhi && blo < ahi) {
        warnings.push(`${a.name || `가구 ${i + 1}`}와(과) ${b.name || `가구 ${j + 1}`}이(가) 겹칩니다`);
      }
    }
  }
  return { errors, warnings };
}
