// ② 설치 점검표 — 결과 한 장을 휴대폰용 PNG 로 (가족·설치 기사에게 보내기).
// checklistData: 판정 결과 → 점검표에 적을 내용(DOM 없이, Node 에서도 시험할 수 있게). drawChecklist: 그 내용을 캔버스에 그린다.
// 적는 것은 판정기가 준 것과 사용자가 넣은 것뿐이다 — 새로 계산한 숫자는 없다.

import { conclusion, keyFigure, items as friendlyItems, fixes } from "./result-text.js";

const MARK = { pass: "✓", warn: "△", fail: "✕" };

export function checklistData({ verdict, box, doors, state, steps = [], date = new Date() }) {
  const c = conclusion(verdict);
  const all = friendlyItems(verdict).map((it, i) => ({ ...it, route: verdict.checks[i].rule.startsWith("반입") }));
  const size = verdict?.meta?.product_size;
  return {
    product: {
      kind: [box.maker || "제조사 모름", doors ? `${doors}도어` : ""].filter(Boolean).join(" · "),
      model: box.model,
      size: `폭 ${Math.round(size?.width ?? box.w)} × 높이 ${size?.height != null ? Math.round(size.height) : box.height ?? "모름"} × 깊이 ${Math.round(size?.depth ?? box.d)}mm`,
    },
    verdict: { level: c.level, mark: MARK[c.level], label: c.label.split(" — ")[0], sentence: c.sentence, sub: c.sub.replace(/ ?이 밖에 \d+곳을 더 봐 주세요 — 아래 항목별 결과$/, "") },
    figure: keyFigure(verdict),
    items: all.filter((it) => !it.route).map(({ label, short, level }) => ({ label, short, level, mark: MARK[level] })),
    route: all.filter((it) => it.route).map(({ label, short, level }) => ({ label, short, level, mark: MARK[level] })),
    fixes: fixes(verdict),
    tapes: steps.map((s) => ({ what: s.what, where: s.where, pass: s.input && Number.isFinite(s.passAt) ? s.passText : "", assumed: s.input && s.assumed != null ? `지금 넣은 값 ${Math.round(s.assumed).toLocaleString("ko-KR")}mm` : "" })),
    room: `방 ${state.width} × ${state.depth}mm${state.ceiling != null ? ` · 천장 ${state.ceiling}mm` : ""} · 재는 오차 ±${state.measureError}mm`,
    date: `${date.getFullYear()}. ${date.getMonth() + 1}. ${date.getDate()}.`,
    stamp: `${date.getFullYear()}${String(date.getMonth() + 1).padStart(2, "0")}${String(date.getDate()).padStart(2, "0")}`,
  };
}

// 밝은 화면의 토큰 값을 읽는다 — 보내는 종이는 어두운 화면에서 만들어도 밝게
function readTokens() {
  const root = document.documentElement;
  const before = root.dataset.theme;
  root.dataset.theme = "light";
  const cs = getComputedStyle(root);
  const names = ["bg", "card", "fg", "muted", "line", "field", "tick", "on-fg", "pass", "pass-bg", "warn", "warn-bg", "fail", "fail-bg", "on-verdict", "font", "font-display", "font-num"];
  const t = Object.fromEntries(names.map((n) => [n, cs.getPropertyValue(`--${n}`).trim()]));
  if (before === undefined) delete root.dataset.theme;
  else root.dataset.theme = before;
  // var(--font) 처럼 다른 토큰을 가리키는 값은 풀어 준다
  for (const k of ["font-display", "font-num"]) if (!t[k] || t[k].includes("var(")) t[k] = t.font;
  return t;
}

const W = 1080, PAD = 64, INNER = W - PAD * 2;

// 낱말 단위로 줄을 나눈다(한글은 띄어쓰기에서만). 한 낱말이 너무 길면 글자 단위로
function wrap(ctx, text, maxWidth) {
  const lines = [];
  let line = "";
  for (const word of String(text).split(/\s+/).filter(Boolean)) {
    const next = line ? `${line} ${word}` : word;
    if (ctx.measureText(next).width <= maxWidth) { line = next; continue; }
    if (line) lines.push(line);
    line = word;
    while (ctx.measureText(line).width > maxWidth) {
      let n = line.length - 1;
      while (n > 1 && ctx.measureText(line.slice(0, n)).width > maxWidth) n--;
      lines.push(line.slice(0, n));
      line = line.slice(n);
    }
  }
  if (line) lines.push(line);
  return lines;
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

// 한 번은 높이만 재고(paint=false), 한 번은 그린다 — 내용 길이에 따라 종이 길이가 달라진다
function layout(ctx, d, t, paint) {
  const font = (weight, size, family = t.font) => { ctx.font = `${weight} ${size}px ${family}`; };
  const text = (s, x, y, color, align = "left") => { if (!paint) return; ctx.fillStyle = color; ctx.textAlign = align; ctx.textBaseline = "alphabetic"; ctx.fillText(s, x, y); };
  const fill = (color, x, y, w, h, r = 0) => { if (!paint) return; ctx.fillStyle = color; roundRect(ctx, x, y, w, h, r); ctx.fill(); };
  const para = (s, x, y, maxWidth, lineHeight, color) => { const lines = wrap(ctx, s, maxWidth); lines.forEach((l, i) => text(l, x, y + i * lineHeight, color)); return lines.length * lineHeight; };
  const V = { pass: [t.pass, t["pass-bg"]], warn: [t.warn, t["warn-bg"]], fail: [t.fail, t["fail-bg"]] };
  let y = 0;
  fill(t.bg, 0, 0, W, 99999);

  // 머리 — 로고(곱자 모서리에 놓인 네모), 이름, 문서 이름, 눈금
  y = 72;
  if (paint) {
    fill(t.fg, PAD, y, 72, 72, 18);
    ctx.strokeStyle = t["on-fg"]; ctx.lineCap = "round"; ctx.lineJoin = "round";
    const k = 72 / 32, px = (v) => PAD + v * k, py = (v) => y + v * k;
    ctx.lineWidth = 2.4 * k; ctx.beginPath(); ctx.moveTo(px(9), py(7)); ctx.lineTo(px(9), py(23)); ctx.lineTo(px(25), py(23)); ctx.stroke();
    ctx.lineWidth = 1.6 * k; ctx.beginPath();
    for (const [a, b, c2, e] of [[9, 11.5, 11.6, 11.5], [9, 16, 11.6, 16], [13.5, 23, 13.5, 20.4], [18, 23, 18, 20.4], [22.5, 23, 22.5, 20.4]]) { ctx.moveTo(px(a), py(b)); ctx.lineTo(px(c2), py(e)); }
    ctx.stroke();
    fill(t["on-fg"], px(14.5), py(8), 9.5 * k, 10.5 * k, 2 * k);
  }
  font(800, 50, t["font-display"]); text("재봄", PAD + 92, y + 54, t.fg);
  font(600, 30); text("설치 점검표", W - PAD, y + 34, t.muted, "right");
  font(500, 26, t["font-num"]); text(`${d.date} 기준`, W - PAD, y + 70, t.muted, "right");
  y += 72 + 36;
  if (paint) { ctx.fillStyle = t.tick; for (let x = PAD; x <= W - PAD; x += 18) ctx.fillRect(x, y, 2, (x - PAD) % 90 === 0 ? 20 : 11); ctx.fillStyle = t.fg; ctx.fillRect(PAD, y - 4, INNER, 4); }
  y += 56;

  // 고른 냉장고
  fill(t.fg, PAD, y, INNER, 216, 28);
  font(600, 28); text(d.product.kind, PAD + 40, y + 60, t["on-fg"]);
  font(800, 62, t["font-num"]); text(d.product.model, PAD + 40, y + 132, t["on-fg"]);
  font(500, 30, t["font-num"]); text(d.product.size, PAD + 40, y + 182, t["on-fg"]);
  y += 216 + 28;

  // 결론 — 표시와 낱말, 핵심 숫자, 한 문장
  const [vc, vbg] = V[d.verdict.level];
  const top = y;
  const measureVerdict = (yy, draw) => {
    const keep = paint; paint = draw && keep;
    let h = 48;
    font(600, 28); text("재 보니", PAD + 40, yy + h + 10, t.muted); h += 34;
    if (paint) { ctx.fillStyle = vc; ctx.beginPath(); ctx.arc(PAD + 40 + 30, yy + h + 36, 30, 0, Math.PI * 2); ctx.fill(); }
    font(800, 34); text(d.verdict.mark, PAD + 40 + 30, yy + h + 48, t["on-verdict"], "center");
    font(800, 54, t["font-display"]); text(d.verdict.label, PAD + 40 + 78, yy + h + 55, vc); h += 84;
    if (d.figure) {
      font(800, 132, t["font-num"]); text(d.figure.value, PAD + 36, yy + h + 122, vc); h += 140;
      font(600, 30); h += para(d.figure.caption, PAD + 40, yy + h + 32, INNER - 80, 42, t.muted) + 8;
    }
    font(700, 40); h += 20 + para(d.verdict.sentence, PAD + 40, yy + h + 56, INNER - 80, 56, t.fg);
    if (d.verdict.sub) { font(400, 30); h += 12 + para(d.verdict.sub, PAD + 40, yy + h + 44, INNER - 80, 46, t.muted); }
    paint = keep;
    return h + 44;
  };
  const vh = measureVerdict(top, false);
  fill(vbg, PAD, top, INNER, vh, 28);
  measureVerdict(top, true);
  y += vh + 20;

  const section = (title) => { y += 36; font(800, 36, t["font-display"]); text(title, PAD, y + 36, t.fg); y += 64; };
  const rows = (list) => {
    list.forEach((it, i) => {
      if (i && paint) { ctx.fillStyle = t.line; ctx.fillRect(PAD, y, INNER, 2); }
      font(700, 30); const right = `${it.mark} ${it.short}`; const rw = ctx.measureText(right).width;
      text(right, W - PAD, y + 54, V[it.level][0], "right");
      font(500, 30); const h = para(it.label, PAD, y + 54, INNER - rw - 32, 44, t.fg);
      y += Math.max(h, 44) + 40;
    });
  };
  const numbered = (list, badge, render) => {
    list.forEach((it, i) => {
      const yy = y;
      const h = render(it, PAD + 28 + 56 + 20, yy + 28, INNER - 28 - 56 - 20 - 28, false);
      fill(t.card, PAD, yy, INNER, h + 56, 24);
      if (paint) { ctx.strokeStyle = t.line; ctx.lineWidth = 2; roundRect(ctx, PAD, yy, INNER, h + 56, 24); ctx.stroke(); }
      fill(badge, PAD + 28, yy + 28, 56, 56, 16);
      font(800, 30); text(String(i + 1), PAD + 28 + 28, yy + 28 + 39, badge === t.fg ? t["on-fg"] : t["on-verdict"], "center");
      render(it, PAD + 28 + 56 + 20, yy + 28, INNER - 28 - 56 - 20 - 28, true);
      y += h + 56 + 16;
    });
  };
  const block = (lines) => (it, x, yy, w, draw) => {
    const keep = paint; paint = draw && keep;
    let h = 0;
    for (const [weight, size, lh, color, get, family] of lines) {
      const s = get(it);
      if (!s) continue;
      font(weight, size, family);
      h += para(s, x, yy + h + size, w, lh, color);
      h += 6;
    }
    paint = keep;
    return Math.max(h, 56);
  };

  if (d.items.length) { section("항목별 결과"); rows(d.items); }
  if (d.route.length) { section("들어오는 길"); rows(d.route); }
  if (d.fixes.length) { section("이렇게 하면 돼요"); numbered(d.fixes, t.fg, block([[500, 32, 46, t.fg, (s) => s]])); }
  if (d.tapes.length) {
    section("줄자로 잴 곳");
    numbered(d.tapes, t.warn, block([[700, 32, 46, t.fg, (s) => s.what], [400, 28, 42, t.muted, (s) => s.where], [700, 30, 44, t.pass, (s) => (s.pass ? `✓ ${s.pass}` : ""), t["font-num"]], [500, 28, 42, t.muted, (s) => s.assumed, t["font-num"]]]));
  }

  // 꼬리 — 무엇으로 잰 결과인지
  y += 28;
  if (paint) { ctx.fillStyle = t.line; ctx.fillRect(PAD, y, INNER, 2); }
  y += 30;
  font(500, 26, t["font-num"]); y += para(d.room, PAD, y + 26, INNER, 40, t.muted);
  font(400, 26); y += 8 + para("넣어 주신 방 크기와 제조사 설치 도면으로 재 본 결과예요. 설치 전에 줄자로 한 번 더 확인해 주세요.", PAD, y + 26, INNER, 40, t.muted);
  return y + 72;
}

// 점검표 내용 → { canvas, blob, name }. 글꼴이 준비된 뒤에 그린다
export async function drawChecklist(data) {
  const t = readTokens();
  const family = t.font.split(",")[0].trim();
  await Promise.all([400, 500, 600, 700, 800].map((w) => document.fonts.load(`${w} 32px ${family}`, "재봄 123").catch(() => null)));
  const probe = document.createElement("canvas").getContext("2d");
  const height = Math.ceil(layout(probe, data, t, false));
  const canvas = Object.assign(document.createElement("canvas"), { width: W, height });
  layout(canvas.getContext("2d"), data, t, true);
  const blob = await new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("이미지를 만들지 못했어요"))), "image/png"));
  const safe = String(data.product.model).replace(/[^\w가-힣-]+/g, "_");
  return { canvas, blob, name: `재봄-점검표-${safe}-${data.stamp}.png` };
}
