// ① 자리부터 찾기 — 자리(spot)와 찾은 목록을 다루는 계산. 화면(DOM)과 상관없는 부분만 — Node 에서도 시험할 수 있게.
// 자리는 서버(POST /fit, src/arfit/fit.py)와 같은 약속: 자리 뒷면의 가운데 점 {x, y} 와 놓는 방향 rotation(placement 와 같은 뜻).

// 평면도에 그리는 자리 상자 — 흔한 냉장고 한 대쯤의 크기. 판정에는 쓰이지 않고(제품마다 제 크기로 놓는다) 자리를 가리키는 표시다
export const SPOT_BOX = { model: "", maker: "", w: 900, d: 750, height: null };

// 뒷면을 따라가는 방향(제품의 왼쪽 → 오른쪽) — placement-data.js 의 footprint 와 같은 회전
const ALONG = { 0: [1, 0], 90: [0, 1], 180: [-1, 0], 270: [0, -1] };
export const FRONT = { 0: "아래쪽", 90: "왼쪽", 180: "위쪽", 270: "오른쪽" };

// 자리 상자의 배치(p: 뒷면 왼쪽 모서리) → 서버에 보낼 자리(뒷면 가운데)
export function backCenter(p, box = SPOT_BOX) {
  const [ux, uy] = ALONG[p.rotation];
  return { x: Math.round(p.x + (ux * box.w) / 2), y: Math.round(p.y + (uy * box.w) / 2), rotation: p.rotation };
}

// 냉장고장에 맞춘 자리 — 안쪽 벽 가운데에 뒷면을 대고 입구 쪽을 본다
export function alcoveSpot({ alcove, rect: [x, y, w, d] }) {
  switch (alcove.side) {
    case "위쪽": return { x: Math.round(x + w / 2), y, rotation: 0 };
    case "아래쪽": return { x: Math.round(x + w / 2), y: y + d, rotation: 180 };
    case "왼쪽": return { x, y: Math.round(y + d / 2), rotation: 270 };
    case "오른쪽": return { x: x + w, y: Math.round(y + d / 2), rotation: 90 };
    default: return null;
  }
}

const squash = (t) => String(t ?? "").toLowerCase().replace(/[\s_-]/g, "");

// 같은 모델이 샘플(rm70f90)과 실제 판매 모델 목록(rm70f90m2d)에 둘 다 있으면 id 가 모델명인 쪽 하나만 — 모델 검색과 같은 규칙
export function uniqueModels(items) {
  const byModel = new Map();
  for (const it of items) {
    const key = squash(it.model || it.id);
    if (!byModel.has(key) || squash(it.id) === key) byModel.set(key, it);
  }
  return [...byModel.values()];
}

export const FIT_LEVELS = [
  { level: "pass", mark: "✓", title: "들어가고 문도 열려요", short: "들어가요" },
  { level: "warn", mark: "△", title: "확인이 필요해요", short: "확인" },
  { level: "fail", mark: "✕", title: "어려워요", short: "어려워요" },
];

// 찾은 제품들을 등급별로 — 등급 안에서는 모델명 순 (서버와 같은 순서)
export function groupFit(products) {
  const groups = { pass: [], warn: [], fail: [] };
  for (const p of products) groups[p.level]?.push(p);
  for (const list of Object.values(groups)) list.sort((a, b) => a.model.localeCompare(b.model) || a.id.localeCompare(b.id));
  return groups;
}
