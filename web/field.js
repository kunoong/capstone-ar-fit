// 실측 기록 화면 — 자리 하나를 재고 <측정자>.json 과 site.json 을 만든다 (evaluation/README.md).
// 파일로 열어도 돌아가게 모듈 없이 쓴다(file:// 에서는 ES 모듈을 못 불러온다).
// 만드는 모양은 evaluation/sites/_예시/건웅.json + spot_width. 검사 기준은 src/arfit/evaluate.py 와 judge.py 를 따른다.
"use strict";

const DOOR_ANSWERS = ["끝까지", "90도 넘게", "90도 못 감"];     // evaluate.DOOR_TRUTH
const DRAWER_ANSWERS = ["끝까지", "못 뺌"];                     // evaluate.DRAWER_TRUTH
const KNEW = ["알았음", "몰랐음", "기억 안 남", "해당 없음"];
const METHOD = { tape: { error: 10, source: "직접 줄자" }, scan: { error: 30, source: "스캔" } };
const DOOR_NAMES = { 1: ["문"], 2: ["왼쪽", "오른쪽"], 3: ["상단 왼쪽", "상단 오른쪽", "하단"], 4: ["상단 왼쪽", "상단 오른쪽", "하단 왼쪽", "하단 오른쪽"] };
const SUGGESTED = new Set(Object.values(DOOR_NAMES).flat());
const SIDE_WALL = "옆 벽";
const ALCOVE_NAME = "냉장고장";
const ALCOVE_GAP = 20;           // judge.add_alcoves 와 같은 기준
const INSIDE_TOL = 20;
const DEFAULT_BOX = { w: 900, d: 700 };
const PHOTOS = "이슈 #15 에 첨부 (저장소에 올리지 않음)";
const STORE = "arfit-field:v1:";

const $ = (id) => document.getElementById(id);

// 받침에 맞는 조사: josa("자리 번호", "을", "를") → "자리 번호를"
function josa(word, withBatchim, without) {
  const c = String(word).trim().slice(-1).charCodeAt(0) - 0xac00;
  if (!(c >= 0 && c < 11172)) return `${word}${withBatchim}(${without})`;
  return word + (c % 28 ? withBatchim : without);
}

function today() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function blank(keep = {}) {
  return {
    site: "", date: today(), measurer: "", measurerOther: "", kind: "", tight: "", model: "", knew: "",
    roomMode: "rect", W: "", D: "", points: "", ceiling: "", method: "tape",
    furniture: [],
    hasAlcove: "no", alcoveSide: "위쪽", alcovePos: "", alcoveWidth: "", alcoveDepth: "",
    alcoveX: "", alcoveY: "", alcoveW: "", alcoveD: "", alcoveTop: "",
    fx: "", fy: "", rotation: "0", spot: "", boxW: "", boxD: "",
    doorCount: "2", doors: DOOR_NAMES[2].map(newDoor), drawers: [], note: "",
    ...keep,
  };
}
function newDoor(name) { return { name, opens: "", hits: "", hitsOther: "" }; }

let state = blank();
let tried = false;            // 내보내기를 한 번 누른 뒤부터 칸 옆에 오류를 보인다
let productBox = null;        // 서버에서 찾은 모델 크기 (그림용)
let ownedKey = null;          // 이 화면이 지금 덮어써도 되는 초안 키

// ── 숫자 ──
const isBlank = (v) => v === undefined || v === null || String(v).trim() === "";
const num = (v) => (isBlank(v) ? null : Number(v));
const clean = (v) => { const n = num(v); return n === null || !Number.isFinite(n) ? null : Math.round(n * 10) / 10; };

function measurerName(s = state) {
  return s.measurer === "직접" ? s.measurerOther.trim() : s.measurer;
}

function parsePoints(text) {
  const pts = [];
  const bad = [];
  String(text || "").split(/\n/).map((l) => l.trim()).filter(Boolean).forEach((line, i) => {
    const m = line.split(/[,\s]+/).filter(Boolean).map(Number);
    if (m.length !== 2 || !m.every(Number.isFinite)) bad.push(i + 1); else pts.push(m);
  });
  return { pts, bad };
}

function walls(s = state) {
  if (s.roomMode === "poly") return parsePoints(s.points).pts;
  const W = num(s.W), D = num(s.D);
  if (!(W > 0 && D > 0)) return [];
  return [[0, 0], [W, 0], [W, D], [0, D]];
}

function bbox(pts) {
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

// 냉장고장 [x, y, 폭, 깊이] — 화면은 "어느 벽, 벽을 따라 어디서부터, 폭, 깊이" 로도 받는다 (web/room-data.js alcoveRect 와 같다)
function alcoveRect(s = state) {
  if (s.hasAlcove !== "yes") return null;
  if (s.alcoveSide === "xy") {
    const r = [num(s.alcoveX), num(s.alcoveY), num(s.alcoveW), num(s.alcoveD)];
    return r.every((v) => v !== null && Number.isFinite(v)) && r[2] > 0 && r[3] > 0 ? r : null;
  }
  const w = walls(s);
  const pos = num(s.alcovePos), aw = num(s.alcoveWidth), ad = num(s.alcoveDepth);
  if (s.roomMode !== "rect" || w.length !== 4 || pos === null || !(aw > 0 && ad > 0)) return null;
  const W = num(s.W), D = num(s.D);
  return {
    위쪽: [pos, -ad, aw, ad], 아래쪽: [pos, D, aw, ad], 왼쪽: [-ad, pos, ad, aw], 오른쪽: [W, pos, ad, aw],
  }[s.alcoveSide] || null;
}

function box() {
  const w = num(state.boxW), d = num(state.boxD);
  return { w: w > 0 ? w : productBox?.w || DEFAULT_BOX.w, d: d > 0 ? d : productBox?.d || DEFAULT_BOX.d };
}

// 냉장고가 평면에서 차지하는 사각형 [x0, y0, x1, y1] (web/placement-data.js footprint 와 같다)
function footprint(x, y, rotation, b) {
  const { w, d } = b;
  switch (Number(rotation)) {
    case 0: return [x, y, x + w, y + d];
    case 90: return [x - d, y, x, y + w];
    case 180: return [x - w, y - d, x, y];
    case 270: return [x, y - w, x + d, y];
    default: return null;
  }
}

// ── 평면 계산 ──
function insidePoly([x, y], poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
function segPointDist([px, py], [ax, ay], [bx, by]) {
  const dx = bx - ax, dy = by - ay;
  const L = dx * dx + dy * dy;
  const t = L ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / L)) : 0;
  return Math.hypot(px - ax - t * dx, py - ay - t * dy);
}
function edges(poly) { return poly.map((p, i) => [p, poly[(i + 1) % poly.length]]); }
function crosses([a, b], [c, d]) {
  const o = (p, q, r) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
  return o(a, b, c) !== o(a, b, d) && o(c, d, a) !== o(c, d, b);
}
function rectPoly([x, y, w, d]) { return [[x, y], [x + w, y], [x + w, y + d], [x, y + d]]; }
function polyDist(A, B) {
  if (A.some((p) => insidePoly(p, B)) || B.some((p) => insidePoly(p, A))) return 0;
  let best = Infinity;
  for (const e of edges(A)) for (const f of edges(B)) {
    if (crosses(e, f)) return 0;
    best = Math.min(best, segPointDist(e[0], ...f), segPointDist(e[1], ...f), segPointDist(f[0], ...e), segPointDist(f[1], ...e));
  }
  return best;
}
function nearInside(p, poly, tol) {
  return insidePoly(p, poly) || edges(poly).some(([a, b]) => segPointDist(p, a, b) <= tol);
}

// ── 기록 만들기 ──
function hitsValue(d) {
  if (d.opens === "끝까지") return null;
  if (d.hits === "__none" || isBlank(d.hits)) return null;
  if (d.hits === "__other") return d.hitsOther.trim() || null;
  return d.hits;
}

function buildMeasure(s = state) {
  const room = {
    walls: walls(s),
    obstacles: s.furniture.map((f) => {
      const o = { name: f.name.trim(), rect: [clean(f.x), clean(f.y), clean(f.w), clean(f.d)] };
      if (!isBlank(f.height)) o.height = clean(f.height);
      if (!isBlank(f.bottom)) o.bottom = clean(f.bottom);
      return o;
    }),
  };
  const ar = alcoveRect(s);
  if (ar) {
    const a = { name: ALCOVE_NAME, rect: ar.map(clean) };
    if (!isBlank(s.alcoveTop)) a.top = clean(s.alcoveTop);
    room.alcoves = [a];
  }
  if (!isBlank(s.ceiling)) room.ceiling = clean(s.ceiling);
  const m = METHOD[s.method] || METHOD.tape;
  room.measure_error = m.error;
  room.source = m.source;
  const doors = {};
  for (const d of s.doors) doors[d.name.trim()] = { opens: d.opens, hits: hitsValue(d) };
  const drawers = {};
  for (const d of s.drawers) drawers[d.name.trim()] = { opens: d.opens };
  return {
    site: s.site.trim(), measurer: measurerName(s), date: s.date,
    room,
    placement: { x: clean(s.fx), y: clean(s.fy), rotation: Number(s.rotation) },
    doors, drawers,
    note: s.note.trim(),
    spot_width: clean(s.spot),
  };
}

function buildSite(s = state) {
  return {
    site: s.site.trim(), kind: s.kind.trim(), model: s.model.trim(), product: null,
    tight: s.tight === "yes", photos: PHOTOS, knew_before_buying: s.knew,
  };
}

const toText = (o) => JSON.stringify(o, null, 1) + "\n";

// ── 검사 ──
function validate(s = state) {
  const errors = [], warns = [];
  const err = (id, msg) => errors.push({ id, msg });
  const warn = (id, msg) => warns.push({ id, msg });
  const need = (id, v, label) => { if (isBlank(v)) err(id, `${josa(label, "을", "를")} 적어 주세요`); return !isBlank(v); };
  const positive = (id, v, label, required = true) => {
    if (isBlank(v)) { if (required) err(id, `${josa(label, "을", "를")} 적어 주세요`); return; }
    const n = Number(v);
    if (!Number.isFinite(n) || n <= 0) err(id, `${josa(label, "은", "는")} 0보다 큰 숫자여야 해요`);
  };
  const number = (id, v, label) => {
    if (isBlank(v)) err(id, `${josa(label, "을", "를")} 적어 주세요`);
    else if (!Number.isFinite(Number(v))) err(id, `${josa(label, "은", "는")} 숫자여야 해요`);
  };

  // 1. 자리
  if (need("site", s.site, "자리 번호") && !/^S\d{2,}$/.test(s.site.trim())) err("site", "자리 번호는 S01처럼 S와 두 자리 숫자로 적어요");
  need("date", s.date, "날짜");
  if (!s.measurer) err("measurer", "측정자를 골라 주세요");
  else if (s.measurer === "직접") {
    const n = s.measurerOther.trim();
    if (!n) err("measurerOther", "측정자 이름을 적어 주세요");
    else if (/[\\/:*?"<>|.]/.test(n) || n === "site") err("measurerOther", "파일 이름이 되므로 / : * ? . 같은 글자나 'site'는 쓸 수 없어요");
  }
  need("kind", s.kind, "자리 설명");
  if (!s.tight) err("tight", "빡빡한 자리인지 골라 주세요");
  need("model", s.model, "모델명");
  if (!KNEW.includes(s.knew)) err("knew", "살 때 알았는지 골라 주세요");

  // 2. 방
  const w = walls(s);
  if (s.roomMode === "poly") {
    const { pts, bad } = parsePoints(s.points);
    if (bad.length) err("points", `${bad.join(", ")}번째 줄을 "x,y" 모양으로 고쳐 주세요`);
    else if (pts.length < 3) err("points", "꼭짓점을 세 개 이상 적어 주세요");
  } else {
    positive("W", s.W, "가로");
    positive("D", s.D, "세로");
  }
  positive("ceiling", s.ceiling, "천장 높이", false);
  if (!METHOD[s.method]) err("method", "잰 방식을 골라 주세요");

  // 3. 가구
  const names = s.furniture.map((f) => f.name.trim());
  s.furniture.forEach((f, i) => {
    const id = (k) => `furniture-${i}-${k}`;
    const n = f.name.trim();
    if (!n) err(id("name"), "이름을 적어 주세요");
    else if (names.filter((x) => x === n).length > 1) err(id("name"), `"${n}" 이름이 겹쳐요. 두 사람 기록을 이름으로 맞추므로 다르게 적어요(예: ${n} 2)`);
    else if (n === SIDE_WALL || n === ALCOVE_NAME) err(id("name"), `"${n}"은(는) 닿은 것 고르기에 따로 있어서 가구 이름으로 쓸 수 없어요`);
    number(id("x"), f.x, "x 좌표");
    number(id("y"), f.y, "y 좌표");
    positive(id("w"), f.w, "폭");
    positive(id("d"), f.d, "깊이");
    positive(id("height"), f.height, "윗면 높이", false);
    positive(id("bottom"), f.bottom, "아랫면 높이", false);
    if (num(f.height) > 0 && num(f.bottom) > 0 && num(f.bottom) >= num(f.height)) err(id("bottom"), "아랫면이 윗면보다 높아요");
    const r = [num(f.x), num(f.y), num(f.w), num(f.d)];
    if (w.length >= 3 && r.every(Number.isFinite) && r[2] > 0 && r[3] > 0 && polyDist(rectPoly(r), w) > INSIDE_TOL) {
      warn(id("x"), "이 가구가 방 밖에 있어요. 좌표를 확인해 주세요");
    }
  });

  // 4. 냉장고장
  let ar = null;
  if (s.hasAlcove === "yes") {
    if (s.alcoveSide === "xy") {
      number("alcoveX", s.alcoveX, "x 좌표"); number("alcoveY", s.alcoveY, "y 좌표");
      positive("alcoveW", s.alcoveW, "폭"); positive("alcoveD", s.alcoveD, "깊이");
    } else {
      if (s.roomMode !== "rect") err("alcoveSide", "꺾인 방이면 \"좌표로\"를 골라 x, y, 폭, 깊이를 적어 주세요");
      number("alcovePos", s.alcovePos, "시작 위치");
      positive("alcoveWidth", s.alcoveWidth, "안쪽 폭");
      positive("alcoveDepth", s.alcoveDepth, "들어간 깊이");
    }
    positive("alcoveTop", s.alcoveTop, "위 장 아랫면 높이", false);
    ar = alcoveRect(s);
    if (ar && w.length >= 3) {
      const gap = polyDist(rectPoly(ar), w);
      if (gap > ALCOVE_GAP) err(s.alcoveSide === "xy" ? "alcoveX" : "alcovePos", `냉장고장이 방 둘레에서 ${Math.round(gap)}mm 떨어져 있어요. 방에 붙어 있어야 해요`);
    }
  }

  // 5. 냉장고
  number("fx", s.fx, "x 좌표");
  number("fy", s.fy, "y 좌표");
  if (![0, 90, 180, 270].includes(Number(s.rotation)) || isBlank(s.rotation)) err("rotation", "문이 보는 쪽을 골라 주세요");
  positive("spot", s.spot, "자리 폭");
  const fp = footprint(num(s.fx), num(s.fy), s.rotation, box());
  if (fp && fp.every(Number.isFinite) && w.length >= 3) {
    const corners = rectPoly([fp[0], fp[1], fp[2] - fp[0], fp[3] - fp[1]]);
    const spaces = [w, ...(ar ? [rectPoly(ar)] : [])];
    const out = corners.filter((p) => !spaces.some((poly) => nearInside(p, poly, INSIDE_TOL)));
    if (out.length) warn("fx", "냉장고가 방(과 냉장고장) 밖으로 나가요. 뒤쪽 왼쪽 모서리 좌표와 방향을 확인해 주세요(그림 크기는 짐작이에요)");
  }

  // 6. 문·서랍
  if (!s.doors.length) err("doorCount", "문 개수를 골라 주세요");
  const doorNames = s.doors.map((d) => d.name.trim());
  const furnitureNames = new Set(names.filter(Boolean));
  s.doors.forEach((d, i) => {
    const id = (k) => `door-${i}-${k}`;
    const n = d.name.trim();
    if (!n) err(id("name"), "문 이름을 적어 주세요");
    else if (doorNames.filter((x) => x === n).length > 1) err(id("name"), `문 이름 "${n}"이(가) 겹쳐요`);
    if (!DOOR_ANSWERS.includes(d.opens)) err(id("opens"), `열리는 정도를 ${DOOR_ANSWERS.join(" / ")} 중에서 골라 주세요`);
    else if (d.opens !== "끝까지") {
      if (isBlank(d.hits)) err(id("hits"), "무엇에 닿았는지 골라 주세요");
      else if (d.hits === "__other" && !d.hitsOther.trim()) err(id("hitsOther"), "닿은 것을 적어 주세요");
      else if (d.hits === "__none") warn(id("hits"), "닿은 게 없는데 끝까지가 아니라면, 제품이 원래 그 각도에서 멈추는 건 아닌지 확인해 주세요(그렇다면 \"끝까지\"예요)");
      else if (!d.hits.startsWith("__") && d.hits !== SIDE_WALL && !(d.hits === ALCOVE_NAME && ar) && !furnitureNames.has(d.hits)) {
        err(id("hits"), `"${d.hits}"은(는) 이제 가구 목록에 없어요. 다시 골라 주세요`);
      }
    }
  });
  const drawerNames = s.drawers.map((d) => d.name.trim());
  s.drawers.forEach((d, i) => {
    const id = (k) => `drawer-${i}-${k}`;
    const n = d.name.trim();
    if (!n) err(id("name"), "서랍 이름을 적어 주세요");
    else if (drawerNames.filter((x) => x === n).length > 1) err(id("name"), `서랍 이름 "${n}"이(가) 겹쳐요`);
    if (!DRAWER_ANSWERS.includes(d.opens)) err(id("opens"), `${DRAWER_ANSWERS.join(" / ")} 중에서 골라 주세요`);
  });

  // 살 때 알았는지와 문 답이 맞는지
  const answered = s.doors.every((d) => DOOR_ANSWERS.includes(d.opens)) && s.doors.length;
  if (answered && KNEW.includes(s.knew)) {
    const allFull = s.doors.every((d) => d.opens === "끝까지");
    if (allFull && (s.knew === "알았음" || s.knew === "몰랐음")) warn("knew", "문이 모두 끝까지 열렸어요. \"해당 없음\"이 맞는지 확인해 주세요");
    if (!allFull && s.knew === "해당 없음") warn("knew", "끝까지 안 열리는 문이 있어요. 사는 분께 살 때 알았는지 물어봐 주세요");
  }
  return { errors, warns };
}

// ── 화면 그리기 ──
function setRadio(name, value) {
  document.querySelectorAll(`input[type=radio][name="${name}"]`).forEach((r) => { r.checked = r.value === String(value); });
}

function fillStatic() {
  document.querySelectorAll("[data-bind]").forEach((el) => { el.value = state[el.dataset.bind] ?? ""; });
  document.querySelectorAll("[data-radio]").forEach((el) => setRadio(el.dataset.radio, state[el.dataset.radio]));
}

function syncVisibility() {
  $("measurerOther").hidden = state.measurer !== "직접";
  $("room-rect").hidden = state.roomMode !== "rect";
  $("room-poly").hidden = state.roomMode !== "poly";
  $("alcove").hidden = state.hasAlcove !== "yes";
  $("alcove-side").hidden = state.alcoveSide === "xy";
  $("alcove-xy").hidden = state.alcoveSide !== "xy";
  $("spot-from-alcove").hidden = !alcoveRect();
}

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids.filter((k) => k !== null && k !== undefined));
  return e;
}

function input(list, i, key, label, opts = {}) {
  const inp = el("input", {
    id: `${list}-${i}-${key}`, "data-list": list, "data-i": i, "data-k": key,
    type: opts.text ? "text" : "number", inputmode: opts.text ? undefined : "numeric", placeholder: opts.placeholder,
  });
  inp.value = state[list][i][key] ?? "";
  return el("label", { class: "field" }, label, inp, opts.hint ? el("span", { class: "hint", text: opts.hint }) : null);
}

function renderFurniture() {
  $("furniture").replaceChildren(...state.furniture.map((f, i) => el("div", { class: "item" },
    el("div", { class: "item-head" }, el("span", { text: `가구 ${i + 1}` }),
      el("button", { type: "button", class: "remove", "data-remove": "furniture", "data-i": i, text: "삭제" })),
    input("furniture", i, "name", "이름", { text: true, placeholder: "예: 옆벽장, 식탁" }),
    el("div", { class: "row2" },
      input("furniture", i, "x", "x (mm)", { hint: "왼쪽 위 모서리" }), input("furniture", i, "y", "y (mm)"),
      input("furniture", i, "w", "폭 (x 방향)"), input("furniture", i, "d", "깊이 (y 방향)"),
      input("furniture", i, "height", "윗면 높이 (선택)", { hint: "바닥에서 윗면까지" }),
      input("furniture", i, "bottom", "아랫면 높이 (선택)", { hint: "공중에 뜬 장만" })),
  )));
}

function hitOptions(current) {
  const opts = [["", "닿은 것 고르기"]];
  const names = [...new Set(state.furniture.map((f) => f.name.trim()).filter(Boolean))];
  names.forEach((n) => opts.push([n, n]));
  if (alcoveRect()) opts.push([ALCOVE_NAME, ALCOVE_NAME]);
  opts.push([SIDE_WALL, SIDE_WALL], ["__other", "그 밖 (직접 적기)"], ["__none", "없음"]);
  if (current && !opts.some(([v]) => v === current)) opts.splice(1, 0, [current, `${current} (목록에 없음)`]);
  return opts.map(([v, t]) => { const o = el("option", { value: v, text: t }); o.selected = v === current; return o; });
}

function answerRadios(list, i, answers, current) {
  return el("div", { class: "choices big", id: `${list}-${i}-opens` }, ...answers.map((a) => {
    const r = el("input", { type: "radio", name: `${list}-${i}-opens-r`, value: a, "data-list": list, "data-i": i, "data-k": "opens" });
    r.checked = current === a;
    return el("label", {}, r, a);
  }));
}

function renderDoors() {
  $("doors").replaceChildren(...state.doors.map((d, i) => {
    const needHit = d.opens && d.opens !== "끝까지";
    const name = el("input", { id: `door-${i}-name`, "data-list": "doors", "data-i": i, "data-k": "name", type: "text" });
    name.value = d.name;
    const sel = el("select", { id: `door-${i}-hits`, "data-list": "doors", "data-i": i, "data-k": "hits" }, ...hitOptions(d.hits));
    const other = el("input", { id: `door-${i}-hitsOther`, "data-list": "doors", "data-i": i, "data-k": "hitsOther", type: "text", placeholder: "예: 손잡이가 창틀에" });
    other.value = d.hitsOther;
    return el("div", { class: "item" },
      el("label", { class: "field" }, `문 ${i + 1} 이름`, name),
      el("fieldset", { class: "field" }, el("legend", { text: "열리는 정도" }), answerRadios("doors", i, DOOR_ANSWERS, d.opens),
        el("span", { class: "hint", text: "제품이 원래 멈추는 데까지 열리면 끝까지, 도중에 닿았지만 90도는 넘으면 90도 넘게, 90도 전에 닿으면 90도 못 감이에요." })),
      needHit ? el("label", { class: "field" }, "닿은 것", sel) : null,
      needHit && d.hits === "__other" ? el("label", { class: "field" }, "닿은 것 직접 적기", other) : null,
    );
  }));
}

function renderDrawers() {
  $("drawers").replaceChildren(...state.drawers.map((d, i) => {
    const name = el("input", { id: `drawer-${i}-name`, "data-list": "drawers", "data-i": i, "data-k": "name", type: "text", placeholder: "예: 서랍" });
    name.value = d.name;
    return el("div", { class: "item" },
      el("div", { class: "item-head" }, el("span", { text: `서랍 ${i + 1}` }),
        el("button", { type: "button", class: "remove", "data-remove": "drawers", "data-i": i, text: "삭제" })),
      el("label", { class: "field" }, "이름", name),
      el("fieldset", { class: "field" }, el("legend", { text: "빠지는 정도" }), answerRadios("drawers", i, DRAWER_ANSWERS, d.opens)));
  }));
}

// 평면도 — 숫자를 잘못 넣으면 바로 보이게 하는 것뿐이다(판정하지 않는다)
const NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, text) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text !== undefined) e.textContent = text;
  return e;
}

function renderPlan(result) {
  const plan = $("plan");
  const w = walls();
  const ar = alcoveRect();
  const items = state.furniture.map((f) => ({ name: f.name.trim(), r: [num(f.x), num(f.y), num(f.w), num(f.d)], float: num(f.bottom) > 0 }))
    .filter((o) => o.r.every(Number.isFinite) && o.r[2] > 0 && o.r[3] > 0);
  const b = box();
  const fp = footprint(num(state.fx), num(state.fy), state.rotation, b);
  const fpOk = fp && fp.every(Number.isFinite) && !isBlank(state.fx) && !isBlank(state.fy);
  const pts = [...w];
  if (ar) pts.push(...rectPoly(ar));
  items.forEach((o) => pts.push(...rectPoly(o.r)));
  if (fpOk) pts.push([fp[0], fp[1]], [fp[2], fp[3]]);
  plan.replaceChildren();
  if (!pts.length) {
    plan.setAttribute("viewBox", "0 0 300 80");
    plan.append(svg("text", { x: 150, y: 45, "text-anchor": "middle", "font-size": 13, class: "axis" }, "방 크기를 넣으면 여기에 그려져요"));
  } else {
    const [x0, y0, x1, y1] = bbox(pts);
    const span = Math.max(x1 - x0, y1 - y0, 500);
    const pad = span * 0.08;
    plan.setAttribute("viewBox", `${x0 - pad} ${y0 - pad} ${x1 - x0 + 2 * pad} ${y1 - y0 + 2 * pad}`);
    const sw = span / 250, fs = span / 26;
    if (ar) plan.append(svg("rect", { x: ar[0], y: ar[1], width: ar[2], height: ar[3], class: "alcove", "stroke-width": sw * 2 }));
    if (w.length >= 3) plan.append(svg("polygon", { points: w.map((p) => p.join(",")).join(" "), class: "room", "stroke-width": sw * 3 }));
    if (w.length) {
      plan.append(svg("circle", { cx: w[0][0], cy: w[0][1], r: sw * 4, class: "axis" }));
      plan.append(svg("text", { x: w[0][0] + sw * 6, y: w[0][1] + fs, "font-size": fs * 0.8, class: "axis" }, `(${w[0][0]}, ${w[0][1]})`));
    }
    if (ar) plan.append(svg("text", { x: ar[0] + ar[2] / 2, y: ar[1] + ar[3] / 2, "font-size": fs * 0.7, "text-anchor": "middle", class: "axis" }, ALCOVE_NAME));
    for (const o of items) {
      const [x, y, ww, dd] = o.r;
      plan.append(svg("rect", { x, y, width: ww, height: dd, class: `obstacle${o.float ? " float" : ""}`, "stroke-width": sw }));
      plan.append(svg("text", { x: x + ww / 2, y: y + dd / 2 + fs * 0.35, "font-size": fs, "text-anchor": "middle" }, o.name || "?"));
    }
    if (fpOk) {
      const out = result.warns.some((x) => x.id === "fx");
      plan.append(svg("rect", { x: fp[0], y: fp[1], width: fp[2] - fp[0], height: fp[3] - fp[1], class: `fridge${out ? " out" : ""}` }));
      const cx = (fp[0] + fp[2]) / 2, cy = (fp[1] + fp[3]) / 2;
      const [dx, dy] = { 0: [0, 1], 90: [-1, 0], 180: [0, -1], 270: [1, 0] }[Number(state.rotation)] || [0, 1];
      const half = (dx ? fp[2] - fp[0] : fp[3] - fp[1]) / 2;
      const len = half + span * 0.08;
      const tx = cx + dx * len, ty = cy + dy * len;
      plan.append(svg("line", { x1: cx, y1: cy, x2: tx, y2: ty, class: "arrow", "stroke-width": sw * 3 }));
      const h = span * 0.03;
      plan.append(svg("polygon", { class: "arrow", points: `${tx + dx * h},${ty + dy * h} ${tx - dy * h},${ty + dx * h} ${tx + dy * h},${ty - dx * h}` }));
      // 뒤쪽 왼쪽 모서리(적은 좌표) 표시
      plan.append(svg("circle", { cx: num(state.fx), cy: num(state.fy), r: sw * 5, class: "arrow" }));
    }
  }
  $("plan-size").textContent = `냉장고는 ${b.w}×${b.d}mm로 그렸어요${num(state.boxW) > 0 ? "" : productBox ? " (서버의 모델 크기)" : " (기본값)"}. 점이 적은 뒤쪽 왼쪽 모서리예요.`;
  const st = $("plan-status");
  const n = result.errors.length;
  st.textContent = n ? `남은 칸·오류 ${n}개` : result.warns.length ? `확인할 것 ${result.warns.length}개` : "다 채웠어요";
  st.classList.toggle("bad", !!n);
}

function showMessages(result) {
  document.querySelectorAll(".err, .warn-msg").forEach((e) => e.remove());
  document.querySelectorAll(".has-err").forEach((e) => e.classList.remove("has-err"));
  const place = (m, cls) => {
    const target = $(m.id);
    if (!target) return;
    const holder = target.closest(".field") || target;
    if (cls === "err") holder.classList.add("has-err");
    holder.append(el("span", { class: cls, text: m.msg }));
  };
  if (tried) result.errors.forEach((m) => place(m, "err"));
  result.warns.forEach((m) => place(m, "warn-msg"));
  const sum = $("summary");
  if (!tried) { sum.replaceChildren(); sum.className = "summary"; return; }
  if (result.errors.length) {
    sum.className = "summary bad";
    sum.replaceChildren(el("b", { text: `아직 ${result.errors.length}칸을 고쳐야 내려받을 수 있어요.` }),
      el("ul", {}, ...result.errors.slice(0, 8).map((m) => el("li", { text: m.msg }))));
  } else {
    sum.className = "summary ok";
    sum.replaceChildren(el("b", { text: result.warns.length ? "다 채웠어요. 아래 것만 한 번 더 봐 주세요." : "다 채웠어요." }),
      ...(result.warns.length ? [el("ul", {}, ...result.warns.map((m) => el("li", { class: "w", text: m.msg })))] : []));
  }
}

function refresh() {
  syncVisibility();
  const result = validate();
  showMessages(result);
  renderPlan(result);
  $("preview").textContent = toText(buildMeasure());
  save();
  return result;
}

// ── 초안 저장 (이 휴대폰에만) ──
const draftKey = (s = state) => (s.site.trim() && measurerName(s) ? `${STORE}${s.site.trim()}|${measurerName(s)}` : null);
function storeGet(k) { try { return localStorage.getItem(k); } catch { return null; } }
function storeSet(k, v) { try { localStorage.setItem(k, v); } catch { /* 저장 못 해도 화면은 돌아간다 */ } }

function save() {
  const text = JSON.stringify({ ...state, savedAt: new Date().toISOString() });
  storeSet(`${STORE}current`, text);
  const k = draftKey();
  if (k && k === ownedKey) storeSet(k, text);
}

// 자리 번호·측정자가 바뀌면: 그 이름의 초안이 없으면 이 화면이 맡고, 있으면 불러올지 묻는다(말없이 덮어쓰지 않는다)
function claimKey() {
  const k = draftKey();
  $("load-draft").hidden = true;
  $("draft-msg").textContent = "";
  if (!k || k === ownedKey) return;
  const saved = storeGet(k);
  if (!saved) { ownedKey = k; return; }
  let when = "";
  try { when = new Date(JSON.parse(saved).savedAt).toLocaleString("ko-KR"); } catch { /* 시각 없음 */ }
  $("draft-msg").textContent = `${state.site} · ${measurerName()} 이름으로 저장된 초안이 있어요${when ? ` (${when})` : ""}. 불러오지 않고 계속 적으면 그 초안은 그대로 두고, 이 화면은 저장하지 않아요.`;
  $("load-draft").hidden = false;
}

function loadDraft() {
  const k = draftKey();
  const saved = k && storeGet(k);
  if (!saved) return;
  try { state = { ...blank(), ...JSON.parse(saved) }; delete state.savedAt; } catch { return; }
  ownedKey = k;
  renderAll();
  $("draft-msg").textContent = "저장된 초안을 불러왔어요.";
  $("load-draft").hidden = true;
}

function nextSite(s) {
  const m = /^S(\d+)$/.exec(s.trim());
  return m ? `S${String(Number(m[1]) + 1).padStart(m[1].length, "0")}` : "";
}

function resetForm() {
  if (!confirm("화면을 비우고 새 자리를 시작할까요? 지금 자리의 초안은 이 휴대폰에 남아요.")) return;
  state = blank({ site: nextSite(state.site), measurer: state.measurer, measurerOther: state.measurerOther, method: state.method });
  tried = false;
  ownedKey = null;
  productBox = null;
  renderAll();
  claimKey();
  window.scrollTo(0, 0);
}

function renderAll() {
  fillStatic();
  renderFurniture();
  renderDoors();
  renderDrawers();
  refresh();
}

// ── 모델 크기 (서버가 있을 때만, 그림용) ──
let catalog = null;
const squash = (s) => String(s || "").toUpperCase().replace(/[^0-9A-Z]/g, "");
async function lookupModel() {
  productBox = null;
  const want = squash(state.model);
  if (!/^https?:$/.test(location.protocol) || want.length < 4) { refresh(); return; }
  try {
    if (!catalog) {
      const r = await fetch("/products");
      if (!r.ok) throw new Error(String(r.status));
      catalog = await r.json();
    }
    const hit = catalog.find((it) => squash(it.model) === want)
      || catalog.find((it) => squash(it.model) && (want.includes(squash(it.model)) || squash(it.model).includes(want)));
    if (hit) {
      const p = await (await fetch(`/products/${encodeURIComponent(hit.id)}`)).json();
      const page = Array.isArray(p?.body?.page_size_mm) ? p.body.page_size_mm.map(Number) : [];
      const big = (a, c) => (Number.isFinite(c) && c > (a || 0) ? c : a);
      const w = big(Number(p?.body?.width), page[0]), d = big(Number(p?.body?.depth_total), page[2]);
      if (w > 0 && d > 0 && squash(state.model) === want) productBox = { w, d };
    }
  } catch { catalog = catalog || []; }
  refresh();
}

// ── 내보내기 ──
function fileName() { return `${measurerName()}.json`; }

async function deliver(name, text) {
  const file = typeof File === "function" ? new File([text], name, { type: "application/json" }) : null;
  const touch = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
  if (touch && file && navigator.canShare && navigator.canShare({ files: [file] })) {
    try {
      await navigator.share({ files: [file], title: name });
      return `${name} 파일을 보냈어요.`;
    } catch (e) {
      if (e && e.name === "AbortError") return "보내기를 취소했어요.";
    }
  }
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const a = el("a", { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  return `${name} 파일을 내려받았어요.`;
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* 아래 방법으로 */ }
  const t = el("textarea", {});
  t.value = text;
  document.body.append(t);
  t.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  t.remove();
  return ok;
}

function ready() {
  tried = true;
  const r = refresh();
  if (r.errors.length) {
    $("out-msg").textContent = "";
    const first = $(r.errors[0].id);
    if (first) first.scrollIntoView({ behavior: "smooth", block: "center" });
    return false;
  }
  return true;
}

async function exportMeasure(copy) {
  if (!ready()) return;
  const text = toText(buildMeasure());
  $("out-msg").textContent = copy ? ((await copyText(text)) ? "측정 기록을 복사했어요." : "복사하지 못했어요. 아래 미리 보기에서 직접 골라 복사해 주세요.") : await deliver(fileName(), text);
}
async function exportSite(copy) {
  if (!ready()) return;
  const text = toText(buildSite());
  $("out-msg").textContent = copy ? ((await copyText(text)) ? "site.json 내용을 복사했어요." : "복사하지 못했어요.") : await deliver("site.json", text);
}

// ── 입력 받기 ──
function onEdit(e) {
  const t = e.target;
  if (t.dataset.bind) {
    state[t.dataset.bind] = t.value;
  } else if (t.type === "radio" && t.closest("[data-radio]")) {
    const key = t.closest("[data-radio]").dataset.radio;
    state[key] = t.value;
    if (key === "doorCount") setDoorCount(Number(t.value));
    if (key === "hasAlcove" || key === "alcoveSide") renderDoors();
  } else if (t.dataset.list) {
    const item = state[t.dataset.list][Number(t.dataset.i)];
    item[t.dataset.k] = t.value;
    if (t.dataset.list === "furniture" && t.dataset.k === "name") renderDoors();
    if (t.dataset.list === "doors" && (t.dataset.k === "opens" || t.dataset.k === "hits")) {
      if (t.dataset.k === "opens" && t.value === "끝까지") { item.hits = ""; item.hitsOther = ""; }
      renderDoors();
    }
  } else return;
  refresh();
  if (["site", "measurer", "measurerOther"].includes(t.dataset.bind || t.name)) claimKey();
}

function setDoorCount(n) {
  const names = DOOR_NAMES[n] || [];
  const old = state.doors;
  state.doors = Array.from({ length: n }, (_, i) => {
    const d = old[i] ? { ...old[i] } : newDoor(names[i] || "");
    if (!d.name.trim() || SUGGESTED.has(d.name.trim())) d.name = names[i] || d.name;
    return d;
  });
  renderDoors();
}

function init() {
  const saved = storeGet(`${STORE}current`);
  if (saved) {
    try { state = { ...blank(), ...JSON.parse(saved) }; delete state.savedAt; } catch { state = blank(); }
    ownedKey = draftKey();
  }
  if (!state.date) state.date = today();
  const form = $("form");
  form.addEventListener("input", onEdit);
  // 라디오·선택 상자도 input 이벤트가 오므로 change 에서는 모델 크기 찾기만 한다
  form.addEventListener("change", (e) => { if (e.target.id === "model") lookupModel(); });
  form.addEventListener("click", (e) => {
    const b = e.target.closest("[data-remove]");
    if (!b) return;
    state[b.dataset.remove].splice(Number(b.dataset.i), 1);
    if (b.dataset.remove === "furniture") renderFurniture(); else renderDrawers();
    renderDoors();
    refresh();
  });
  $("add-furniture").addEventListener("click", () => {
    state.furniture.push({ name: "", x: "", y: "", w: "", d: "", height: "", bottom: "" });
    renderFurniture();
    refresh();
    $(`furniture-${state.furniture.length - 1}-name`).focus();
  });
  $("add-drawer").addEventListener("click", () => {
    state.drawers.push({ name: state.drawers.length ? "" : "서랍", opens: "" });
    renderDrawers();
    refresh();
  });
  $("spot-from-alcove").addEventListener("click", () => {
    const ar = alcoveRect();
    if (!ar) return;
    const side = state.alcoveSide;
    state.spot = String(side === "왼쪽" || side === "오른쪽" ? ar[3] : side === "xy" ? (Number(state.rotation) % 180 ? ar[3] : ar[2]) : ar[2]);
    $("spot").value = state.spot;
    refresh();
  });
  $("export-measure").addEventListener("click", () => exportMeasure(false));
  $("export-site").addEventListener("click", () => exportSite(false));
  $("copy-measure").addEventListener("click", () => exportMeasure(true));
  $("copy-site").addEventListener("click", () => exportSite(true));
  $("reset").addEventListener("click", resetForm);
  $("load-draft").addEventListener("click", loadDraft);
  renderAll();
  claimKey();
  if (state.model) lookupModel();
}

init();
