// 판정 결과 화면 뼈대 — examples/out 의 샘플 JSON 을 읽어 평면도와 결과를 그린다.
// 단위 mm, 좌표는 위에서 본 평면(x 오른쪽, y 아래쪽). SVG viewBox 를 mm 로 잡아 그대로 그린다.

import { el, pathOf, drawVerdictShapes, renderResult } from "./verdict-view.js";

const SAMPLE_DIR = "../examples/out/";
const CASES = ["01_빈자리", "02_옆벽_가까움", "03_식탁_앞", "04_식탁_오차안"];

const $ = (id) => document.getElementById(id);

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
  drawVerdictShapes(svg, verdict);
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
  renderResult(verdict, { overall: $("overall"), checks: $("checks"), notes: $("notes") });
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
