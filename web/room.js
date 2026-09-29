// 방 입력 화면 — 사각형 방과 가구를 입력해 room.json 을 저장·불러온다.
// 데이터 변환·검사는 room-data.js, 여기는 화면만.

import { METHODS, newRoom, toRoomJson, formatRoomJson, fromRoomJson, check, heightRange } from "./room-data.js";

const NS = "http://www.w3.org/2000/svg";
const SNAP = 10;
const DRAFT_KEY = "arfit.room.draft";
const EXAMPLE = "../examples/samples/room_kitchen.json";

const $ = (id) => document.getElementById(id);
let state = loadDraft() ?? newRoom();
let selected = -1;
let fileName = "room.json";

function el(tag, attrs = {}, text) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}

// 입력칸 값 → 숫자 (비었으면 null)
const num = (input) => (input.value.trim() === "" ? null : Number(input.value));
const snap = (v) => Math.round(v / SNAP) * SNAP;

// ── 저장해 둔 입력 (브라우저를 닫아도 이어서 하도록, 안 되면 그냥 새로 시작) ──
function loadDraft() {
  try {
    const raw = localStorage.getItem(DRAFT_KEY);
    return raw ? fromRoomJson(JSON.parse(raw)).state : null;
  } catch {
    return null;
  }
}
function saveDraft() {
  try {
    localStorage.setItem(DRAFT_KEY, JSON.stringify(toRoomJson(state)));
  } catch {}
}

// ── 평면도 ──
function drawPlan() {
  const svg = $("plan");
  const pad = 150;
  const xs = [0, state.width || 1, ...state.obstacles.flatMap((o) => [o.x, o.x + o.w])].filter(Number.isFinite);
  const ys = [0, state.depth || 1, ...state.obstacles.flatMap((o) => [o.y, o.y + o.d])].filter(Number.isFinite);
  const [x0, y0] = [Math.min(...xs) - pad, Math.min(...ys) - pad];
  svg.setAttribute("viewBox", `${x0} ${y0} ${Math.max(...xs) + pad - x0} ${Math.max(...ys) + pad - y0}`);
  svg.replaceChildren(el("title", { id: "plan-title" }, `방 평면도 — 가로 ${state.width}mm, 세로 ${state.depth}mm, 가구 ${state.obstacles.length}개`));

  if (state.width > 0 && state.depth > 0) {
    svg.append(el("rect", { class: "room", x: 0, y: 0, width: state.width, height: state.depth }));
    svg.append(el("text", { class: "dim", x: state.width / 2, y: -40 }, `${state.width}`));
    svg.append(el("text", { class: "dim", x: -40, y: state.depth / 2, transform: `rotate(-90 -40 ${state.depth / 2})` }, `${state.depth}`));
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
    const o = state.obstacles[drag.i];
    const [mx, my] = toMm(svg, e);
    // 방 안에서만 움직이도록 가둔다
    o.x = Math.min(Math.max(snap(mx - drag.dx), 0), Math.max(state.width - o.w, 0));
    o.y = Math.min(Math.max(snap(my - drag.dy), 0), Math.max(state.depth - o.d, 0));
    syncRow(drag.i);
    refresh();
  });
  const end = () => { drag = null; };
  svg.addEventListener("pointerup", end);
  svg.addEventListener("pointercancel", end);
}

// ── 가구 표 ──
const FIELDS = [
  ["name", "이름", "text"],
  ["x", "x", "number"],
  ["y", "y", "number"],
  ["w", "폭", "number"],
  ["d", "깊이", "number"],
  ["bottom", "아랫면", "number"],
  ["height", "윗면", "number"],
];

function buildRows() {
  const body = $("obstacles");
  body.replaceChildren();
  state.obstacles.forEach((o, i) => {
    const tr = document.createElement("tr");
    tr.dataset.index = i;
    if (i === selected) tr.className = "selected";
    for (const [key, label, type] of FIELDS) {
      const td = document.createElement("td");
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
      td.append(input);
      tr.append(td);
    }
    const del = Object.assign(document.createElement("button"), { type: "button", textContent: "✕", className: "del" });
    del.setAttribute("aria-label", `${o.name || `가구 ${i + 1}`} 삭제`);
    del.addEventListener("click", () => {
      state.obstacles.splice(i, 1);
      selected = -1;
      buildRows();
      refresh();
    });
    const td = document.createElement("td");
    td.append(del);
    tr.append(td);
    body.append(tr);
  });
}

function syncRow(i) {
  const tr = $("obstacles").querySelector(`tr[data-index="${i}"]`);
  if (!tr) return;
  for (const input of tr.querySelectorAll("input")) input.value = state.obstacles[i][input.dataset.key] ?? "";
}

function select(i, redraw = true) {
  selected = i;
  for (const tr of $("obstacles").children) tr.classList.toggle("selected", Number(tr.dataset.index) === i);
  if (redraw) drawPlan();
  else for (const g of $("plan").querySelectorAll(".obstacle-item")) g.classList.toggle("selected", Number(g.dataset.index) === i);
}

// ── 방 크기, 측정 방식 ──
function syncForm() {
  $("width").value = state.width ?? "";
  $("depth").value = state.depth ?? "";
  $("ceiling").value = state.ceiling ?? "";
  for (const input of $("methods").querySelectorAll("input")) {
    input.checked = METHODS.find((m) => m.id === input.value).error === state.measureError;
  }
  const known = METHODS.some((m) => m.error === state.measureError);
  $("error-note").textContent = known
    ? `measure_error = ${state.measureError}mm — 판정할 때 이만큼 오차가 있다고 보고 경계를 넓힙니다.`
    : `불러온 파일의 measure_error ${state.measureError}mm 를 그대로 쓰고 있습니다. 방식을 고르면 바뀝니다.`;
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
  const { errors, warnings } = check(state);
  const list = $("problems");
  list.replaceChildren(
    ...errors.map((t) => Object.assign(document.createElement("li"), { className: "fail", textContent: `✕ ${t}` })),
    ...warnings.map((t) => Object.assign(document.createElement("li"), { className: "warn", textContent: `△ ${t}` }))
  );
  $("save").disabled = errors.length > 0;
  $("preview").textContent = formatRoomJson(toRoomJson(state));
  drawPlan();
  saveDraft();
}

function showNotes(notes, level = "warn") {
  const list = $("problems");
  for (const t of notes) list.append(Object.assign(document.createElement("li"), { className: level, textContent: `ⓘ ${t}` }));
}

function replaceState(next, notes = []) {
  state = next;
  selected = -1;
  syncForm();
  buildRows();
  refresh();
  showNotes(notes);
}

// ── 저장·불러오기 ──
function download() {
  const blob = new Blob([formatRoomJson(toRoomJson(state))], { type: "application/json" });
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: fileName });
  a.click();
  URL.revokeObjectURL(a.href);
}

function loadText(text, name) {
  try {
    const { state: next, notes } = fromRoomJson(JSON.parse(text));
    fileName = name;
    replaceState(next, [`${name} 을 불러왔습니다`, ...notes]);
  } catch (e) {
    refresh();
    showNotes([`${name} 을 불러오지 못했습니다 — ${e.message}`], "fail");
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
$("add").addEventListener("click", () => {
  const [name, w, d, h, b] = $("preset").value.split("|");
  const k = state.obstacles.length;
  const item = { name, w: Number(w), d: Number(d), bottom: b ? Number(b) : null, height: h ? Number(h) : null };
  [item.x, item.y] = freeSpot(item);
  state.obstacles.push(item);
  selected = k;
  buildRows();
  refresh();
  $("obstacles").lastChild.querySelector("input").focus();
});
$("save").addEventListener("click", download);
$("open").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (file) loadText(await file.text(), file.name);
  e.target.value = "";
});
$("example").addEventListener("click", async () => {
  try {
    const r = await fetch(EXAMPLE);
    if (!r.ok) throw new Error(`${r.status}`);
    loadText(await r.text(), "room_kitchen.json");
  } catch (e) {
    showNotes([`예시를 읽지 못했습니다 (${e.message}) — 서버를 저장소 루트(capstone-ar-fit 폴더)에서 띄웠는지 확인하세요`], "fail");
  }
});
$("reset").addEventListener("click", () => {
  if (state.obstacles.length && !confirm("입력한 방과 가구를 지우고 새로 시작할까요?")) return;
  fileName = "room.json";
  replaceState(newRoom());
});

buildMethods();
enableDrag();
syncForm();
buildRows();
refresh();
