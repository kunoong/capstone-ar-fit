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
export function drawVerdictShapes(parent, verdict, { body = true } = {}) {
  const doorOutcome = {};
  for (const c of verdict.checks) {
    if (c.rule.startsWith("문 열림")) doorOutcome[c.rule.split("— ")[1]] = c.outcome;
  }
  const angles = verdict.meta?.achievable_angles ?? {};
  const sweeps = verdict.geometry.sweeps ?? {};
  for (const [name, coords] of Object.entries(sweeps)) {
    const outcome = doorOutcome[name] ?? "통과";
    parent.append(el("path", { class: `sweep ${LEVEL[outcome]}`, d: pathOf(coords) }));
  }
  for (const coords of Object.values(verdict.geometry.drawers ?? {})) {
    parent.append(el("path", { class: "sweep pass", d: pathOf(coords) }));
  }
  parent.append(el("path", { class: "clearance", d: pathOf(verdict.geometry.clearance) }));
  if (body) parent.append(el("path", { class: "body", d: pathOf(verdict.geometry.body) }));

  // 문 옆에 표식과 실제 열 수 있는 각도를 글자로 적는다
  for (const [name, pts] of Object.entries(sweeps)) {
    if (!pts.length) continue;
    const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length;
    const cy = pts.reduce((s, p) => s + p[1], 0) / pts.length;
    const outcome = doorOutcome[name] ?? "통과";
    const angle = angles[name] != null ? ` ${angles[name]}°` : "";
    parent.append(el("text", { class: `door ${LEVEL[outcome]}`, x: cx, y: cy }, `${MARK[outcome]}${angle}`));
  }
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
