// verdict.json 을 그리는 부분 — 판정 결과 화면(app.js)과 방 입력 · 배치 화면(room.js)이 같이 쓴다.
// 단위 mm, 좌표는 위에서 본 평면(x 오른쪽, y 아래쪽).

// outcome → 색 등급, 글자 표식 (색만으로 구분하지 않도록 글자를 같이 쓴다)
export const LEVEL = { 통과: "pass", 제한: "warn", 경계: "warn", 실패: "fail" };
export const MARK = { 통과: "✓", 제한: "△", 경계: "△", 실패: "✕" };
const HINT = { 제한: "끝까지는 못 엶", 경계: "줄자로 실측 권장", 실패: "", 통과: "" };
const SEVERITY = ["통과", "제한", "경계", "실패"];
const NS = "http://www.w3.org/2000/svg";

export function el(tag, attrs = {}, text) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}

export function pathOf(coords) {
  // 좌표 목록 하나, 또는 목록의 목록(여러 조각)을 SVG path 로
  if (!coords || !coords.length) return "";
  if (Array.isArray(coords[0][0])) return coords.map(pathOf).join("");
  return "M" + coords.map(([x, y]) => `${x} ${y}`).join("L") + "Z";
}

function worst(outcomes) {
  return outcomes.reduce((a, b) => (SEVERITY.indexOf(b) > SEVERITY.indexOf(a) ? b : a), "통과");
}

// 판정기가 계산한 도형 — 문이 도는 영역(결과 색), 서랍, 설치 여유, 본체(body 가 참일 때), 문 옆 표식·각도
// swings=false 면 문 열림(경첩·호)은 빼고 그린다 — 평면도에서는 냉장고 그림 위에 따로 얹는다(drawDoorSwings)
export function drawVerdictShapes(parent, verdict, { body = true, swings = true } = {}) {
  const doorOutcome = {};
  for (const c of verdict.checks) {
    if (c.rule.startsWith("문 열림")) doorOutcome[c.rule.split("— ")[1]] = c.outcome;
  }
  const angles = verdict.meta?.achievable_angles ?? {};
  const sweeps = verdict.geometry.sweeps ?? {};
  const doors = verdict.geometry.doors ?? {};
  for (const [name, coords] of Object.entries(sweeps)) {
    if (doors[name]) continue;  // 경첩·호가 있으면 도면처럼 그린다(아래). 예전 판정 결과만 영역으로
    const outcome = doorOutcome[name] ?? "통과";
    parent.append(el("path", { class: `sweep ${LEVEL[outcome]}`, d: pathOf(coords) }));
  }
  if (swings) drawDoorSwings(parent, verdict);
  for (const coords of Object.values(verdict.geometry.drawers ?? {})) {
    parent.append(el("path", { class: "sweep pass", d: pathOf(coords) }));
  }
  parent.append(el("path", { class: "clearance", d: pathOf(verdict.geometry.clearance) }));
  if (body) parent.append(el("path", { class: "body", d: pathOf(verdict.geometry.body) }));

  // 문 옆에 표식과 실제 열 수 있는 각도를 글자로 적는다 — 호가 있으면 열린 범위 가운데, 경첩에서 반지름 0.55 지점
  const seen = new Set();
  for (const [name, pts] of Object.entries(sweeps)) {
    if (!pts.length) continue;
    const outcome = doorOutcome[name] ?? "통과";
    const angle = angles[name] != null ? ` ${angles[name]}°` : "";
    let [cx, cy] = [pts.reduce((s, p) => s + p[0], 0) / pts.length, pts.reduce((s, p) => s + p[1], 0) / pts.length];
    const d = doors[name];
    if (d) {
      const k = Math.max(1, Math.round(d.arc.filter((_, i) => d.angles[i] <= d.reach).length / 2)) - 1;
      [cx, cy] = [d.hinge[0] + (d.arc[k][0] - d.hinge[0]) * 0.55, d.hinge[1] + (d.arc[k][1] - d.hinge[1]) * 0.55];
      // 4도어처럼 위·아래 문이 평면에서 겹치면 글자는 한 번만
      const key = `${d.hinge}|${d.reach}`;
      if (seen.has(key)) continue;
      seen.add(key);
    }
    parent.append(el("text", { class: `door ${LEVEL[outcome]}`, x: cx, y: cy }, `${MARK[outcome]}${angle}`));
  }
}

export function drawDoorSwings(parent, verdict) {
  const outcome = {};
  for (const c of verdict.checks) if (c.rule.startsWith("문 열림")) outcome[c.rule.split("— ")[1]] = c.outcome;
  Object.entries(verdict.geometry.doors ?? {}).forEach(([name, d], k) => drawDoorSwing(parent, d, LEVEL[outcome[name] ?? "통과"], k));
}

// 도면식 문 열림 — 열 수 있는 데까지 연한 부채꼴과 호, 그 각도에 선 문짝. 끝까지 못 열면 남은 호는 점선
function drawDoorSwing(parent, d, level, k = 0) {
  const upto = d.angles.findLastIndex((a) => a <= d.reach);
  const open = d.arc.slice(0, upto + 1);
  const rest = d.arc.slice(Math.max(upto, 0));
  const line = (pts) => pts.map(([x, y], i) => `${i ? "L" : "M"}${x} ${y}`).join("");
  // 이 문이 돌아서 갈 방향(시계·반시계): 닫힌 문짝에서 열린 문짝으로의 회전 부호
  const [hx, hy] = d.hinge, [cx, cy] = d.arc[0], [ox, oy] = (open.at(-1) ?? d.arc[0]);
  const turn = Math.sign((cx - hx) * (oy - hy) - (cy - hy) * (ox - hx)) || 1;
  const g = el("g", { class: `swing ${level}`, style: `--k: ${k}; --from: rotate(${-turn * d.reach}deg)` });
  // 문이 끝까지 열 때 지나갈 자리 — 판정 전에도 보이는 평면도의 질문
  g.append(el("path", { class: "swing-ghost", d: line(d.arc) }));
  if (open.length > 1) {
    g.append(el("path", { class: "swing-fill", d: `M${d.hinge[0]} ${d.hinge[1]}${line(open).replace("M", "L")}Z` }));
    g.append(el("path", { class: "swing-arc", d: line(open), pathLength: 1 }));
  }
  if (rest.length > 1 && d.reach < d.max) g.append(el("path", { class: "swing-rest", d: line(rest) }));
  const tip = open.at(-1) ?? d.arc[0];
  g.append(el("line", { class: "swing-leaf", x1: d.hinge[0], y1: d.hinge[1], x2: tip[0], y2: tip[1], style: `transform-origin: ${hx}px ${hy}px` }));
  g.append(el("circle", { class: "swing-hinge", cx: d.hinge[0], cy: d.hinge[1], r: 16 }));
  parent.append(g);
}

// 결과 글 — 전체 판정, 항목별 판정과 이유, 안내
export function renderResult(verdict, { overall, checks, notes }) {
  const level = worst(verdict.checks.map((c) => c.outcome));
  const meta = verdict.meta ?? {};
  overall.className = `overall ${LEVEL[level]}`;
  overall.textContent = `${MARK[level]} ${verdict.overall}`;
  if (HINT[level]) overall.append(Object.assign(document.createElement("small"), { textContent: HINT[level] }));
  // 도면에 없어 규칙으로 채운 값이 있으면 판정 옆에 바로 보이게
  if (meta.defaults_used?.length) {
    overall.append(Object.assign(document.createElement("span"), {
      className: "badge", textContent: "추정값 포함", title: meta.defaults_used.join(", "),
    }));
  }

  checks.replaceChildren();
  for (const c of verdict.checks) {
    const li = document.createElement("li");
    li.className = `check ${LEVEL[c.outcome]}`;
    const head = document.createElement("div");
    head.className = "head";
    head.append(Object.assign(document.createElement("span"), { textContent: c.rule }));
    head.append(Object.assign(document.createElement("span"), { textContent: `${MARK[c.outcome]} ${c.outcome}` }));
    const detail = Object.assign(document.createElement("div"), { className: "detail", textContent: c.detail });
    li.append(head, detail);
    checks.append(li);
  }

  // 판정기가 남긴 안내(meta.notes)는 판정 범위에 관한 말이라 맨 위에 진하게, 나머지는 흐리게
  const lines = [
    ...(meta.notes ?? []).map((t) => ["important", `ⓘ ${t}`]),
    ...(meta.measure_error != null ? [["", `측정 오차 ±${meta.measure_error}mm 를 반영한 판정입니다.`]] : []),
    ...(meta.defaults_used?.length ? [["", `도면에 없어 기본값 규칙으로 채운 추정값: ${meta.defaults_used.join(", ")}`]] : []),
  ];
  notes.replaceChildren(...lines.map(([cls, t]) => Object.assign(document.createElement("li"), { className: cls, textContent: t })));
}

// AR 링크 아래 안내 — AR 에 무엇이 나오고 무엇이 안 나오는지, 이 판정에서 AR 이 판정과 달라 보일 수 있는 곳
const BODY_RULES = ["본체", "설치 여유", "위 여유"];
export function arNotes(verdict) {
  const notes = [
    "AR 에는 냉장고(본체·설치 여유·위 여유 중 가장 나쁜 결과 색), 설치 여유(바닥 띠), 문이 도는 영역·서랍(바닥 판)이 나옵니다. "
    + "반입 경로·방 벽·가구는 나오지 않습니다. 냉장고 앞면이 나를 보게 놓이니, 실제 자리에 맞춰 끌고 돌리세요.",
  ];
  if (verdict?.meta?.product_size && verdict.meta.product_size.height == null) {
    notes.push("이 제품은 도면에 높이가 없어 AR 상자를 1.8m 로 그립니다 — 실제 높이와 다를 수 있습니다.");
  }
  const checks = verdict?.checks ?? [];
  const bodyWorst = worst(checks.filter((c) => BODY_RULES.includes(c.rule)).map((c) => c.outcome));
  const route = checks.filter((c) => c.rule.startsWith("반입") && (c.outcome === "실패" || c.outcome === "경계"));
  if (route.length && bodyWorst === "통과") {
    notes.push(`${route.map((c) => c.rule.replace("반입 — ", "")).join("·")}에서 막혀 판정은 "${verdict.overall}" 이지만, `
      + "AR 상자는 놓인 자리만 보여 줘서 흰색입니다.");
  }
  return notes;
}
