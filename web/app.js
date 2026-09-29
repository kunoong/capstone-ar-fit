// 판정 결과 화면 뼈대 — examples/out 의 샘플 JSON 을 읽어 평면도와 결과를 그린다.
// 단위 mm, 좌표는 위에서 본 평면(x 오른쪽, y 아래쪽). SVG viewBox 를 mm 로 잡아 그대로 그린다.

const SAMPLE_DIR = "../examples/out/";
const CASES = ["01_빈자리", "02_옆벽_가까움", "03_식탁_앞", "04_식탁_오차안"];

// outcome → 색 등급, 글자 표식 (색만으로 구분하지 않도록 글자를 같이 쓴다)
const LEVEL = { 통과: "pass", 제한: "warn", 경계: "warn", 실패: "fail" };
const MARK = { 통과: "✓", 제한: "△", 경계: "△", 실패: "✕" };
const HINT = { 제한: "끝까지는 못 엶", 경계: "줄자로 실측 권장", 실패: "", 통과: "" };
const SEVERITY = ["통과", "제한", "경계", "실패"];
const NS = "http://www.w3.org/2000/svg";

const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, text) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}

function pathOf(coords) {
  // 좌표 목록 하나, 또는 목록의 목록(여러 조각)을 SVG path 로
  if (!coords || !coords.length) return "";
  if (Array.isArray(coords[0][0])) return coords.map(pathOf).join("");
  return "M" + coords.map(([x, y]) => `${x} ${y}`).join("L") + "Z";
}

function worst(outcomes) {
  return outcomes.reduce((a, b) => (SEVERITY.indexOf(b) > SEVERITY.indexOf(a) ? b : a), "통과");
}

function drawPlan(room, verdict) {
  const svg = $("plan");
  // 벽뿐 아니라 문이 도는 영역도 보이도록 전체 도형의 범위로 viewBox 를 잡는다
  const shapes = [room.walls, verdict.geometry.body, verdict.geometry.clearance,
    ...Object.values(verdict.geometry.sweeps ?? {}), ...Object.values(verdict.geometry.drawers ?? {})];
  const points = shapes.flat();
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const pad = 120;
  const [x0, y0] = [Math.min(...xs) - pad, Math.min(...ys) - pad];
  const [w, h] = [Math.max(...xs) + pad - x0, Math.max(...ys) + pad - y0];
  svg.setAttribute("viewBox", `${x0} ${y0} ${w} ${h}`);
  svg.replaceChildren(el("title", { id: "plan-title" }, `평면도 — ${verdict.overall}`));

  svg.append(el("path", { class: "room", d: pathOf(room.walls) }));
  for (const o of room.obstacles ?? []) {
    const [x, y, ow, oh] = o.rect;
    svg.append(el("rect", { class: "obstacle", x, y, width: ow, height: oh }));
    svg.append(el("text", { x: x + ow / 2, y: y + oh / 2 + 30 }, o.name));
  }

  const doorOutcome = {};
  for (const c of verdict.checks) {
    if (c.rule.startsWith("문 열림")) doorOutcome[c.rule.split("— ")[1]] = c.outcome;
  }
  const angles = verdict.meta?.achievable_angles ?? {};
  for (const [name, coords] of Object.entries(verdict.geometry.sweeps ?? {})) {
    const outcome = doorOutcome[name] ?? "통과";
    svg.append(el("path", { class: `sweep ${LEVEL[outcome]}`, d: pathOf(coords) }));
  }
  for (const coords of Object.values(verdict.geometry.drawers ?? {})) {
    svg.append(el("path", { class: "sweep pass", d: pathOf(coords) }));
  }
  svg.append(el("path", { class: "clearance", d: pathOf(verdict.geometry.clearance) }));
  svg.append(el("path", { class: "body", d: pathOf(verdict.geometry.body) }));

  // 문 옆에 표식과 실제 열 수 있는 각도를 글자로 적는다
  for (const [name, coords] of Object.entries(verdict.geometry.sweeps ?? {})) {
    const pts = coords;
    if (!pts.length) continue;
    const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length;
    const cy = pts.reduce((s, p) => s + p[1], 0) / pts.length;
    const outcome = doorOutcome[name] ?? "통과";
    const angle = angles[name] != null ? ` ${angles[name]}°` : "";
    svg.append(el("text", { class: `door ${LEVEL[outcome]}`, x: cx, y: cy }, `${MARK[outcome]}${angle}`));
  }
}

function drawResult(verdict) {
  const level = worst(verdict.checks.map((c) => c.outcome));
  const overall = $("overall");
  overall.className = `overall ${LEVEL[level]}`;
  overall.textContent = `${MARK[level]} ${verdict.overall}`;
  if (HINT[level]) {
    const small = document.createElement("small");
    small.textContent = HINT[level];
    overall.append(small);
  }

  const list = $("checks");
  list.replaceChildren();
  for (const c of verdict.checks) {
    const li = document.createElement("li");
    li.className = `check ${LEVEL[c.outcome]}`;
    const head = document.createElement("div");
    head.className = "head";
    head.append(Object.assign(document.createElement("span"), { textContent: c.rule }));
    head.append(Object.assign(document.createElement("span"), { textContent: `${MARK[c.outcome]} ${c.outcome}` }));
    const detail = Object.assign(document.createElement("div"), { className: "detail", textContent: c.detail });
    li.append(head, detail);
    list.append(li);
  }

  const meta = verdict.meta ?? {};
  // 판정기가 남긴 안내(meta.notes)는 판정 범위에 관한 말이라 맨 위에 진하게, 나머지는 흐리게
  const notes = [
    ...(meta.notes ?? []).map((t) => ["important", `ⓘ ${t}`]),
    ...(meta.measure_error != null ? [["", `측정 오차 ±${meta.measure_error}mm 를 반영한 판정입니다.`]] : []),
    ...(meta.defaults_used?.length ? [["", `도면에 없어 기본값 규칙으로 채운 추정값: ${meta.defaults_used.join(", ")}`]] : []),
  ];
  $("notes").replaceChildren(...notes.map(([cls, t]) => Object.assign(document.createElement("li"), { className: cls, textContent: t })));
}

async function load(name) {
  const [verdict, room] = await Promise.all(
    ["verdict", "room"].map((kind) =>
      fetch(`${SAMPLE_DIR}${kind}_${name}.json`).then((r) => {
        if (!r.ok) {
          const hint = r.status === 404 ? " — 서버를 저장소 루트(capstone-ar-fit 폴더)에서 띄웠는지 확인하세요" : "";
          throw new Error(`${kind}_${name}.json 을 읽지 못했습니다 (${r.status})${hint}`);
        }
        return r.json();
      })
    )
  );
  drawPlan(room, verdict);
  drawResult(verdict);
}

function select(name) {
  for (const b of $("cases").children) b.setAttribute("aria-pressed", String(b.dataset.name === name));
  history.replaceState(null, "", `#${encodeURIComponent(name)}`);
  load(name).catch((e) => {
    $("overall").className = "overall fail";
    $("overall").textContent = e.message;
    $("checks").replaceChildren();
  });
}

for (const name of CASES) {
  const b = document.createElement("button");
  b.dataset.name = name;
  b.textContent = name.replace(/^\d+_/, "").replaceAll("_", " ");
  b.addEventListener("click", () => select(name));
  $("cases").append(b);
}
const initial = decodeURIComponent(location.hash.slice(1));
select(CASES.includes(initial) ? initial : CASES[0]);
