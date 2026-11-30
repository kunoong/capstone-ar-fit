// 방 입력 화면 — 방(직접 입력한 사각형 또는 아이폰 스캔)과 가구로 room.json 을, 냉장고를 놓아 placement 를 저장·불러온다.
// 데이터 변환·검사는 room-data.js, placement-data.js, 여기는 화면만.

import { METHODS, newRoom, toRoomJson, formatRoomJson, fromRoomJson, check, heightRange, SIDES, ROUTE_KINDS, stripScan, alcoveRect } from "./room-data.js";
import {
  ROTATIONS, SAMPLE_PRODUCTS, productBox, footprint, anchorAt, clampInRoom, rotateTo,
  initialPlacement, toPlacementJson, fromPlacementJson, checkPlacement, sizeFromVerdict, alcoveRects, validAlcoves, placeAtScan,
} from "./placement-data.js";
import { el, drawVerdictShapes, drawDoorSwings, renderResult, arNotes } from "./verdict-view.js";
import { conclusion, keyFigure, items as friendlyItems, fixes, plain, josa } from "./result-text.js";
import { tapeSteps, applyTape, tapeOutcome } from "./tape-guide.js";
import { checklistData, drawChecklist } from "./checklist.js";
import { SPOT_BOX, FRONT, FIT_LEVELS, backCenter, alcoveSpot, uniqueModels, groupFit } from "./spot-data.js";

const SNAP = 10;
const DRAFT_KEY = "arfit.room.draft";
const DRAFT_EXTRA_KEY = "arfit.room.draft.extra";
const PLACEMENT_KEY = "arfit.placement.draft";
const EXAMPLE = "../examples/samples/room_kitchen.json";
const PRODUCT_DIR = "../examples/samples/";

const $ = (id) => document.getElementById(id);
// 화면(HTML) 요소 — verdict-view.js 의 el() 은 평면도용 SVG 요소를 만들어서, 목록·글에 쓰면 보이지 않는다
const html = (tag, props = {}) => Object.assign(document.createElement(tag), props);
let state = loadDraft() ?? newRoom();
let selected = -1;
let fileName = "room.json";
// 놓인 냉장고 — { id, box: productBox(), checked: 사람 확인 여부, p: {x, y, rotation} }, 안 놓았으면 null
let fridge = null;
// 판정 API(/judge) 결과 — 배치나 방이 바뀌면 다시 묻는다
// problem: 판정을 못 받은 까닭 { text, retry } — ② 화면의 작은 표시와 ③ 화면에 같이 보인다
const judging = { verdict: null, sentKey: null, busy: false, next: null, problem: null };

// 입력칸 값 → 숫자 (비었으면 null)
const num = (input) => (input.value.trim() === "" ? null : Number(input.value));
const snap = (v) => Math.round(v / SNAP) * SNAP;

// ── 저장해 둔 입력 (브라우저를 닫아도 이어서 하도록, 안 되면 그냥 새로 시작) ──
function loadDraft() {
  try {
    const raw = localStorage.getItem(DRAFT_KEY);
    if (!raw) return null;
    const draft = fromRoomJson(JSON.parse(raw)).state;
    // 냉장고장·반입 경로는 적다 만 칸(빈 시작 위치 등)까지 입력한 그대로 — room.json 을 거치면 빈칸이 0 이 된다
    const extra = JSON.parse(localStorage.getItem(DRAFT_EXTRA_KEY) ?? "null");
    if (Array.isArray(extra?.alcoves)) draft.alcoves = extra.alcoves;
    if (Array.isArray(extra?.route)) draft.route = extra.route;
    // 스캔에서 받은 것(고를 문, 지금 냉장고 자리, 알림) — room.json 에는 없는 칸
    if (extra?.scan && draft.source?.includes("스캔")) draft.scan = extra.scan;
    return draft;
  } catch {
    return null;
  }
}
function saveDraft() {
  try {
    localStorage.setItem(DRAFT_KEY, JSON.stringify(toRoomJson(state)));
    localStorage.setItem(DRAFT_EXTRA_KEY, JSON.stringify({ alcoves: state.alcoves ?? [], route: state.route ?? [], scan: state.scan ?? null }));
    localStorage.setItem(PLACEMENT_KEY, JSON.stringify(fridge && { id: fridge.id, ...fridge.p }));
  } catch {}
}
function loadPlacementDraft() {
  try {
    return JSON.parse(localStorage.getItem(PLACEMENT_KEY));
  } catch {
    return null;
  }
}

// ── 평면도 ──
let planU = 10;
let planBox = [0, 0, 0, 0];
const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);
function drawPlan() {
  const svg = $("plan");
  const pad = 200;
  // 자리부터 찾기의 자리 표시 화면에서는 냉장고 대신 자리 상자를 그린다
  const spotMode = view === "spot" && !!spot;
  const spotRect = spotMode ? spotFootprint() : null;
  const fp = spotMode ? spotRect : fridge ? footprint(fridge.p, fridge.box) : null;
  const alcoves = state.width > 0 && state.depth > 0 ? alcoveRects(state) : [];
  const xs = [0, state.width || 1, ...state.obstacles.flatMap((o) => [o.x, o.x + o.w]), ...alcoves.flatMap(([x, , w]) => [x, x + w]),
    ...(fp ? [fp[0], fp[2]] : [])].filter(Number.isFinite);
  const ys = [0, state.depth || 1, ...state.obstacles.flatMap((o) => [o.y, o.y + o.d]), ...alcoves.flatMap(([, y, , d]) => [y, y + d]),
    ...(fp ? [fp[1], fp[3]] : [])].filter(Number.isFinite);
  const [x0, y0] = [Math.min(...xs) - pad, Math.min(...ys) - pad];
  const vbW = Math.max(...xs) + pad - x0;
  svg.setAttribute("viewBox", `${x0} ${y0} ${vbW} ${Math.max(...ys) + pad - y0}`);
  // 화면 1px 이 평면도에서 몇 mm 인지 — 글자·손잡이를 방 크기와 상관없이 읽히는 크기로 그린다 (style.css 의 --u)
  planU = vbW / (svg.clientWidth || 340);
  planBox = [x0, y0, x0 + vbW, Math.max(...ys) + pad];
  svg.style.setProperty("--u", planU.toFixed(2));
  svg.replaceChildren(el("title", { id: "plan-title" }, `방 평면도 — 가로 ${state.width}mm, 세로 ${state.depth}mm, 가구 ${state.obstacles.length}개`));

  if (state.width > 0 && state.depth > 0) {
    const shape = (cls) => state.outline
      ? el("polygon", { class: cls, points: state.outline.map((p) => p.join(",")).join(" ") })
      : el("rect", { class: cls, x: 0, y: 0, width: state.width, height: state.depth });
    // 벽은 굵은 띠를 먼저 그리고 방 바닥으로 안쪽 절반을 덮는다 — 띠가 방 안을 가리지 않아 치수가 그대로다
    svg.append(shape("wall"), shape("room"));
    svg.append(el("text", { class: "dim", x: state.width / 2, y: -100 }, `${state.width}`));
    svg.append(el("text", { class: "dim", x: -100, y: state.depth / 2, transform: `rotate(-90 -100 ${state.depth / 2})` }, `${state.depth}`));
    drawAlcoves(svg);
  }
  state.obstacles.forEach((o, i) => {
    if (![o.x, o.y, o.w, o.d].every(Number.isFinite) || o.w <= 0 || o.d <= 0) return;
    // 공중에 뜬 가구(상부장)는 점선으로, 높이 범위를 이름 아래에 적는다
    const floating = o.bottom > 0;
    const g = el("g", { class: `obstacle-item${floating ? " floating" : ""}${i === selected ? " selected" : ""}`, "data-index": i });
    g.append(el("rect", { class: "obstacle", x: o.x, y: o.y, width: o.w, height: o.d }));
    // 상부장은 아래 가구와 평면이 겹치기 쉬워 이름을 윗변에 붙여 적는다
    const label = (o.name || `가구 ${i + 1}`) + (floating ? ` ${o.bottom}~${o.height ?? "천장"}` : "");
    g.append(el("text", { x: o.x + o.w / 2, y: floating ? o.y + 95 : o.y + o.d / 2 + 30 }, label));
    svg.append(g);
  });
  if (spotMode) {
    svg.classList.remove("swing-in");
    return drawSpot(svg, spotRect);
  }
  // 판정 결과(문이 도는 영역·설치 여유)는 냉장고 밑에. 새 결과를 기다리는 동안은 흐리게
  if (fp && judging.verdict) {
    const g = el("g", { class: `verdict${judging.busy ? " stale" : ""}` });
    drawVerdictShapes(g, judging.verdict, { body: false, swings: false });
    svg.append(g);
  }
  if (fp) drawFridge(svg, fp);
  // 문 열림은 냉장고 위에 — 조금만 열리는 문(예: 9°)도 문짝이 냉장고 그림에 가려지지 않게
  if (fp && judging.verdict) {
    const g = el("g", { class: `verdict${judging.busy ? " stale" : ""}` });
    drawDoorSwings(g, judging.verdict);
    svg.append(g);
  }
  // 결과에 처음 들어올 때만 문이 닫힌 데서부터 돈다
  const swing = !!fp && firstShow(judging.verdict);
  svg.classList.toggle("swing-in", swing);
  if (swing) revealed = judging.verdict;
  if (fp && judging.verdict) drawContacts(svg, judging.verdict);
}

// 냉장고를 위에서 본 모습 — 그림자, 둥근 본체, 앞쪽 문짝 칸(양문이면 가운데에서 나눔)과 손잡이.
// 판정 결과를 기다리지 않고 자리만으로 그려서, 끄는 동안에도 손가락을 바로 따라온다
function drawFridge(svg, [x0, y0, x1, y1]) {
  const { p, box } = fridge;
  const g = el("g", { class: "fridge" });
  const grad = el("linearGradient", { id: "fridge-panel", x1: 0, y1: 0, x2: 1, y2: 1 });
  // 색은 tokens.css 의 --fridge-a/b/c — 테마를 바꾸면 평면도의 냉장고도 같이 바뀐다
  grad.append(el("stop", { offset: 0, style: "stop-color: var(--fridge-a)" }), el("stop", { offset: 0.55, style: "stop-color: var(--fridge-b)" }), el("stop", { offset: 1, style: "stop-color: var(--fridge-c)" }));
  const defs = el("defs");
  defs.append(grad);
  g.append(defs);
  const w = x1 - x0, h = y1 - y0;
  g.append(el("rect", { class: "fridge-shadow", x: x0 + 18, y: y0 + 34, width: w, height: h, rx: 36 }));
  g.append(el("rect", { class: "fridge-body", x: x0, y: y0, width: w, height: h, rx: 36 }));
  // 문짝 두께 = 전체 깊이 − 문 뺀 깊이 (판정기가 쓴 크기, 없으면 깊이의 12%)
  const size = judging.verdict?.meta?.product_size;
  // 도면 값이 아주 얇아도(예: 14mm) 화면에서 문짝으로 보이게 60mm 는 둔다
  const door = Math.min(Math.max((size?.depth && size?.depth_without_door ? size.depth - size.depth_without_door : box.d * 0.12), 60), box.d * 0.3);
  const doorCount = Object.keys(judging.verdict?.geometry?.doors ?? {}).length || 2;
  const split = doorCount >= 2;
  // 제품 기준(앞면이 아래)으로 문짝 칸을 정하고, 놓인 방향으로 돌린다
  const local = split
    ? [[0, box.d - door, box.w / 2, box.d], [box.w / 2, box.d - door, box.w, box.d]]
    : [[0, box.d - door, box.w, box.d]];
  const toPlan = ([ax, ay]) => ({
    0: [x0 + ax, y0 + ay], 90: [x1 - ay, y0 + ax], 180: [x1 - ax, y1 - ay], 270: [x0 + ay, y1 - ax],
  }[p.rotation]);
  for (const [ax0, ay0, ax1, ay1] of local) {
    const a = toPlan([ax0, ay0]), b = toPlan([ax1, ay1]);
    g.append(el("rect", { class: "fridge-door", x: Math.min(a[0], b[0]) + 6, y: Math.min(a[1], b[1]) + 6,
      width: Math.abs(b[0] - a[0]) - 12, height: Math.abs(b[1] - a[1]) - 12, rx: 14 }));
  }
  // 손잡이 — 양문이면 가운데 양쪽, 한 문이면 오른쪽 끝
  const handles = split ? [box.w / 2 - 60, box.w / 2 + 60] : [box.w - 70];
  for (const hx of handles) {
    const a = toPlan([hx, box.d - door * 0.15]), b = toPlan([hx, box.d - door * 0.85]);
    g.append(el("line", { class: "fridge-handle", x1: a[0], y1: a[1], x2: b[0], y2: b[1] }));
  }
  const [cx, cy] = toPlan([box.w / 2, (box.d - door) / 2]);
  // 모델명은 화면에서 11px 쯤으로, 냉장고 그림 폭을 넘지 않게
  const fs = Math.max(48, Math.min(clamp(planU * 11, 74, 120), (w - 120) / (0.64 * Math.max(String(box.model).length, 6))));
  g.append(el("text", { class: "fridge-model", x: cx, y: cy - fs * 0.1, style: `font-size: ${fs}px` }, box.model));
  g.append(el("text", { class: "fridge-size", x: cx, y: cy + fs * 0.95, style: `font-size: ${fs * 0.78}px` }, `${Math.round(box.w)} × ${Math.round(box.d)}`));
  // x, y 가 가리키는 점 — 자리 정하기에서만. 결과 화면의 점은 "문이 닿는 곳" 하나뿐이어야 헷갈리지 않는다 (#68)
  if ($("step-result").hidden) g.append(el("circle", { class: "fridge-anchor", cx: p.x, cy: p.y, r: 30 }));
  svg.append(g);
  if ($("step-result").hidden) {
    const r = el("g", { class: "fridge-rotate", role: "button", tabindex: 0, "aria-label": `냉장고 돌리기 — 누른 채로 끌어서 돌려요 (지금 ${p.rotation}°)` });
    // 손가락으로 잡을 수 있게 — 보이는 원은 화면에서 지름 36px 쯤, 잡히는 범위는 44px 이상
    const rr = Math.max(130, planU * 18);
    r.append(el("circle", { class: "hit", cx: x1, cy: y0, r: Math.max(rr, planU * 24) }), el("circle", { cx: x1, cy: y0, r: rr }),
      el("text", { x: x1, y: y0 + rr * 0.42, style: `font-size: ${rr * 1.3}px` }, "↻"));
    svg.append(r);
  }
}

function rotateFridge() {
  if (!fridge) return;
  const next = ROTATIONS[(ROTATIONS.indexOf(fridge.p.rotation) + 1) % ROTATIONS.length];
  setFridge(rotateTo(fridge.p, next, fridge.box, state));
}

function showRotatePreview(svg, drag) {
  const turn = `rotate(${drag.angle - drag.base} ${drag.cx} ${drag.cy})`;
  for (const g of svg.querySelectorAll(".fridge, .fridge-rotate")) g.setAttribute("transform", turn);
}

// 냉장고장 — 방 밖에 붙은 칸. 벽선 중 입구 부분은 지워서 방과 이어진 것처럼 그린다
function drawAlcoves(svg) {
  validAlcoves(state).forEach(({ alcove: a, rect: [x, y, w, d] }) => {
    const g = el("g", { class: "alcove" });
    g.append(el("rect", { class: "alcove-cell", x, y, width: w, height: d }));
    const open = { 위쪽: [x, 0, x + w, 0], 아래쪽: [x, state.depth, x + w, state.depth],
      왼쪽: [0, y, 0, y + d], 오른쪽: [state.width, y, state.width, y + d] }[a.side];
    g.append(el("line", { class: "alcove-opening", x1: open[0], y1: open[1], x2: open[2], y2: open[3] }));
    g.append(el("text", { x: x + w / 2, y: y + d / 2 + 30 }, (a.name || "냉장고장") + (a.top != null ? ` · 위 장 ${a.top}` : "")));
    svg.append(g);
  });
}

// 가구 끌어서 옮기기 — 화면 좌표를 mm 좌표로 바꿔 계산한다
function toMm(svg, e) {
  const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  return [p.x, p.y];
}
function enableDrag() {
  const svg = $("plan");
  let drag = null;
  svg.addEventListener("pointerdown", (e) => {
    if (view === "spot") {
      if (!spot || !e.target.closest(".spot")) return;
      const [mx, my] = toMm(svg, e);
      if (spot.alcove != null) detachSpot();
      const [x0, y0] = footprint(spot.p, SPOT_BOX);
      drag = { spot: true, dx: clamp(mx - x0, 0, SPOT_BOX.w), dy: clamp(my - y0, 0, SPOT_BOX.d) };
      svg.setPointerCapture(e.pointerId);
      e.preventDefault();
      return;
    }
    if (fridge && e.target.closest(".fridge-rotate")) {
      const [x0, y0, x1, y1] = footprint(fridge.p, fridge.box);
      const [cx, cy] = [(x0 + x1) / 2, (y0 + y1) / 2];
      const [mx, my] = toMm(svg, e);
      drag = { rotate: true, cx, cy,
        from: (Math.atan2(my - cy, mx - cx) * 180) / Math.PI, base: fridge.p.rotation, angle: fridge.p.rotation };
      svg.setPointerCapture(e.pointerId);
      e.preventDefault();
      return;
    }
    if (fridge && e.target.closest(".fridge")) {
      const [mx, my] = toMm(svg, e);
      const [x0, y0] = footprint(fridge.p, fridge.box);
      drag = { fridge: true, dx: mx - x0, dy: my - y0 };
      svg.setPointerCapture(e.pointerId);
      e.preventDefault();
      return;
    }
    const g = e.target.closest(".obstacle-item");
    if (!g) return;
    const i = Number(g.dataset.index);
    const [mx, my] = toMm(svg, e);
    drag = { i, dx: mx - state.obstacles[i].x, dy: my - state.obstacles[i].y };
    select(i);
    svg.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  svg.addEventListener("pointermove", (e) => {
    if (!drag) return;
    if (drag.spot) {
      const [mx, my] = toMm(svg, e);
      const a = anchorAt(mx - drag.dx, my - drag.dy, spot.p.rotation, SPOT_BOX);
      setSpot(snapBack(clampInRoom({ ...spot.p, x: snap(a.x), y: snap(a.y) }, SPOT_BOX, state)));
      return;
    }
    if (drag.rotate) {
      const [mx, my] = toMm(svg, e);
      let a = drag.base + (Math.atan2(my - drag.cy, mx - drag.cx) * 180) / Math.PI - drag.from;
      a = ((a % 360) + 360) % 360;
      const near = (Math.round(a / 90) * 90) % 360;
      const gap = Math.min(Math.abs(a - near), 360 - Math.abs(a - near));
      if (gap < 12) a = near;
      drag.angle = a;
      showRotatePreview(svg, drag);
      return;
    }
    if (drag.fridge) {
      const [mx, my] = toMm(svg, e);
      const a = anchorAt(mx - drag.dx, my - drag.dy, fridge.p.rotation, fridge.box);
      setFridge(clampInRoom({ ...fridge.p, x: snap(a.x), y: snap(a.y) }, fridge.box, state));
      return;
    }
    const o = state.obstacles[drag.i];
    const [mx, my] = toMm(svg, e);
    // 방 안에서만 움직이도록 가둔다
    o.x = Math.min(Math.max(snap(mx - drag.dx), 0), Math.max(state.width - o.w, 0));
    o.y = Math.min(Math.max(snap(my - drag.dy), 0), Math.max(state.depth - o.d, 0));
    syncRow(drag.i);
    refresh();
  });
  const end = () => {
    if (drag?.rotate) {
      const q = (Math.round(drag.angle / 90) * 90) % 360;
      if (q !== drag.base) setFridge(rotateTo(fridge.p, q, fridge.box, state));
      else drawPlan();
    }
    drag = null;
  };
  svg.addEventListener("pointerup", end);
  svg.addEventListener("keydown", (e) => {
    // 자리 상자는 화살표 키로도 옮긴다 (50mm 씩)
    const step = { ArrowLeft: [-50, 0], ArrowRight: [50, 0], ArrowUp: [0, -50], ArrowDown: [0, 50] }[e.key];
    if (view === "spot" && spot && step && e.target.closest(".spot")) {
      e.preventDefault();
      if (spot.alcove != null) detachSpot();
      setSpot(clampInRoom({ ...spot.p, x: spot.p.x + step[0], y: spot.p.y + step[1] }, SPOT_BOX, state));
      $("plan").querySelector(".spot")?.focus();
      return;
    }
    if ((e.key === "Enter" || e.key === " ") && e.target.closest(".fridge-rotate")) {
      e.preventDefault();
      rotateFridge();
    }
  });
  svg.addEventListener("pointercancel", end);
}

// ── 가구 표 ──
const FIELDS = [
  ["name", "이름", "text"],
  ["x", "위치 x", "number"],
  ["y", "위치 y", "number"],
  ["w", "가로", "number"],
  ["d", "세로", "number"],
  ["bottom", "아랫면 높이", "number"],
  ["height", "윗면 높이", "number"],
];
const TRASH = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/></svg>';
const DOTS = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="19" cy="12" r="1.6"/></svg>';

function buildRows() {
  const body = $("obstacles");
  body.replaceChildren();
  state.obstacles.forEach((o, i) => {
    const fields = [];
    for (const [key, label, type] of FIELDS) {
      const field = html("label", { textContent: label });
      const input = Object.assign(document.createElement("input"), { type, value: o[key] ?? "" });
      input.dataset.key = key;
      input.setAttribute("aria-label", `${o.name || `가구 ${i + 1}`} ${label}`);
      if (type === "number") Object.assign(input, { step: SNAP, inputMode: "numeric" });
      if (key === "bottom") input.placeholder = "0";
      if (key === "height") input.placeholder = "천장";
      input.addEventListener("focus", () => select(i, false));
      input.addEventListener("input", () => {
        o[key] = type === "number" ? num(input) : input.value;
        refresh();
      });
      field.append(input);
      fields.push(field);
    }
    const li = itemCard(() => o.name || `가구 ${i + 1}`, () => `가로 ${o.w ?? "?"} × 세로 ${o.d ?? "?"} mm`, fields, () => {
      state.obstacles.splice(i, 1);
      selected = -1;
      buildRows();
      refresh();
    });
    li.dataset.index = i;
    if (i === selected) li.classList.add("selected");
    body.append(li);
  });
}

function syncRow(i) {
  const li = $("obstacles").querySelector(`[data-index="${i}"]`);
  if (!li) return;
  for (const input of li.querySelectorAll("input")) input.value = state.obstacles[i][input.dataset.key] ?? "";
}

function select(i, redraw = true) {
  selected = i;
  for (const li of $("obstacles").children) li.classList.toggle("selected", Number(li.dataset.index) === i);
  if (redraw) drawPlan();
  else for (const g of $("plan").querySelectorAll(".obstacle-item")) g.classList.toggle("selected", Number(g.dataset.index) === i);
}

// ── 방 크기, 측정 방식 ──
function syncForm() {
  $("width").value = state.width ?? "";
  $("depth").value = state.depth ?? "";
  // 스캔한 꺾인 방은 감싸는 크기만 보여 준다 — 가로·세로를 바꾸면 벽 모양과 어긋난다
  $("width").disabled = $("depth").disabled = Boolean(state.outline);
  $("outline-note").hidden = !state.outline;
  $("ceiling").value = state.ceiling ?? "";
  for (const input of $("methods").querySelectorAll("input")) {
    input.checked = METHODS.find((m) => m.id === input.value).error === state.measureError;
  }
  const known = METHODS.some((m) => m.error === state.measureError);
  $("error-note").textContent = known
    ? `재는 방법에 따라 ${state.measureError}mm 쯤 틀릴 수 있다고 보고, 그 안이면 "확인"으로 알려 드려요.`
    : `불러온 파일대로 ${state.measureError}mm 쯤 틀릴 수 있다고 보고 판정해요. 재는 방법을 고르면 바뀌어요.`;
}

function buildMethods() {
  for (const m of METHODS) {
    const label = document.createElement("label");
    const input = Object.assign(document.createElement("input"), { type: "radio", name: "method", value: m.id });
    input.addEventListener("change", () => {
      state.measureError = m.error;
      syncForm();
      refresh();
    });
    label.append(input, ` ${m.label} (${m.error}mm)`);
    $("methods").append(label);
  }
}

// ── 검사 결과와 미리 보기 ──
function refresh() {
  followScanSpot();
  renderScanCard();
  // 접어 둔 "방 크기 · 가구" 제목에 지금 값을 — 펼치지 않아도 무엇이 들어 있는지 보이게 (#68)
  $("room-summary").textContent = `목록 ${state.obstacles.length}개`;
  const { errors, warnings } = check(state);
  const list = $("problems");
  list.replaceChildren(
    ...errors.map((t) => Object.assign(document.createElement("li"), { className: "fail", textContent: `✕ ${t}` })),
    ...warnings.map((t) => Object.assign(document.createElement("li"), { className: "warn", textContent: `△ ${t}` }))
  );
  if (fridge) {
    list.append(...checkPlacement(fridge.p, fridge.box, state).map((t) =>
      Object.assign(document.createElement("li"), { className: "warn", textContent: `△ ${t}` })));
  }
  syncSpot(errors);
  $("save").disabled = errors.length > 0;
  $("preview").textContent = formatRoomJson(toRoomJson(state));
  $("save-placement").disabled = !fridge;
  $("placement-preview").textContent = fridge ? formatPlacement() : "냉장고를 놓으면 여기에 나옵니다.";
  requestJudge(errors.length > 0);
  drawPlan();
  saveDraft();
}

function showNotes(notes, level = "warn") {
  const list = $("problems");
  for (const t of notes) list.append(Object.assign(document.createElement("li"), { className: level, textContent: `${level === "fail" ? "✕" : "ⓘ"} ${t}` }));
}

// ── 냉장고장·반입 경로 입력 (한 줄에 한 곳, 칸마다 이름표) ──
function labeled(text, input) {
  const label = Object.assign(document.createElement("label"), { className: "mini" });
  label.append(`${text} `, input);
  return label;
}

function numberField(obj, key, placeholder = "") {
  const input = Object.assign(document.createElement("input"), { type: "number", step: SNAP, inputMode: "numeric", placeholder, value: obj[key] ?? "" });
  input.addEventListener("input", () => { obj[key] = num(input); refresh(); });
  return input;
}

function textField(obj, key, placeholder = "") {
  const input = Object.assign(document.createElement("input"), { type: "text", placeholder, value: obj[key] ?? "" });
  input.addEventListener("input", () => { obj[key] = input.value; refresh(); });
  return input;
}

function choiceField(obj, key, options, onChange) {
  const select = document.createElement("select");
  for (const [value, text] of options) select.append(Object.assign(document.createElement("option"), { value, textContent: text }));
  select.value = obj[key];
  select.addEventListener("change", () => { obj[key] = select.value; onChange?.(); refresh(); });
  return select;
}

function itemCard(title, detail, fields, onDelete, extra = []) {
  const li = html("li", { className: "item" });
  const name = html("b");
  const size = html("span");
  const show = () => {
    name.textContent = title();
    size.textContent = detail();
  };
  show();
  const info = html("div", { className: "item-info" });
  info.append(name, size);
  const box = html("div", { className: "item-fields", hidden: true });
  box.append(...fields);
  box.addEventListener("input", show);
  box.addEventListener("change", show);
  li.openItem = () => openItem(li, box, title());
  const menu = html("button", { type: "button", className: "item-menu", innerHTML: DOTS });
  menu.setAttribute("aria-label", `${title()} 자세히`);
  menu.addEventListener("click", li.openItem);
  const del = html("button", { type: "button", className: "item-del", innerHTML: TRASH });
  del.setAttribute("aria-label", `${title()} 지우기`);
  del.addEventListener("click", onDelete);
  const head = html("div", { className: "item-head" });
  head.append(info, ...extra, menu, del);
  li.append(head, box);
  return li;
}

let itemOpen = null;

function openItem(li, box, title) {
  $("item-title").textContent = title;
  box.hidden = false;
  $("item-body").replaceChildren(box);
  itemOpen = { li, box };
  $("item-panel").hidden = false;
}

function closeItem() {
  if (itemOpen) {
    itemOpen.box.hidden = true;
    itemOpen.li.append(itemOpen.box);
    itemOpen = null;
  }
  $("item-panel").hidden = true;
}

function buildAlcoves() {
  const ul = $("alcoves");
  ul.replaceChildren();
  state.alcoves ??= [];
  state.alcoves.forEach((a, i) => {
    ul.append(itemCard(() => a.name || "냉장고장", () => `가로 ${a.width ?? "?"} × 깊이 ${a.depth ?? "?"} mm · ${a.side} 벽`,
      [labeled("이름", textField(a, "name", "냉장고장")),
        labeled("벽", choiceField(a, "side", SIDES.map((s) => [s, s]))),
        labeled("시작 위치", numberField(a, "pos")), labeled("가로", numberField(a, "width")),
        labeled("깊이", numberField(a, "depth")), labeled("위 장 아랫면", numberField(a, "top", "없음"))],
      () => { state.alcoves.splice(i, 1); buildAlcoves(); refresh(); }));
  });
}

const ROUTE_DEFAULTS = {
  door: { kind: "door", name: "현관문", width: 900, height: 2000 },
  hall: { kind: "hall", name: "복도", width: 1000, height: null },
  corner: { kind: "corner", name: "복도 꺾임", width_in: 1000, width_out: 1000 },
};

const HANDLE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 8h14M5 12h14M5 16h14"/></svg>';

function moveRoute(from, to) {
  const [r] = state.route.splice(from, 1);
  state.route.splice(to, 0, r);
  buildRoute();
  refresh();
}

function enableRouteDrag(handle, li) {
  handle.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    const ol = li.parentElement;
    ol.setPointerCapture(e.pointerId);
    li.classList.add("dragging");
    const move = (ev) => {
      const after = [...ol.children].find((x) => {
        if (x === li) return false;
        const box = x.getBoundingClientRect();
        return ev.clientY < box.top + box.height / 2;
      }) ?? null;
      if (li.nextElementSibling !== after) ol.insertBefore(li, after);
    };
    const done = () => {
      ol.removeEventListener("pointermove", move);
      ol.removeEventListener("pointerup", done);
      ol.removeEventListener("pointercancel", done);
      li.classList.remove("dragging");
      const to = [...ol.children].indexOf(li);
      const from = Number(li.dataset.index);
      if (to !== from) moveRoute(from, to);
    };
    ol.addEventListener("pointermove", move);
    ol.addEventListener("pointerup", done);
    ol.addEventListener("pointercancel", done);
  });
  handle.addEventListener("keydown", (e) => {
    const from = Number(li.dataset.index);
    const to = e.key === "ArrowUp" ? from - 1 : e.key === "ArrowDown" ? from + 1 : null;
    if (to == null || to < 0 || to >= state.route.length) return;
    e.preventDefault();
    moveRoute(from, to);
    $("route").querySelector(`[data-index="${to}"] .item-handle`)?.focus();
  });
}

function routeText(r) {
  if (r.kind === "corner") return `${ROUTE_KINDS.corner} · 들어오는 폭 ${r.width_in ?? "?"} · 나가는 폭 ${r.width_out ?? "?"} mm`;
  return `${ROUTE_KINDS[r.kind]} · 폭 ${r.width ?? "?"}${r.height != null ? ` · 높이 ${r.height}` : ""} mm`;
}

function buildRoute() {
  const ol = $("route");
  ol.replaceChildren();
  state.route ??= [];
  buildScanDoors();
  state.route.forEach((r, i) => {
    const li = document.createElement("li");
    const kind = choiceField(r, "kind", Object.entries(ROUTE_KINDS), () => {
      // 종류를 바꾸면 그 종류의 칸으로 — 이름과 이미 적은 폭은 그대로 (문 ↔ 복도는 폭·높이, 꺾이는 곳은 들어오는·나가는 폭)
      const old = { ...r };
      for (const k of Object.keys(r)) delete r[k];
      Object.assign(r, ROUTE_DEFAULTS[kind.value], { name: old.name });
      const width = old.width ?? old.width_in;
      if (r.kind === "corner") Object.assign(r, width != null ? { width_in: width, width_out: old.width_out ?? width } : {});
      else Object.assign(r, width != null ? { width } : {}, old.kind !== "corner" ? { height: old.height ?? null } : {});
      const wasOpen = !$("item-panel").hidden;
      buildRoute();
      if (wasOpen) $("route").children[i]?.openItem();
    });
    const fields = [labeled("종류", kind), labeled("이름", textField(r, "name", ROUTE_KINDS[r.kind]))];
    if (r.kind === "corner") fields.push(labeled("들어오는 폭", numberField(r, "width_in")), labeled("나가는 폭", numberField(r, "width_out")));
    else fields.push(labeled("폭", numberField(r, "width")), labeled("높이", numberField(r, "height", "모름")));
    const card = itemCard(() => `${i + 1}. ${r.name || ROUTE_KINDS[r.kind]}`, () => routeText(r), fields,
      () => { state.route.splice(i, 1); buildRoute(); refresh(); });
    card.dataset.index = i;
    const handle = html("button", { type: "button", className: "item-handle", innerHTML: HANDLE });
    handle.setAttribute("aria-label", `${r.name || ROUTE_KINDS[r.kind]} 순서 바꾸기 — 끌거나 위·아래 화살표`);
    enableRouteDrag(handle, card);
    card.querySelector(".item-head").prepend(handle);
    ol.append(card);
  });
}

function replaceState(next, notes = []) {
  state = next;
  measured = null;
  selected = -1;
  syncForm();
  buildRows();
  buildAlcoves();
  buildRoute();
  refresh();
  showNotes(notes);
}

// ── 판정 API ──
// 방이나 배치가 바뀔 때마다 부른다. 같은 내용은 다시 묻지 않고, 묻는 중에 또 바뀌면
// 가장 마지막 것 하나만 기다렸다가 이어서 묻는다 (끄는 동안에도 결과가 따라오게)
function requestJudge(roomHasErrors) {
  $("result").hidden = !fridge;
  if (!fridge) {
    Object.assign(judging, { verdict: null, sentKey: null, next: null });
    return;
  }
  if (roomHasErrors) {
    Object.assign(judging, { verdict: null, sentKey: null, next: null });
    showJudgeStatus("고칠 곳(✕)이 있어서 아직 확인하지 못했어요.", "fail");
    return;
  }
  const body = {
    product: fridge.id,
    room: toRoomJson(state),
    placement: { x: fridge.p.x, y: fridge.p.y, rotation: fridge.p.rotation },
  };
  const key = JSON.stringify(body);
  if (key === judging.sentKey && !judging.next) return;
  judging.next = { body, key };
  if (!judging.verdict) showJudgeStatus("자리를 확인하는 중이에요…");
  if (!judging.busy) sendJudge();
}

async function sendJudge() {
  const { body, key } = judging.next;
  judging.next = null;
  judging.sentKey = key;
  judging.busy = true;
  try {
    const r = await fetch("/judge", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const data = await r.json().catch(() => null);
    // 기다리는 동안 냉장고를 치웠거나 방에 오류가 생겼으면 이 답은 버린다
    if (judging.sentKey !== key) {
      judging.busy = false;
      if (judging.next) sendJudge();
      return;
    }
    if (r.ok) {
      judging.verdict = data;
      // allowsContentScaling=0 — 실제 크기를 대 보는 것이라 Quick Look 에서 손가락으로 크기를 못 바꾸게
      judging.arHref = `/ar.usdz?req=${base64url(JSON.stringify(body))}#allowsContentScaling=0`;
      // 판정기가 실제로 쓴 크기(도면과 제품 페이지 중 큰 값)로 냉장고를 다시 그린다
      const sized = fridge && sizeFromVerdict(fridge.box, data);
      if (sized) {
        fridge.box = sized;
        syncFridge();
      }
      showJudgeStatus("");
    } else if (r.status === 400) {
      judging.verdict = null;
      showJudgeStatus(`이 입력으로는 판정할 수 없어요 — ${data?.detail ?? r.status}`, "fail");
    } else {
      throw new Error(`${r.status}`);
    }
  } catch (e) {
    judging.verdict = null;
    // 개발할 때 쓰는 안내는 콘솔에 — 화면에는 다시 해 볼 수 있다는 것만
    console.info(`판정 서버에 닿지 않습니다 (${e.message}). 저장소 루트에서 uvicorn arfit.api:app 을 띄우고 /web/room.html 로 여세요.`);
    showJudgeStatus("서버에 연결하지 못했어요. 잠시 뒤 다시 해 주세요.", "fail", true);
  }
  judging.busy = false;
  if (judging.next) return sendJudge();
  if (judging.verdict) renderResult(judging.verdict, { overall: $("overall"), checks: $("checks"), notes: $("notes") });
  else for (const id of ["overall", "checks", "notes"]) $(id).replaceChildren();
  // 판정기 안내 중 사용자에게 쓸모 있는 것(도면과 제품 페이지 크기 차이 등)만 밖에. 오차·추정값 같은 개발용 줄은 "판정기 원문" 안에
  $("plain-notes").replaceChildren(...(judging.verdict?.meta?.notes ?? []).map((t) => html("li", { className: "important", textContent: `ⓘ ${plain(t)}` })));
  $("overall").hidden = !judging.verdict;
  showArLink(judging.verdict ? judging.arHref : null);
  renderFriendly();
  drawPlan();
}

// 판정 입력(JSON, 한글 포함) → 주소에 넣을 수 있는 base64url
function base64url(text) {
  let bin = "";
  for (const b of new TextEncoder().encode(text)) bin += String.fromCharCode(b);
  return btoa(bin).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

// 아이폰 Safari 는 rel="ar" 링크를 AR Quick Look 으로 연다. 다른 기기에서는 USDZ 파일을 내려받는다
const AR_QUICK_LOOK = document.createElement("a").relList.supports?.("ar") ?? false;

// 아이폰 홈 화면 앱(PWA)으로 열었는지 — 이때는 AR Quick Look 이 안 열릴 수 있어 Safari 로 여는 길을 함께 보인다
const IOS_STANDALONE = window.navigator.standalone === true;
let arCopyHref = "";
$("ar-copy")?.addEventListener("click", async () => {
  const url = new URL(arCopyHref, location.href).href;
  try {
    await navigator.clipboard.writeText(url);
    $("ar-copy").textContent = "복사했어요";
  } catch {
    window.prompt("이 주소를 복사해 Safari 에 붙여 넣어 주세요", url);
  }
});

function showArLink(href) {
  const a = $("ar-link");
  arCopyHref = href || "";
  if ($("ar-standalone")) $("ar-standalone").hidden = !(href && IOS_STANDALONE);
  a.hidden = !href;
  $("sheet-open").hidden = !judging.verdict;
  $("ar-more").hidden = !href;
  if (!href) return a.removeAttribute("href");
  a.href = href;
  $("ar-note").replaceChildren(...arNotes(judging.verdict).map((t) => Object.assign(document.createElement("li"), { textContent: t })));
  $("ar-label").textContent = AR_QUICK_LOOK ? "내 자리에 AR 로 놓아 보기" : "AR 로 놓아 보기 (아이폰)";
  if (AR_QUICK_LOOK) a.removeAttribute("download");
  else a.download = "arfit.usdz";
}

function showJudgeStatus(text, level = "", retry = false) {
  $("judge-status").textContent = text;
  $("judge-status").className = `hint ${level}`;
  judging.problem = level === "fail" ? { text, retry } : null;
  if (level !== "fail") updateLiveChip();
  if (level === "fail") {
    $("overall").hidden = true;
    showArLink(null);
    for (const id of ["checks", "notes", "plain-notes"]) $(id).replaceChildren();
    judging.verdict = null;
    renderFriendly();
  }
}

// ── 냉장고 배치 ──
function setFridge(p) {
  fridge.p = p;
  syncFridge();
  refresh();
}

function catalogNote() {
  if (catalog.loading) return catalog.slow ? "서버를 깨우는 중이에요. 처음 열면 조금 걸릴 수 있어요…" : "모델 목록을 불러오는 중이에요…";
  if (catalog.fromDb) return `등록된 모델 ${catalog.items.length}개 중에서 찾아요.`;
  return catalog.problem || "서버에 연결하지 못해 샘플 두 개만 고를 수 있어요.";
}

function syncFridge() {
  $("fridge-pos").hidden = !fridge;
  // $("product").value = fridge?.id ?? "";
  $("search-open-text").textContent = fridge ? fridge.box.model || fridge.id : "모델명을 검색해 주세요";
  $("search-open").classList.toggle("filled", !!fridge);
  renderProductCard();
  if (!fridge) return;
  const { p } = fridge;
  $("fridge-pos").textContent = `냉장고 위치  x ${Math.round(p.x)}, y ${Math.round(p.y)} (mm)`;
}

// ── 제품 목록 — 판정 서버의 제품 DB(GET /products). 서버가 없으면(http.server) 샘플 파일 두 개 ──
const catalog = { fromDb: false, items: [], problem: "", loading: true, slow: false };
let catalogReady = Promise.resolve();

async function loadCatalog() {
  Object.assign(catalog, { problem: "", loading: true, slow: false });
  $("catalog-retry").hidden = true;
  $("catalog-note").textContent = catalogNote();
  // 쉬고 있던 서버는 첫 응답이 늦다 — 몇 초 넘으면 기다리는 까닭을 알린다
  const slow = setTimeout(() => {
    catalog.slow = true;
    if (catalog.loading) $("catalog-note").textContent = catalogNote();
  }, 4000);
  try {
    const r = await fetch("/products");
    // 판정 서버 없이 정적 서버로 연 경우(404·405·501)와 서버가 있는데 탈이 난 경우를 나눠 알린다
    if (!r.ok) throw Object.assign(new Error(`${r.status}`), { noServer: [404, 405, 501].includes(r.status) });
    // 제조사 이름순, 제조사가 비어 있는 것은 맨 뒤
    catalog.items = (await r.json()).sort((a, b) =>
      (!a.maker - !b.maker) || a.maker.localeCompare(b.maker, "ko") || a.model.localeCompare(b.model));
    catalog.fromDb = true;
  } catch (e) {
    catalog.items = SAMPLE_PRODUCTS.map((file) => ({ id: file.replace(/^product_|\.json$/g, ""), model: "", maker: "샘플", human_checked: false }));
    catalog.fromDb = false;
    if (e.noServer === false) catalog.problem = `모델 목록을 받지 못했어요 (${e.message}). 우선 샘플 두 개로 골라요.`;
  }
  clearTimeout(slow);
  catalog.loading = false;
  $("catalog-retry").hidden = catalog.fromDb;
  $("quick-list").removeAttribute("aria-busy");
  if (!$("search-panel").hidden) renderModelResults();
  // const select = $("product");
  // select.replaceChildren(Object.assign(document.createElement("option"), { value: "", textContent: "놓지 않음" }));
  // // 제조사별로 묶는다. 사람 확인 전인 제품은 이름 뒤에 표시
  // const groups = new Map();
  // for (const it of catalog.items) {
  //   if (!groups.has(it.maker)) groups.set(it.maker, Object.assign(document.createElement("optgroup"), { label: it.maker || "제조사 모름" }));
  //   const label = (it.model || it.id) + (catalog.fromDb && !it.human_checked ? " · 확인 전" : "");
  //   groups.get(it.maker).append(Object.assign(document.createElement("option"), { value: it.id, textContent: label }));
  // }
  // select.append(...groups.values());
  // select.disabled = false;
  renderQuickPicks();
  syncFridge();
}

// 처음 화면이 비어 보이지 않게 — 사람이 도면과 대조한 모델부터 넷을 바로 고를 수 있게 둔다
// 고른 모델은 먹색(결과 머리·평면도의 냉장고와 같은 색)
function renderQuickPicks() {
  const seen = new Set();
  const picks = [...catalog.items].sort((a, b) => b.human_checked - a.human_checked)
    .filter((it) => it.model && !seen.has(squash(it.model)) && seen.add(squash(it.model))).slice(0, 4);
  $("quick-list").replaceChildren(...picks.map((it) => {
    const picked = fridge && squash(fridge.box.model) === squash(it.model);
    const b = Object.assign(document.createElement("button"), { type: "button", className: `chip${picked ? " picked" : ""}` });
    b.setAttribute("aria-pressed", !!picked);
    b.append(Object.assign(document.createElement("b"), { textContent: it.model }),
      Object.assign(document.createElement("small"), { textContent: it.maker || "" }));
    b.addEventListener("click", () => pickModel(it));
    return b;
  }));
  // 고른 뒤에도 그대로 둔다 — 고른 모델이 먹색으로 바뀌고, 다른 모델로 바로 바꿀 수 있게
  $("quick").hidden = !catalog.fromDb || !picks.length;
}

async function fetchProduct(id) {
  const url = catalog.fromDb ? `/products/${encodeURIComponent(id)}` : `${PRODUCT_DIR}product_${id}.json`;
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status}`);
  return r.json();
}

// A 를 고르고 바로 B 를 고르면 A 의 응답이 늦게 와서 B 를 덮을 수 있다 — 마지막으로 고른 것만 받는다
let chooseSeq = 0;

async function chooseProduct(id, p = null) {
  const seq = ++chooseSeq;
  measured = null;
  if (!id) {
    fridge = null;
  } else {
    try {
      const raw = await fetchProduct(id);
      if (seq !== chooseSeq) return;
      const box = productBox(raw);
      // 스캔한 방이면 지금 냉장고가 있는 자리에 앞면을 맞춰 놓는다
      const atScan = p ? null : placeAtScan(state.scan?.fridge, box, state);
      fridge = { id, raw, box, checked: raw.provenance?.human_checked === true, p: p ?? atScan ?? initialPlacement(box, state, snap) };
      autoPlaced = atScan ? JSON.stringify(atScan) : null;
    } catch (e) {
      if (seq !== chooseSeq) return;
      fridge = null;
      syncFridge();
      refresh();
      showNotes([catalog.fromDb
        ? `'${id}' 모델을 받지 못했어요 (${e.message}). 화면을 새로 고친 뒤 다시 골라 주세요.`
        : `샘플 '${id}' 을 읽지 못했어요 (${e.message}).`], "fail");
      $("catalog-note").textContent = "모델을 불러오지 못했어요. 다시 골라 주세요.";
      return;
    }
  }
  syncFridge();
  refresh();
}

function buildFridgeControls() {
  // $("product").addEventListener("change", () => chooseProduct($("product").value));
}

const formatPlacement = () =>
  JSON.stringify(toPlacementJson(fridge.p, fridge.box)).replaceAll(",", ", ").replaceAll(":", ": ") + "\n";

// ── 저장·불러오기 ──
function saveFile(text, name) {
  const blob = new Blob([text], { type: "application/json" });
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: name });
  a.click();
  URL.revokeObjectURL(a.href);
}
const download = () => saveFile(formatRoomJson(toRoomJson(state)), fileName);
const downloadPlacement = () => saveFile(formatPlacement(), "placement.json");

function loadText(text, name, label = name) {
  try {
    const { state: next, notes } = fromRoomJson(JSON.parse(text));
    fileName = name;
    replaceState(next, notes);
    showNotes([`${josa(label, "을", "를")} 불러왔어요`], "info");
  } catch (e) {
    refresh();
    showNotes([`${josa(label, "을", "를")} 불러오지 못했어요 — ${e.message}`], "fail");
  }
}

// 새 가구를 둘 빈자리 — 왼쪽 위부터 100mm 간격으로 훑어 다른 가구와 안 겹치는 첫 자리, 없으면 왼쪽 위.
// 높이가 안 겹치는 가구(상부장과 바닥 가구)는 위아래로 겹쳐 놓을 수 있다
function freeSpot(item) {
  const { w, d } = item;
  const [lo, hi] = heightRange(item);
  const hits = (x, y) => state.obstacles.some((o) => {
    const [olo, ohi] = heightRange(o);
    return x < o.x + o.w && o.x < x + w && y < o.y + o.d && o.y < y + d && lo < ohi && olo < hi;
  });
  for (let y = 0; y + d <= state.depth; y += 100) {
    for (let x = 0; x + w <= state.width; x += 100) if (!hits(x, y)) return [x, y];
  }
  return [0, 0];
}

$("width").addEventListener("input", () => { state.width = num($("width")); refresh(); });
$("depth").addEventListener("input", () => { state.depth = num($("depth")); refresh(); });
$("ceiling").addEventListener("input", () => { state.ceiling = num($("ceiling")); refresh(); });
$("add-alcove").addEventListener("click", () => {
  const w = num($("new-alcove-w"));
  const d = num($("new-alcove-d"));
  if (!(w > 0)) return $("new-alcove-w").focus();
  if (!(d > 0)) return $("new-alcove-d").focus();
  // 스캔에서 냉장고가 장 안에 있었으면 그 뒤 벽, 스캔한 냉장고 자리에서 시작
  const f = state.scan?.fridge;
  const at = f?.in_alcove && !state.alcoves?.length ? scanAlcoveSpot(f) : null;
  (state.alcoves ??= []).push({ name: $("new-alcove-name").value.trim() || "냉장고장", side: at?.side ?? "위쪽",
    pos: at?.pos ?? snap(Math.max((state.width - w) / 2, 0)), width: w, depth: d, top: null });
  for (const id of ["new-alcove-name", "new-alcove-w", "new-alcove-d"]) $(id).value = "";
  buildAlcoves();
  refresh();
});
const ROUTE_FORM = {
  door: ["문 규격", "폭 (mm)", "높이 (mm, 선택)"],
  hall: ["복도 규격", "폭 (mm)", "높이 (mm, 선택)"],
  corner: ["꺾이는 길 규격", "들어오는 폭 (mm)", "나가는 폭 (mm)"],
};
let routeKind = "door";
for (const b of document.querySelectorAll("[data-route-kind]")) {
  b.addEventListener("click", () => {
    routeKind = b.dataset.routeKind;
    for (const other of document.querySelectorAll("[data-route-kind]")) other.setAttribute("aria-pressed", other === b);
    const [label, a, c] = ROUTE_FORM[routeKind];
    $("new-route-label").textContent = label;
    for (const [id, text] of [["new-route-a", a], ["new-route-b", c]]) {
      $(id).placeholder = text;
      $(id).setAttribute("aria-label", text);
    }
  });
}
$("add-route").addEventListener("click", () => {
  const a = num($("new-route-a"));
  const b = num($("new-route-b"));
  if (!(a > 0)) return $("new-route-a").focus();
  if (routeKind === "corner" && !(b > 0)) return $("new-route-b").focus();
  const name = $("new-route-name").value.trim() || ROUTE_KINDS[routeKind];
  (state.route ??= []).push(routeKind === "corner"
    ? { kind: "corner", name, width_in: a, width_out: b }
    : { kind: routeKind, name, width: a, height: b > 0 ? b : null });
  for (const id of ["new-route-name", "new-route-a", "new-route-b"]) $(id).value = "";
  buildRoute();
  refresh();
});
$("add").addEventListener("click", () => {
  const w = num($("new-w"));
  const d = num($("new-d"));
  if (!(w > 0)) return $("new-w").focus();
  if (!(d > 0)) return $("new-d").focus();
  const k = state.obstacles.length;
  const item = { name: $("new-name").value.trim() || "가구", w, d, bottom: null, height: null };
  [item.x, item.y] = freeSpot(item);
  state.obstacles.push(item);
  selected = k;
  for (const id of ["new-name", "new-w", "new-d"]) $(id).value = "";
  buildRows();
  refresh();
});
$("save").addEventListener("click", download);
$("save-placement").addEventListener("click", downloadPlacement);
$("open").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (file) loadText(await file.text(), file.name);
  e.target.value = "";
});
$("example").addEventListener("click", async () => {
  try {
    const r = await fetch(EXAMPLE);
    if (!r.ok) throw new Error(`${r.status}`);
    loadText(await r.text(), "room_kitchen.json", "예시 주방");
  } catch (e) {
    showNotes([`예시 주방을 불러오지 못했어요 (${e.message})`], "fail");
  }
});
$("reset").addEventListener("click", () => {
  if (state.obstacles.length && !confirm("입력한 방과 가구를 지우고 새로 시작할까요?")) return;
  fileName = "room.json";
  replaceState(newRoom());
});

// ── 스캔한 주방 (#59) — 아이폰 RoomPlan 파일 → POST /scan → 방. 주소·위치는 stripScan 이 이 기기에서 지운다 ──
// 스캔한 냉장고 자리에 자동으로 놓은 배치 — 사용자가 옮기기 전까지는 냉장고장을 고칠 때 따라 움직인다
let autoPlaced = null;
const BEHIND = { 아래쪽: "위쪽", 위쪽: "아래쪽", 왼쪽: "오른쪽", 오른쪽: "왼쪽" };

function scanAlcoveSpot(f) {
  const side = BEHIND[f.faces];
  if (!side) return null;
  const along = side === "위쪽" || side === "아래쪽" ? f.x : f.y;
  return { side, pos: snap(along - f.width / 2) };
}

function followScanSpot() {
  if (!fridge || !autoPlaced || autoPlaced !== JSON.stringify(fridge.p)) return;
  const p = placeAtScan(state.scan?.fridge, fridge.box, state);
  if (!p) return;
  autoPlaced = JSON.stringify(p);
  if (autoPlaced !== JSON.stringify(fridge.p)) {
    fridge.p = p;
    syncFridge();
  }
}

function renderScanCard() {
  const sc = state.scan;
  $("scan-card").hidden = !sc;
  const note = $("alcove-scan-note");
  note.hidden = !sc?.fridge?.in_alcove;
  if (!sc) return;
  const corners = state.outline?.length ?? 4;
  $("scan-status").textContent = "✓ 스캔한 방";
  $("scan-detail").textContent = `모서리 ${corners}개, 가구 ${state.obstacles.length}개, 문 ${sc.doors.length}개` +
    (sc.fridge && fridge ? ". 지금 냉장고가 있는 자리에 새 냉장고를 놓았어요" : "");
  $("scan-notes").replaceChildren(...sc.notes.map((t) => html("li", { textContent: `ⓘ ${t}` })));
  if (sc.fridge?.in_alcove) {
    note.textContent = state.alcoves?.length
      ? "스캔으로는 장 안쪽이 안 보여요. 목록의 '자세히'에 줄자로 잰 가로·깊이·위 장 아랫면 높이를 넣으면 냉장고가 장 안으로 따라 들어가요."
      : "스캔에서 냉장고가 벽 안쪽 칸(냉장고장)에 들어 있었어요. 스캔으로는 장 안쪽이 안 보여서, 줄자로 잰 가로·깊이를 넣고 '+ 추가'를 눌러 주세요.";
  }
}

// 스캔의 문 중 냉장고가 지나갈 문을 눌러 반입 경로에 넣는다
function buildScanDoors() {
  const box = $("scan-doors");
  const doors = (state.scan?.doors ?? []).filter((d) => !state.route.some((r) => r.name === `문 ${d.no}`));
  box.hidden = !doors.length;
  box.replaceChildren(...(doors.length ? [html("span", { className: "hint", textContent: "스캔한 문:" })] : []), ...doors.map((d) => {
    const b = Object.assign(document.createElement("button"), { type: "button", textContent: `+ 문 ${d.no} (${d.side} 벽, ${d.width}mm)` });
    b.title = "스캔의 문 폭은 문틀 안쪽 폭과 다를 수 있어요 — 줄자로 재서 고쳐 주세요";
    b.addEventListener("click", () => {
      state.route.push({ kind: "door", name: `문 ${d.no}`, width: d.width, height: d.height ?? null });
      buildRoute();
      refresh();
    });
    return b;
  }));
}

async function openScan(file) {
  $("scan-card").hidden = false;
  $("scan-status").textContent = `${file.name} 을 읽는 중…`;
  $("scan-detail").textContent = "";
  try {
    let raw;
    try {
      raw = JSON.parse(await file.text());
    } catch {
      throw new Error("JSON 파일이 아닙니다");
    }
    const shape = stripScan(raw);          // 여기서 주소·위치를 버린다 — 아래 fetch 에는 모양만 간다
    const r = await fetch("/scan", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(shape) });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(r.status === 404 || r.status === 405 ? "판정 서버(uvicorn)로 열어야 스캔을 바꿀 수 있습니다" : body.detail ?? `서버 응답 ${r.status}`);
    const { state: next, notes } = fromRoomJson(body.room);
    next.scan = { doors: body.hints?.doors ?? [], fridge: body.hints?.fridge ?? null, notes: [...(body.notes ?? []), ...notes] };
    fileName = "room.json";
    autoPlaced = null;
    replaceState(next);
    const p = fridge && placeAtScan(next.scan.fridge, fridge.box, state);
    if (p) {
      autoPlaced = JSON.stringify(p);
      setFridge(p);
    }
  } catch (e) {
    $("scan-status").textContent = `✕ 스캔 파일을 열지 못했습니다 — ${e.message}`;
  }
}

$("scan-file").addEventListener("change", (e) => {
  const file = e.target.files[0];
  if (file) openScan(file);
  e.target.value = "";
});
$("room-manual").addEventListener("click", () => {
  if (!state.scan && !state.outline) return;
  if (!confirm("스캔한 방을 지우고 직접 입력으로 새로 시작할까요?")) return;
  fileName = "room.json";
  autoPlaced = null;
  replaceState(newRoom());
});

// ── 흐름 — 모델부터(① 모델 → ② 자리 → ③ 결과) 또는 자리부터(① 자리 → ② 고르기 → ③ 결과) ──
const PATHS = { model: ["home", "place", "result"], spot: ["spot", "fit", "result"] };
const STEP_LABELS = { model: ["모델", "자리", "결과"], spot: ["자리", "고르기", "결과"] };
let path = "model";
let view = "home";
const PANELS = ["search-panel", "add-panel", "room-panel", "sheet-panel"];

function showView(name, nextPath = path) {
  path = nextPath;
  view = name;
  for (const s of document.querySelectorAll(".step")) s.hidden = s.dataset.view !== name;
  // 처음 화면은 어느 흐름에서도 첫 단계로 보인다
  const n = name === "home" ? 1 : PATHS[path].indexOf(name) + 1;
  [...$("stepbar").children].forEach((li, i) => {
    li.classList.toggle("done", i < n);
    li.classList.toggle("now", i === n - 1);
    li.firstElementChild.textContent = STEP_LABELS[path][i];
    if (i === n - 1) li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
  });
  $("step-count").textContent = `${n} / 3`;
  $("back").hidden = name === "home";
  // 평면도는 하나 — 자리 정하기와 결과 화면 사이를 옮겨 다닌다
  const slot = { result: "plan-slot-result", place: "plan-slot-place", spot: "plan-slot-spot" }[name];
  if (slot) $(slot).append($("plan"));
  drawPlan();
  window.scrollTo({ top: 0 });
}

function updateStepButtons() {
  $("to-place").disabled = !fridge;
  $("to-result").disabled = !(fridge && judging.verdict);
}

// 휴대폰의 뒤로 가기(버튼·화면 가장자리 쓸기)가 페이지를 떠나지 않고 앞 화면으로 가게 — 화면을 방문 기록에 쌓는다
function goView(name, nextPath = path) {
  if (name !== view) history.pushState({ view: name, path: nextPath }, "");
  showView(name, nextPath);
}
// 그 화면을 보여 줄 수 있는 상태인가 — 아니면 한 단계 앞으로
function reachable(name) {
  if (name === "result") return fridge && judging.verdict ? name : reachable("place");
  if (name === "place") return fridge ? name : "home";
  if (name === "fit") return fitting.status !== "idle" ? name : reachable("spot");
  if (name === "spot") return spot ? name : "home";
  return name;
}
history.replaceState({ view: "home", path: "model" }, "");
window.addEventListener("popstate", (e) => {
  closeItem();
  for (const id of PANELS) $(id).hidden = true;
  const want = ["home", "place", "result", "spot", "fit"].includes(e.state?.view) ? e.state.view : "home";
  const name = reachable(want);
  const nextPath = e.state?.path in PATHS ? e.state.path : "model";
  if (name !== view || nextPath !== path) showView(name, name === want ? nextPath : "model");
});
$("back").addEventListener("click", () => {
  if (view !== "home" && history.state?.view === view && !history.state.panel) return history.back();
  const i = PATHS[path].indexOf(view);
  showView(i > 0 ? reachable(PATHS[path][i - 1]) : "home");
});
$("to-place").addEventListener("click", () => {
  if (!fridge) return;
  goView("place", "model");
  $("room-error").hidden = true;
  openPanel("room-panel");
});
$("to-result").addEventListener("click", () => fridge && judging.verdict && goView("result"));
// 전체 화면 패널 — 열면 닫기 버튼으로, 닫으면 열었던 버튼으로 초점을 돌려준다 (키보드·화면 낭독기)
const openers = new Map();
// 손가락으로 닫았을 때는 초점 테두리가 엉뚱한 곳에 뜨지 않게, 키보드로 닫았을 때만 돌려준다
let byKeyboard = false;
document.addEventListener("keydown", () => { byKeyboard = true; }, true);
document.addEventListener("pointerdown", () => { byKeyboard = false; }, true);
function openPanel(id, focus) {
  openers.set(id, document.activeElement);
  // 패널도 방문 기록에 — 휴대폰 뒤로 가기가 단계를 건너뛰지 않고 패널만 닫는다
  if ($(id).hidden) history.pushState({ view, path, panel: id }, "");
  $(id).hidden = false;
  $(id).scrollTop = 0;
  (focus ?? $(id).querySelector(".icon-btn"))?.focus({ preventScroll: true });
}
function closePanel(id) {
  if ($(id).hidden) return;
  $(id).hidden = true;
  if (history.state?.panel === id) history.back();
  const back = openers.get(id);
  if (byKeyboard && back?.isConnected && !back.closest("[hidden]")) back.focus({ preventScroll: true });
  else document.activeElement?.blur?.();
}
function roomSizeProblem() {
  if (state.outline) return null;
  if (!(state.width > 0)) return [$("width"), "방의 가로를 mm 로 넣어 주세요."];
  if (!(state.depth > 0)) return [$("depth"), "방의 세로를 mm 로 넣어 주세요."];
  return null;
}
function showRoomError() {
  const bad = roomSizeProblem();
  $("room-error").hidden = !bad;
  $("room-error").textContent = bad?.[1] ?? "";
  return bad;
}
$("room-open").addEventListener("click", () => { $("room-error").hidden = true; openPanel("room-panel"); });
$("room-close").addEventListener("click", () => closePanel("room-panel"));
$("room-done").addEventListener("click", () => {
  const bad = showRoomError();
  if (bad) return bad[0].focus();
  closePanel("room-panel");
});
for (const id of ["width", "depth"]) $(id).addEventListener("input", () => !$("room-error").hidden && showRoomError());
$("room-scan").addEventListener("click", () => $("scan-file").click());
$("room-example").addEventListener("click", () => { $("room-error").hidden = true; $("example").click(); });
$("add-open").addEventListener("click", () => openPanel("add-panel"));
$("add-close").addEventListener("click", () => closePanel("add-panel"));
// Esc 는 맨 위에 떠 있는 것부터 닫는다
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  if (!$("item-panel").hidden) return closeItem();
  for (const id of PANELS) if (!$(id).hidden) return closePanel(id);
});
$("item-close").addEventListener("click", closeItem);
$("item-panel").addEventListener("click", (e) => {
  if (e.target === $("item-panel")) closeItem();
});
for (const tab of document.querySelectorAll("[data-tab]")) {
  tab.addEventListener("click", () => {
    for (const other of document.querySelectorAll("[data-tab]")) {
      const on = other === tab;
      other.setAttribute("aria-selected", on);
      $(other.dataset.tab).hidden = !on;
    }
  });
}

// ── ① 자리부터 찾기 — 자리 상자를 놓고(spot), 그 자리에 모든 모델을 놓아 본 목록(fit) ──
// spot = { p: 자리 상자의 배치(뒷면 왼쪽 모서리, SPOT_BOX 크기), alcove: 맞춘 냉장고장 번호 | null }
let spot = null;
const BACK_SNAP = 150;   // 뒷면이 벽에서 이만큼 안이면 벽에 붙인다

function spotFootprint() {
  const pair = spot.alcove != null ? validAlcoves(state)[spot.alcove] : null;
  if (pair) { const [x, y, w, d] = pair.rect; return [x, y, x + w, y + d]; }
  return footprint(spot.p, SPOT_BOX);
}
// 서버에 보낼 자리 — 뒷면 가운데와 방향
function spotPoint() {
  const pair = spot.alcove != null ? validAlcoves(state)[spot.alcove] : null;
  return pair ? alcoveSpot(pair) : backCenter(spot.p);
}
function snapBack(p) {
  const [x0, y0, x1, y1] = footprint(p, SPOT_BOX);
  const d = { 0: [0, y0 < BACK_SNAP ? -y0 : 0], 180: [0, state.depth - y1 < BACK_SNAP ? state.depth - y1 : 0],
    90: [state.width - x1 < BACK_SNAP ? state.width - x1 : 0, 0], 270: [x0 < BACK_SNAP ? -x0 : 0, 0] }[p.rotation];
  return { ...p, x: p.x + d[0], y: p.y + d[1] };
}
function ensureSpot() {
  if (spot) return;
  const p = placeAtScan(state.scan?.fridge, SPOT_BOX, state) ?? initialPlacement(SPOT_BOX, state, snap);
  spot = { p, alcove: null };
}
// 냉장고장에 맞춰 둔 자리를 끌기 시작하면 그 자리에서 자유로운 상자로 바꾼다
function detachSpot() {
  const c = spotPoint();
  const [bw, bd] = c.rotation % 180 === 0 ? [SPOT_BOX.w, SPOT_BOX.d] : [SPOT_BOX.d, SPOT_BOX.w];
  const x0 = { 0: c.x - bw / 2, 180: c.x - bw / 2, 90: c.x - bw, 270: c.x }[c.rotation];
  const y0 = { 0: c.y, 180: c.y - bd, 90: c.y - bd / 2, 270: c.y - bd / 2 }[c.rotation];
  spot = { p: { ...anchorAt(x0, y0, c.rotation, SPOT_BOX), rotation: c.rotation }, alcove: null };
}
function setSpot(p) {
  spot = { p, alcove: null };
  syncSpot();
  drawPlan();
}

// 자리 상자 — 점선 네모, 문 쪽은 굵은 선과 화살표
function drawSpot(svg, [x0, y0, x1, y1]) {
  const rot = spotPoint().rotation;
  const g = el("g", { class: "spot", tabindex: 0, role: "button", "aria-label": `냉장고 자리 — 끌거나 화살표 키로 옮겨요. 문은 ${FRONT[rot]}으로 열려요` });
  g.append(el("rect", { class: "spot-box", x: x0, y: y0, width: x1 - x0, height: y1 - y0, rx: 40 }));
  const [cx, cy] = [(x0 + x1) / 2, (y0 + y1) / 2];
  const front = { 0: [x0, y1, x1, y1], 180: [x0, y0, x1, y0], 90: [x0, y0, x0, y1], 270: [x1, y0, x1, y1] }[rot];
  g.append(el("line", { class: "spot-front", x1: front[0], y1: front[1], x2: front[2], y2: front[3] }));
  // 화살표 — 앞면 가운데에서 문이 열리는 쪽으로
  const [fx, fy] = [(front[0] + front[2]) / 2, (front[1] + front[3]) / 2];
  const turn = { 0: 0, 90: 90, 180: 180, 270: 270 }[rot];
  g.append(el("path", { class: "spot-arrow", d: "M-70 60 L0 190 L70 60 Z", transform: `translate(${fx} ${fy}) rotate(${turn})` }));
  g.append(el("text", { class: "spot-label", x: cx, y: cy + 30 }, "냉장고 자리"));
  svg.append(g);
}

function syncSpot(errors = check(state).errors) {
  if (!spot) return;
  // 방이 바뀌면 자리 상자를 방 안으로 다시 넣는다. 맞춰 둔 냉장고장이 없어졌으면 자유로운 상자로
  if (spot.alcove != null && !validAlcoves(state)[spot.alcove]) spot.alcove = null;
  if (state.width > 0 && state.depth > 0) spot.p = clampInRoom(spot.p, SPOT_BOX, state);
  const c = spotPoint();
  $("spot-pos").textContent = `자리 뒷면 가운데  x ${c.x}, y ${c.y} (mm) · 문은 ${FRONT[c.rotation]}`;
  $("spot-find").disabled = errors.length > 0;
  $("spot-problems").replaceChildren(...errors.map((t) => html("li", { className: "fail", textContent: `✕ ${t}` })));
  // 넣어 둔 냉장고장이 있으면 한 번에 맞추는 버튼
  const pairs = validAlcoves(state);
  $("spot-alcoves").replaceChildren(...pairs.map(({ alcove }, i) => {
    const b = html("button", { type: "button", className: "tool-btn", textContent: `${alcove.name || "냉장고장"}에 맞추기` });
    b.setAttribute("aria-pressed", spot.alcove === i);
    b.addEventListener("click", () => { spot.alcove = spot.alcove === i ? null : i; syncSpot(); drawPlan(); });
    return b;
  }));
}

$("spot-open").addEventListener("click", () => {
  ensureSpot();
  goView("spot", "spot");
  syncSpot();
  $("room-error").hidden = true;
  openPanel("room-panel");
});
$("spot-room").addEventListener("click", () => { $("room-error").hidden = true; openPanel("room-panel"); });
$("spot-add").addEventListener("click", () => openPanel("add-panel"));
$("spot-turn").addEventListener("click", () => {
  if (spot.alcove != null) detachSpot();
  const next = ROTATIONS[(ROTATIONS.indexOf(spot.p.rotation) + 1) % ROTATIONS.length];
  setSpot(snapBack(rotateTo(spot.p, next, SPOT_BOX, state)));
});
$("result-move").addEventListener("click", () => goView("place", "model"));

// 찾기 — 제품 하나에 0.3~0.5초쯤 걸려서 몇 개씩 나눠 묻고, 답이 오는 대로 목록을 채운다 (POST /fit 의 ids)
const FIT_BATCH = 4;
const fitting = { seq: 0, status: "idle", items: [], total: 0, done: 0, error: "", filter: "all", shown: new Set() };

async function runFit() {
  const seq = ++fitting.seq;
  Object.assign(fitting, { status: "loading", items: [], total: 0, done: 0, error: "", filter: "all", shown: new Set() });
  renderFit();
  const started = performance.now();
  try {
    if (catalog.loading) await catalogReady;
    if (seq !== fitting.seq) return;
    if (!catalog.fromDb) throw new Error("모델 목록을 받지 못해서 찾을 수 없어요. 잠시 뒤 다시 해 주세요.");
    // 샘플(s836·rm70f90)은 실제 판매 모델의 옛 값이라 빼고 묻는다 — 서버(/fit)도 뺀다 (#81 리뷰)
    const samples = new Set(SAMPLE_PRODUCTS.map((f) => f.replace(/^product_|\.json$/g, "")));
    const ids = uniqueModels(catalog.items).filter((it) => !samples.has(it.id)).map((it) => it.id);
    fitting.total = ids.length;
    renderFit();
    const room = toRoomJson(state);
    const at = spotPoint();
    for (let i = 0; i < ids.length; i += FIT_BATCH) {
      const r = await fetch("/fit", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ room, spot: at, ids: ids.slice(i, i + FIT_BATCH) }) });
      const data = await r.json().catch(() => null);
      if (seq !== fitting.seq) return;
      if (!r.ok) throw new Error(r.status === 400 || r.status === 422 ? `이 자리로는 찾을 수 없어요 — ${data?.detail ?? r.status}` : "서버에 연결하지 못했어요. 잠시 뒤 다시 해 주세요.");
      fitting.items.push(...data.products);
      fitting.done = Math.min(i + FIT_BATCH, ids.length);
      renderFit();
    }
    fitting.status = "ok";
    console.info(`자리부터 찾기: ${ids.length}개 모델, ${Math.round(performance.now() - started)}ms`);
  } catch (e) {
    if (seq !== fitting.seq) return;
    fitting.status = "error";
    fitting.error = e instanceof TypeError ? "서버에 연결하지 못했어요. 잠시 뒤 다시 해 주세요." : e.message;
  }
  renderFit();
}

function fitCard(p) {
  const meta = FIT_LEVELS.find((l) => l.level === p.level);
  const b = html("button", { type: "button", className: `fit-card ${p.level}${fitting.shown.has(p.id) ? "" : " new"}` });
  fitting.shown.add(p.id);
  const head = html("span", { className: "fit-head" });
  const name = html("span", { className: "fit-name" });
  name.append(html("small", { textContent: `${p.maker || "제조사 모름"}${p.human_checked ? "" : " · 확인 전"}` }), html("b", { textContent: p.model }));
  const badge = html("span", { className: "fit-badge" });
  const mark = html("i", { textContent: meta.mark });
  mark.setAttribute("aria-hidden", "true");
  badge.append(mark, meta.short);
  head.append(name, badge);
  // 결과 화면과 같은 말로 — 가장 나쁜 항목 한 문장
  const sentence = p.level === "pass" ? "이 자리에 들어가고 문도 끝까지 열려요"
    : conclusion({ overall: p.overall, checks: p.checks, meta: { model: p.model, achievable_angles: p.angles, measure_error: state.measureError } }).sentence;
  const s = p.size;
  const foot = html("span", { className: "fit-foot" });
  foot.append(html("span", { textContent: `${Math.round(s.width)} × ${s.height != null ? Math.round(s.height) : "?"} × ${Math.round(s.depth)}mm` }),
    html("span", { textContent: `${p.passed} / ${p.total} 항목 통과` }));
  // 냉장고장 자리면 앞면이 장 입구보다 얼마나 나오는지 — "통과"끼리도 줄 맞춤이 다르다 (#81 리뷰)
  const out = p.protrude_mm;
  const line = out == null ? "" : out > 10 ? `장 밖으로 약 ${Math.round(out / 10)}cm 나와요` : out >= -10 ? "장 입구와 줄이 맞아요" : `장 안으로 약 ${Math.round(-out / 10)}cm 들어가요`;
  const parts = [head, html("span", { className: "fit-reason", textContent: sentence })];
  if (line) parts.push(html("span", { className: `fit-protrude${out > 10 ? " out" : ""}`, textContent: line }));
  b.append(...parts, foot);
  b.setAttribute("aria-label", `${p.model}, ${meta.title}. ${sentence}${line ? `. ${line}` : ""}`);
  b.addEventListener("click", () => pickFit(p));
  return b;
}

function renderFit() {
  const f = fitting;
  const groups = groupFit(f.items);
  const loading = f.status === "loading";
  $("h-fit").textContent = loading ? "이 자리에 놓아 보는 중이에요" : "이 자리에 놓아 봤어요";
  $("fit-lead").textContent = loading
    ? (f.total ? `모델 ${f.total}개 중 ${f.done}개를 놓아 봤어요. 끝난 것부터 아래에 보여요.` : "모델 목록을 불러오는 중이에요…")
    : f.status === "ok" ? `등록된 모델 ${f.items.length}개를 이 자리에 하나씩 놓아 봤어요. 눌러서 자세한 결과를 보세요.` : "";
  const bar = $("fit-progress");
  bar.hidden = !loading;
  bar.setAttribute("aria-valuemax", f.total || 1);
  bar.setAttribute("aria-valuenow", f.done);
  bar.firstElementChild.style.width = `${f.total ? (f.done / f.total) * 100 : 0}%`;

  // 등급별 개수 — 누르면 그 등급만
  const filters = $("fit-filters");
  filters.hidden = !f.items.length;
  const chip = (key, label, n, level = "") => {
    const b = html("button", { type: "button", className: `fit-filter ${level}`, textContent: label });
    b.append(html("b", { textContent: n }));
    b.setAttribute("aria-pressed", f.filter === key);
    b.addEventListener("click", () => { f.filter = f.filter === key ? "all" : key; renderFit(); });
    return b;
  };
  filters.replaceChildren(chip("all", "전체", f.items.length), ...FIT_LEVELS.map((l) => chip(l.level, `${l.mark} ${l.short}`, groups[l.level].length, l.level)));

  const note = $("fit-note");
  note.hidden = true;
  if (f.status === "error") {
    note.hidden = false;
    note.className = "fit-note fail";
    const again = html("button", { type: "button", className: "chip-retry", textContent: "다시 시도" });
    again.addEventListener("click", runFit);
    note.replaceChildren(html("span", { textContent: `✕ ${f.error}` }), again);
  } else if (f.status === "ok" && !f.items.length) {
    note.hidden = false;
    note.className = "fit-note empty";
    note.replaceChildren(html("b", { textContent: "놓아 볼 모델이 없어요" }), html("span", { textContent: "등록된 냉장고가 아직 없어요." }));
  } else if (f.status === "ok" && !groups.pass.length) {
    note.hidden = false;
    note.className = "fit-note";
    note.replaceChildren(html("span", { textContent: groups.warn.length
      ? "이 자리에 바로 들어간다고 말할 수 있는 모델은 없어요. 확인이 필요한 모델부터 봐 주세요."
      : "이 자리에는 등록된 모델이 모두 어려워요. 자리를 옮기거나 앞의 가구를 옮겨 보세요." }));
  }

  const list = $("fit-list");
  const sections = FIT_LEVELS.filter((l) => (f.filter === "all" || f.filter === l.level) && groups[l.level].length).map((l) => {
    const sec = html("section", { className: `fit-group ${l.level}` });
    const h = html("h3");
    const mark = html("i", { className: "mark", textContent: l.mark });
    mark.setAttribute("aria-hidden", "true");
    h.append(mark, l.title, html("span", { textContent: `${groups[l.level].length}개` }));
    const ul = html("ul");
    ul.append(...groups[l.level].map((p) => { const li = html("li"); li.append(fitCard(p)); return li; }));
    sec.append(h, ul);
    return sec;
  });
  if (loading) {
    const sk = html("div", { className: "fit-skeletons" });
    sk.setAttribute("aria-hidden", "true");
    sk.append(html("span", { className: "fit-card skeleton" }), html("span", { className: "fit-card skeleton" }));
    sections.push(sk);
  }
  list.replaceChildren(...sections);
}

// 목록에서 고르면 그 모델을 그 자리에 놓고 결과 화면으로 — 판정은 여느 때처럼 /judge 가 한다
async function pickFit(p) {
  await chooseProduct(p.id, { ...p.placement });
  if (!fridge) return;
  $("model-search").value = fridge.box.model;
  goView("result", "spot");
}

$("spot-find").addEventListener("click", () => {
  if (check(state).errors.length) return;
  goView("fit", "spot");
  runFit();
});

// ── ① 모델 고르기 — 모델명으로 찾기, 제품 카드 ──
const squash = (t) => String(t ?? "").toLowerCase().replace(/[\s_-]/g, "");

function renderModelResults() {
  const q = squash($("model-search").value);
  const ul = $("model-results");
  ul.replaceChildren();
  if (catalog.loading) {
    ul.append(html("li", { className: "empty", textContent: "모델 목록을 불러오는 중이에요…" }));
    return;
  }
  
  // 같은 모델이 샘플(rm70f90)과 실제 판매 모델 목록(rm70f90m2d)에 둘 다 있으면, id 가 모델명인 쪽(실제 목록) 하나만
  const byModel = new Map();
  for (const it of catalog.items.filter((x) => squash(x.model || x.id).includes(q) || squash(x.id).includes(q))) {
    const key = squash(it.model || it.id);
    if (!byModel.has(key) || squash(it.id) === key) byModel.set(key, it);
  }
  const hits = [...byModel.values()];
  if (!hits.length) {
    const li = html("li", { className: "empty" });
    li.append(html("b", { textContent: `'${$("model-search").value.trim()}' 모델을 찾지 못했어요` }),
      html("span", { textContent: "모델명을 다시 확인해 주세요. 앞 글자 몇 개만 넣어도 찾아요." }));
    ul.append(li);
    return;
  }
  for (const it of hits) {
    const b = Object.assign(document.createElement("button"), { type: "button", className: "result" });
    b.append(Object.assign(document.createElement("b"), { textContent: it.model || it.id }),
      Object.assign(document.createElement("small"), { textContent: `${it.maker || "제조사 모름"}${catalog.fromDb && !it.human_checked ? " · 확인 전" : ""}` }));
    b.addEventListener("click", () => pickModel(it));
    const li = document.createElement("li");
    li.append(b);
    ul.append(li);
  }
}

function pickModel(it) {
  $("model-search").value = it.model || it.id;
  $("model-results").replaceChildren();
  closePanel("search-panel");
  chooseProduct(it.id);
}
$("search-open").addEventListener("click", () => {
  openPanel("search-panel", $("model-search"));
  // 이미 고른 모델이 적혀 있으면 통째로 잡아 둔다 — 바로 치면 새 검색이 되게
  $("model-search").select();
  renderModelResults();
});
$("search-close").addEventListener("click", () => closePanel("search-panel"));
$("catalog-retry").addEventListener("click", () => { catalogReady = loadCatalog(); });
$("model-search").addEventListener("input", renderModelResults);
$("model-search").addEventListener("keydown", (e) => {
  if (e.key !== "Enter") return;
  const first = $("model-results").querySelector("button.result");
  if (first) first.click();
});

function renderProductCard() {
  const card = $("product-card");
  if (catalog.items.length) renderQuickPicks();
  $("catalog-note").textContent = catalogNote();
  card.hidden = !fridge;
  updateStepButtons();
  if (!fridge) return card.replaceChildren();
  const { box, raw, checked } = fridge;
  const doors = raw?.doors?.length;
  const icon = el("svg", { viewBox: "0 0 24 32", class: "fridge-icon", "aria-hidden": "true" });
  icon.append(el("rect", { x: 2, y: 2, width: 20, height: 28, rx: 2 }), el("path", { d: "M12 2v28M2 13h20M9 7v3M15 7v3M9 17v4M15 17v4" }));
  const text = document.createElement("div");
  text.append(Object.assign(document.createElement("small"), { textContent: [box.maker || "제조사 모름", doors ? `${doors}도어` : ""].filter(Boolean).join(" · ") }),
    Object.assign(document.createElement("strong"), { textContent: box.model }),
    Object.assign(document.createElement("span"), { className: "dims", textContent: `폭 ${box.w} · 높이 ${box.height ?? "모름"} · 깊이 ${box.d}mm` }));
  const head = Object.assign(document.createElement("div"), { className: "product-head" });
  head.append(icon, text);
  const lines = [];
  if (raw?.provenance?.source) lines.push(["ok", "제조사 설치 도면에서 문·여유 공간을 읽었어요"]);
  if (Array.isArray(raw?.body?.page_size_mm)) lines.push(["ok", "도면과 제품 페이지 중 큰 값으로 판정해요"]);
  if (!checked) lines.push(["warn", "사람이 도면과 아직 대조하지 않은 제품이에요 — 치수가 틀릴 수 있어요"]);
  const ul = Object.assign(document.createElement("ul"), { className: "ticks" });
  ul.append(...lines.map(([cls, t]) => Object.assign(document.createElement("li"), { className: cls, textContent: t })));
  card.replaceChildren(head, ul);
}

// ── ③ 결과 — 결론 한 문장, 항목별 결과(쉬운 말), 이렇게 하면 돼요, 줄자로 여기만 ──
const HEAD_MARK = { pass: "✓", warn: "!", fail: "✕" };
// 마지막으로 줄자로 잰 것 { step, value, before, pending } — 다시 판정하면 결과 화면을 새로 그리므로 따로 기억해 둔다
let measured = null;

$("items-toggle").addEventListener("click", () => {
  const open = $("items").hidden;
  $("items").hidden = !open;
  $("items-toggle").setAttribute("aria-expanded", open);
  $("items-toggle").textContent = open ? "접기" : "자세히 보기";
});

// 결과 화면 맨 위 — 고른 냉장고를 제품 카드와 같은 말로
function renderResultHero(v) {
  const hero = $("result-hero");
  hero.hidden = !v || !fridge;
  if (hero.hidden) return;
  const { box, raw } = fridge;
  const doors = raw?.doors?.length;
  $("rh-kind").textContent = [box.maker || "제조사 모름", doors ? `${doors}도어` : ""].filter(Boolean).join(" · ");
  $("rh-model").textContent = box.model;
  $("rh-dims").textContent = `${box.w} × ${box.height ?? "?"} × ${box.d}mm`;
}

// 새 판정이 결과 화면에 처음 보일 때 한 번만: 문이 돌며 열리고 항목이 하나씩 (끄는 동안은 움직이지 않음)
let revealed = null;
const firstShow = (v) => v && !$("step-result").hidden && v !== revealed;

function renderFriendly() {
  const v = judging.verdict;
  renderResultHero(v);
  $("verdict-head").hidden = !v;
  $("measure").hidden = true;
  $("fixes").hidden = true;
  for (const id of ["items", "fix-list", "measure-list"]) $(id).replaceChildren();
  updateLiveChip();
  updateStepButtons();
  if (!v) return;
  const c = conclusion(v);
  $("verdict-head").className = `verdict-head ${c.level}`;
  $("verdict-mark").textContent = HEAD_MARK[c.level];
  // 큰 제목은 짧은 결론만("거의 맞아요"), 나머지는 아래 문장이 말한다
  $("verdict-label").textContent = c.label.split(" — ")[0];
  $("verdict-sentence").textContent = c.sentence;
  $("verdict-sub").textContent = c.sub;
  // 핵심 숫자 하나를 가장 크게 — "13°" (docs/11_브랜드.md)
  const fig = keyFigure(v);
  $("verdict-figure").hidden = !fig;
  $("verdict-figure-value").textContent = fig?.value ?? "";
  $("verdict-figure-caption").textContent = fig?.caption ?? "";

  // 문제부터 위로(실패 → 확인 → 통과). 문제가 있으면 통과한 것은 한 줄로 접는다 — 볼 것만 펼쳐 둔다
  const ORDER = { fail: 0, warn: 1, pass: 2 };
  const all = friendlyItems(v).sort((a, b) => ORDER[a.level] - ORDER[b.level]);
  const passed = all.filter((it) => it.level === "pass");
  const problems = all.filter((it) => it.level !== "pass");
  // 항목 수만큼의 눈금 — 나쁜 것부터, 색과 길이로 (글자로도 "N / M 항목 통과")
  const ticks = html("span", { className: "score-ticks" });
  ticks.setAttribute("aria-hidden", "true");
  ticks.append(...all.map((it) => html("i", { className: it.level })));
  $("verdict-score").replaceChildren(html("strong", { textContent: passed.length }), html("span", { textContent: `/ ${all.length} 항목 통과` }), ticks);
  const itemLi = (it) => {
    const li = Object.assign(document.createElement("li"), { className: `item ${it.level}` });
    const d = document.createElement("details");
    const s = document.createElement("summary");
    s.append(Object.assign(document.createElement("span"), { textContent: it.label }),
      Object.assign(document.createElement("span"), { className: "short", textContent: `${HEAD_MARK[it.level] === "!" ? "△" : HEAD_MARK[it.level]} ${it.short}` }));
    d.append(s, Object.assign(document.createElement("p"), { textContent: it.detail }));
    li.append(d);
    return li;
  };
  const rows = problems.map(itemLi);
  if (problems.length && passed.length > 1) {
    const li = Object.assign(document.createElement("li"), { className: "item pass group" });
    const d = document.createElement("details");
    const s = document.createElement("summary");
    s.append(Object.assign(document.createElement("span"), { textContent: "나머지 항목" }),
      Object.assign(document.createElement("span"), { className: "short", textContent: `✓ ${passed.length}개 모두 통과` }));
    const inner = Object.assign(document.createElement("ul"), { className: "items inner" });
    inner.append(...passed.map(itemLi));
    d.append(s, inner);
    li.append(d);
    rows.push(li);
  } else rows.push(...passed.map(itemLi));
  rows.forEach((li, i) => li.style.setProperty("--i", i));
  $("items").classList.toggle("reveal", firstShow(v));
  $("items").replaceChildren(...rows);

  const fixList = fixes(v);
  $("fixes").hidden = !fixList.length;
  $("fix-list").replaceChildren(...fixList.map((t) => Object.assign(document.createElement("li"), { textContent: t })));

  const steps = tapeSteps(v, state, validAlcoves(state));
  $("measure").hidden = !steps.length;
  $("h-measure").textContent = steps.length > 1 ? `줄자로 ${steps.length}곳만 재 주세요` : "줄자로 여기만 재 주세요";
  $("measure-list").replaceChildren(...steps.map(tapeStep));
  if (measured) measured.pending = false;
  showMeasured();
}

// ── ④ 줄자 안내 — 잴 곳마다 한 단계: 무엇을, 어디서 어디까지, 지금 넣은 값과 기준, 잰 값 (web/tape-guide.js) ──
const nf = (v) => Math.round(v).toLocaleString("ko-KR");

// 줄자로 재 본 결과 — 다시 판정한 그 항목이 어떻게 됐는지, 전체 결과가 바뀌었는지
function showMeasured() {
  const out = $("measure-result");
  out.hidden = !measured || !judging.verdict;
  if (out.hidden) return;
  if (measured.pending) {
    out.className = "tape-result busy";
    out.replaceChildren(html("span", { className: "spinner" }), html("span", { textContent: "잰 값으로 다시 재 보는 중이에요…" }));
    return;
  }
  const { step, value, before } = measured;
  const r = tapeOutcome(step, judging.verdict);
  const now = conclusion(judging.verdict).label.split(" — ")[0];
  out.className = `tape-result ${r.level}`;
  const mark = html("span", { className: "mark", textContent: r.mark });
  mark.setAttribute("aria-hidden", "true");
  const text = html("span", { className: "tape-result-text" });
  text.append(html("small", { textContent: "줄자로 재 보니" }), html("b", { textContent: r.text }),
    html("span", { textContent: `${step.what} ${nf(value)}mm` + (before !== now ? ` · 전체 결과가 "${before}"에서 "${now}"로 바뀌었어요` : ` · 전체 결과는 "${now}" 그대로예요`) }));
  out.replaceChildren(mark, text);
}

// 어디를 재는지 그림 — 치수선(양 끝 눈금)으로 줄자가 놓이는 자리를 보여 준다
function tapePic(kind) {
  const svg = el("svg", { viewBox: "0 0 120 84", class: "tape-pic", "aria-hidden": "true" });
  const dim = (x1, y1, x2, y2) => {
    const g = el("g", { class: "tp-dim" });
    const v = x1 === x2;
    g.append(el("line", { x1, y1, x2, y2 }),
      el("line", v ? { x1: x1 - 6, y1, x2: x1 + 6, y2: y1 } : { x1, y1: y1 - 6, x2: x1, y2: y1 + 6 }),
      el("line", v ? { x1: x2 - 6, y1: y2, x2: x2 + 6, y2 } : { x1: x2, y1: y2 - 6, x2, y2: y2 + 6 }));
    // 줄자 눈금
    const n = Math.floor((v ? y2 - y1 : x2 - x1) / 8);
    for (let i = 1; i < n; i++) g.append(el("line", v ? { class: "tk", x1, y1: y1 + i * 8, x2: x1 + 3.5, y2: y1 + i * 8 } : { class: "tk", x1: x1 + i * 8, y1, x2: x1 + i * 8, y2: y1 - 3.5 }));
    return g;
  };
  if (kind === "top") {
    svg.append(el("line", { class: "tp-line", x1: 8, y1: 77, x2: 112, y2: 77 }), el("rect", { class: "tp-solid", x: 16, y: 5, width: 62, height: 13, rx: 2 }),
      el("rect", { class: "tp-fridge", x: 26, y: 23, width: 36, height: 54, rx: 3 }), dim(92, 18, 92, 77));
  } else if (kind === "width") {
    svg.append(el("path", { class: "tp-wall", d: "M20 78V10h80v68" }), el("rect", { class: "tp-fridge", x: 36, y: 16, width: 48, height: 40, rx: 3 }), dim(23, 68, 97, 68));
  } else if (kind === "door") {
    svg.append(el("line", { class: "tp-line", x1: 8, y1: 77, x2: 112, y2: 77 }), el("path", { class: "tp-wall", d: "M32 77V10h56v67" }), dim(35, 44, 85, 44));
  } else {
    svg.append(el("rect", { class: "tp-fridge", x: 12, y: 18, width: 42, height: 48, rx: 3 }), el("rect", { class: "tp-solid", x: 82, y: 26, width: 28, height: 32, rx: 2 }), dim(54, 42, 82, 42));
  }
  return svg;
}

// 냉장고장 폭의 기준 — 폭을 바꿔 가며 판정기에 물어 "이 폭부터 통과"를 찾는다 (1mm 단위, 예닐곱 번). 못 찾으면 null
const probeCache = new Map();
function probeWidth(s) {
  const key = `${judging.sentKey}|${s.key}`;
  if (!probeCache.has(key)) probeCache.set(key, (async () => {
    const passes = async (w) => {
      const trial = structuredClone(state);
      const done = applyTape(s, w, trial, (a) => alcoveRect(a, trial.width, trial.depth));
      const [dx, dy] = done?.shift ?? [0, 0];
      const body = { product: fridge.id, room: toRoomJson(trial), placement: { x: fridge.p.x + dx, y: fridge.p.y + dy, rotation: fridge.p.rotation } };
      const r = await fetch("/judge", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (!r.ok) throw new Error(`${r.status}`);
      return tapeOutcome(s, await r.json()).level === "pass";
    };
    let { lo, hi } = s.probe;
    if (!(await passes(hi))) return null;
    while (hi - lo > 1) {
      const mid = Math.floor((lo + hi) / 2);
      if (await passes(mid)) hi = mid;
      else lo = mid;
    }
    return hi;
  })().catch(() => null));
  return probeCache.get(key);
}

function tapeStep(s, i) {
  const li = html("li", { className: "tape-step" });
  const head = html("div", { className: "tape-head" });
  const title = html("div");
  title.append(html("b", { textContent: s.what }), html("p", { textContent: s.where }));
  head.append(html("span", { className: "tape-no", textContent: i + 1 }), title);
  const body = html("div", { className: "tape-body" });
  body.append(tapePic(s.pic));
  li.append(head, body);
  if (!s.input) {
    const go = html("button", { type: "button", className: "tape-go", textContent: s.pic === "door" ? "들어오는 길 고치기 ›" : "자리 정하기에서 고치기 ›" });
    go.addEventListener("click", () => {
      goView("place", "model");
      if (s.pic === "door") { openPanel("add-panel"); $("tab-btn-route").click(); }
    });
    body.append(go);
    return li;
  }
  const facts = html("dl", { className: "tape-facts" });
  const fact = (cls, dt, dd) => { const d = html("div", { className: cls }); d.append(html("dt", { textContent: dt }), html("dd", { textContent: dd })); return d; };
  facts.append(fact("", "지금 넣은 값", s.assumed != null ? `${nf(s.assumed)}mm` : "없음"), fact("pass", "✓", s.passText));
  if (s.failText) facts.append(fact("fail", "✕", s.failText));
  body.append(facts);
  if (s.probe && fridge) {
    const line = facts.querySelector(".pass");
    line.classList.add("busy");
    probeWidth(s).then((at) => {
      line.classList.remove("busy");
      if (at == null) {
        line.className = "";
        line.replaceChildren(html("dt", { textContent: "기준" }), html("dd", { textContent: "폭만으로는 정해지지 않아요. 재서 넣으면 다시 재 봐요" }));
        return;
      }
      s.passAt = at;
      line.lastElementChild.textContent = `${nf(at)}mm 이상이면 들어가요`;
    });
  }
  const why = html("details", { className: "tape-why" });
  why.append(html("summary", { textContent: "이 숫자는 어떻게 나왔나요" }), html("p", { textContent: s.why }));
  const row = html("div", { className: "tape-input" });
  const field = html("label", { className: "tape-field" });
  const input = html("input", { type: "number", inputMode: "numeric", step: 1, min: 1, placeholder: "잰 값" });
  input.setAttribute("aria-label", `${s.what} 잰 값 (mm)`);
  field.append(input, html("span", { textContent: "mm" }));
  const go = html("button", { type: "button", className: "primary", textContent: "다시 재 보기" });
  const msg = html("p", { className: "tape-msg" });
  msg.setAttribute("role", "status");
  // 치는 동안 기준과 견줘 본다 — 판정은 "다시 재 보기"를 눌러야 판정기가 한다
  input.addEventListener("input", () => {
    const v = Number(input.value);
    if (!(v > 0)) return Object.assign(msg, { className: "tape-msg", textContent: "" });
    const level = v >= s.passAt ? "pass" : v < s.failBelow && s.failText ? "fail" : "warn";
    msg.className = `tape-msg ${level}`;
    if (!Number.isFinite(s.passAt)) return Object.assign(msg, { className: "tape-msg", textContent: "" });
    msg.textContent = v >= s.passAt ? `기준보다 ${nf(v - s.passAt)}mm 여유가 있어요` : `기준까지 ${nf(s.passAt - v)}mm 모자라요`;
  });
  const submit = () => {
    const value = Number(input.value);
    if (!(value > 0)) {
      Object.assign(msg, { className: "tape-msg fail", textContent: "잰 값을 mm 로 넣어 주세요" });
      return input.focus();
    }
    const before = conclusion(judging.verdict).label.split(" — ")[0];
    const done = applyTape(s, value, state, (a) => alcoveRect(a, state.width, state.depth));
    if (!done) return Object.assign(msg, { className: "tape-msg fail", textContent: "방 입력에서 이 항목을 찾지 못했어요. 자리 정하기에서 고쳐 주세요" });
    if (done.shift && fridge) fridge.p = { ...fridge.p, x: fridge.p.x + done.shift[0], y: fridge.p.y + done.shift[1] };
    measured = { step: s, value, before, pending: true };
    showMeasured();
    syncForm();
    buildRows();
    buildAlcoves();
    buildRoute();
    syncFridge();
    refresh();
    // 같은 값을 또 넣으면 다시 묻지 않는다 — 그때는 지금 결과로 바로 답한다
    if (!judging.busy) renderFriendly();
    $("measure-result").scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };
  go.addEventListener("click", submit);
  input.addEventListener("keydown", (e) => e.key === "Enter" && submit());
  row.append(field, go);
  li.append(why, row, msg);
  return li;
}

// ── ② 설치 점검표 — 결과 한 장을 PNG 로 만들어 미리 보고, 보내거나(공유) 저장한다 (web/checklist.js) ──
const sheet = { seq: 0, file: null, url: null, data: null };

async function openSheet() {
  const v = judging.verdict;
  if (!v || !fridge) return;
  const seq = ++sheet.seq;
  openPanel("sheet-panel");
  if (sheet.url) URL.revokeObjectURL(sheet.url);
  Object.assign(sheet, { file: null, url: null });
  $("sheet-img").hidden = true;
  $("sheet-msg").textContent = "";
  $("sheet-status").hidden = false;
  $("sheet-status").className = "sheet-status busy";
  $("sheet-status").textContent = "점검표를 만드는 중이에요…";
  for (const id of ["sheet-share", "sheet-save"]) $(id).disabled = true;
  try {
    sheet.data = checklistData({ verdict: v, box: fridge.box, doors: fridge.raw?.doors?.length, state, steps: tapeSteps(v, state, validAlcoves(state)) });
    const { blob, name } = await drawChecklist(sheet.data);
    if (seq !== sheet.seq) return;
    sheet.file = new File([blob], name, { type: "image/png" });
    sheet.url = URL.createObjectURL(blob);
    const img = $("sheet-img");
    img.src = sheet.url;
    img.alt = `${sheet.data.product.model} 설치 점검표 — ${sheet.data.verdict.label}. ${sheet.data.verdict.sentence}`;
    img.hidden = false;
    $("sheet-status").hidden = true;
    // 파일을 공유할 수 있는 기기(휴대폰)면 '보내기'가 먼저, 아니면 저장만
    const canShare = !!navigator.canShare?.({ files: [sheet.file] });
    $("sheet-share").hidden = !canShare;
    $("sheet-save").className = canShare ? "big ghost" : "big primary";
    for (const id of ["sheet-share", "sheet-save"]) $(id).disabled = false;
  } catch (e) {
    if (seq !== sheet.seq) return;
    console.info(`점검표를 만들지 못했습니다 (${e.message})`);
    $("sheet-status").className = "sheet-status fail";
    $("sheet-status").replaceChildren("✕ 점검표를 만들지 못했어요. ");
    const again = html("button", { type: "button", className: "chip-retry", textContent: "다시 시도" });
    again.addEventListener("click", () => { closePanel("sheet-panel"); openSheet(); });
    $("sheet-status").append(again);
  }
}

function saveSheet() {
  if (!sheet.file) return;
  const a = html("a", { href: sheet.url, download: sheet.file.name });
  a.click();
  $("sheet-msg").textContent = `'${sheet.file.name}' 으로 저장했어요.`;
}

async function shareSheet() {
  if (!sheet.file) return;
  try {
    await navigator.share({ files: [sheet.file], title: "재봄 설치 점검표", text: `${sheet.data.product.model} — ${sheet.data.verdict.label}` });
  } catch (e) {
    if (e.name === "AbortError") return;       // 보내기 창을 그냥 닫음
    $("sheet-msg").textContent = "보내기 창을 열지 못해서 이미지로 저장했어요.";
    saveSheet();
  }
}
$("sheet-open").addEventListener("click", openSheet);
$("sheet-close").addEventListener("click", () => closePanel("sheet-panel"));
$("sheet-save").addEventListener("click", saveSheet);
$("sheet-share").addEventListener("click", shareSheet);

// ② 자리 정하기 화면의 작은 판정 표시 — 끄는 대로 바뀐다
function updateLiveChip() {
  const chip = $("live-chip");
  const v = judging.verdict;
  chip.hidden = !fridge;
  if (chip.hidden) return;
  // 판정을 못 받았으면 까닭을, 기다리는 중이면 기다린다고 — "다음"이 왜 안 눌리는지 보이게
  if (!v) {
    const p = judging.problem;
    chip.className = `live-chip ${p ? "fail" : "busy"}`;
    chip.textContent = p ? `✕ ${p.text}` : "자리를 확인하는 중이에요…";
    if (p?.retry) {
      const again = html("button", { type: "button", className: "chip-retry", textContent: "다시 시도" });
      again.addEventListener("click", retryJudge);
      chip.append(" ", again);
    }
    return;
  }
  const c = conclusion(v);
  chip.className = `live-chip ${c.level}`;
  chip.textContent = `${HEAD_MARK[c.level]} 지금 자리: ${c.label}`;
}

function retryJudge() {
  Object.assign(judging, { sentKey: null, problem: null });
  refresh();
}

// 평면도에 문이 닿는 곳 — 빨간 점과 말풍선 "54°에서 닿음"
function drawContacts(svg, v) {
  for (const c of v.checks ?? []) {
    const pt = c.contact?.point;
    if (!pt) continue;
    const [x, y] = pt;
    const g = el("g", { class: "contact" });
    const label = `${c.contact.angle}°에서 닿음`;
    // 말풍선 글자도 화면에서 11px 쯤 — 평면도 밖으로 나가면 반대쪽에 둔다
    const k = Math.max(1, clamp(planU * 11, 70, 125) / 70);
    const w = (label.length * 62 + 70) * k, h = 120 * k;
    // 문 옆의 각도 글자(✕ 38°)를 가리지 않게 점에서 조금 떨어뜨린다
    const bx = x + 110 * k + w > planBox[2] ? x - 110 * k - w : x + 110 * k;
    const by = y - 190 * k < planBox[1] ? y + 70 * k : y - 190 * k;
    g.append(el("circle", { cx: x, cy: y, r: 45 * Math.sqrt(k) }), el("rect", { class: "bubble", x: bx, y: by, width: w, height: h, rx: h / 2 }),
      el("text", { x: bx + w / 2, y: by + h * 0.68, style: `font-size: ${70 * k}px` }, label));
    svg.append(g);
  }
}

// 저장해 둔 냉장고는 첫 refresh() 전에 읽어 둔다 — refresh 가 "냉장고 없음"으로 덮어쓰기 때문
const placementDraft = loadPlacementDraft();

buildMethods();
buildFridgeControls();
enableDrag();
syncForm();
buildRows();
buildAlcoves();
buildRoute();
refresh();

// 제품 목록을 받은 뒤, 저장해 둔 냉장고가 있으면 다시 놓는다.
// 예전 임시 저장은 { file: "product_s836.json" } 모양이라 id 로 바꿔 읽는다
showView("home");
catalogReady = loadCatalog();
catalogReady.then(async () => {
  const id = placementDraft?.id ?? placementDraft?.file?.replace(/^product_|\.json$/g, "");
  if (!id || !catalog.items.some((it) => it.id === id)) return;
  try {
    const { x, y, rotation } = fromPlacementJson(placementDraft);
    await chooseProduct(id, { x, y, rotation });
    // 하던 것이 있으면 자리 정하기부터 — 모델 검색 칸에도 그 모델을
    if (fridge) {
      $("model-search").value = fridge.box.model;
      goView("place", "model");
    }
  } catch {}
});
