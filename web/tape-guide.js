// ④ 줄자 안내 — "확인"(경계) 항목마다 줄자로 무엇을 재면 되는지 한 단계씩.
// 화면(DOM)과 상관없는 부분만 — Node 에서도 시험할 수 있게. 판정은 하지 않는다: 잰 값을 방 입력에 넣고 판정기에 다시 묻는다.
// 기준값은 판정기의 3단 규칙(여유 > 오차 → 통과, −오차 ~ +오차 → 확인, 그보다 작으면 실패 — docs/02_설계.md)을 그대로 풀어 쓴 것이다.

import { TAPE_ERROR } from "./room-data.js";
import { josa } from "./result-text.js";

const SIDE_AXIS = { 위쪽: 0, 아래쪽: 0, 왼쪽: 1, 오른쪽: 1 };   // 냉장고장 폭이 놓인 축 (0 = x, 1 = y)
const mm = (v) => Math.round(v).toLocaleString("ko-KR");

// 좌표 목록(또는 여러 조각) → [최소, 최대] (axis 0 = x, 1 = y)
function extent(coords, axis) {
  const flat = Array.isArray(coords?.[0]?.[0]) ? coords.flat() : coords ?? [];
  const vs = flat.map((p) => p[axis]).filter(Number.isFinite);
  return vs.length ? [Math.min(...vs), Math.max(...vs)] : null;
}

// 판정기의 3단 규칙을 줄자 눈금(1mm)으로: 이 값 이상이면 통과, 이 값보다 작으면 실패
function thresholds(need, err) {
  return { passAt: Math.floor(need + err) + 1, failBelow: Math.ceil(need - err) };
}

function topStep(c, state) {
  const limit = c.limit;
  let assumed = null, err = TAPE_ERROR, target = null;
  if (limit === "천장") [assumed, err, target] = [state.ceiling, state.measureError, { kind: "ceiling" }];
  else {
    const o = state.obstacles.findIndex((x) => x.name === limit);
    const a = (state.alcoves ?? []).findIndex((x) => `${x.name || "냉장고장"} 위 장` === limit);
    if (o >= 0) [assumed, target] = [state.obstacles[o].bottom, { kind: "obstacle", index: o }];
    else if (a >= 0) [assumed, target] = [state.alcoves[a].top, { kind: "alcove-top", index: a }];
  }
  const { passAt, failBelow } = thresholds(c.need, err);
  return {
    key: `top:${limit}`, rule: c.rule, pic: "top", target, input: target != null,
    what: `바닥에서 ${limit} 아랫면까지`,
    where: "냉장고가 설 자리 바로 위에서, 바닥부터 위로 곧게 재 주세요.",
    assumed, passAt, failBelow, err,
    // 지금 넣은 값이 이 기준보다 커도 '확인'일 수 있다 — 스캔·눈대중으로 잰 값은 오차를 더 크게 잡기 때문. 그래서 "줄자로 재서"
    passText: `줄자로 재서 ${mm(passAt)}mm 이상이면 들어가요`,
    failText: `${mm(failBelow)}mm보다 짧으면 안 들어가요`,
    why: `냉장고 높이와 위에 띄울 공간을 더하면 ${mm(c.need)}mm예요. 줄자로 재도 ${err}mm쯤은 틀릴 수 있다고 보고 그만큼 더 잡았어요.`,
  };
}

// 냉장고가 냉장고장 안에 있고 옆 벽과 빠듯할 때 — 안쪽 폭을 잰다. 잰 뒤에는 냉장고를 장 가운데에 맞춘다
function alcoveStep(verdict, state, alcoves) {
  const zone = verdict?.geometry?.clearance;
  for (const { alcove: a, rect: [rx, ry, rw, rd] } of alcoves) {
    const axis = SIDE_AXIS[a.side];
    const along = extent(zone, axis), across = extent(zone, 1 - axis);
    if (!along || !across) continue;
    const [lo, size] = axis === 0 ? [rx, rw] : [ry, rd];
    const [olo, osize] = axis === 0 ? [ry, rd] : [rx, rw];
    if (!(across[0] < olo + osize && olo < across[1])) continue;            // 이 장 안에 놓여 있지 않다
    if (!(along[0] < lo + size && lo < along[1])) continue;
    const used = Math.min(state.measureError, a.measureError ?? state.measureError);
    if (Math.min(along[0] - lo, lo + size - along[1]) > used) continue;      // 옆은 넉넉하다 — 폭 문제가 아니다
    const need = along[1] - along[0];
    const err = TAPE_ERROR;
    const name = a.name || "냉장고장";
    return {
      key: `alcove:${name}`, pic: "width", target: { kind: "alcove-width", index: state.alcoves.indexOf(a), axis, center: (along[0] + along[1]) / 2 }, input: true,
      what: `${name} 안쪽 폭`,
      where: "한쪽 벽 안쪽에서 맞은편 벽 안쪽까지, 가장 좁은 곳을 재 주세요.",
      // 기준은 화면이 판정기에 직접 물어서 찾는다(probe) — 장 입구 모서리처럼 식 하나로 안 떨어지는 곳이 있어서
      assumed: a.width, passAt: Infinity, failBelow: -Infinity, err, probe: { lo: Math.ceil(need) - 1, hi: Math.ceil(need + 2 * state.measureError) + 4 },
      passText: "기준을 찾는 중이에요…", failText: "",
      why: `냉장고 폭과 양옆에 띄울 공간을 더하면 ${mm(need)}mm예요. 여기에 재는 오차를 더한 기준은, 폭을 조금씩 바꿔 가며 판정기에 물어서 찾았어요. 잰 값을 넣으면 냉장고를 장 가운데에 맞춰서 다시 재 봐요.`,
    };
  }
  return null;
}

function routeStep(c, state) {
  const name = c.rule.split(" — ")[1] ?? "";
  const d = c.detail ?? "";
  const index = (state.route ?? []).findIndex((r) => (r.name || { door: "문", hall: "복도", corner: "꺾이는 곳" }[r.kind]) === name);
  const r = state.route?.[index];
  const m = d.match(/좁은 쪽 (\d+) \+ 운반 여유 (\d+)/);
  if (!r || r.kind === "corner" || !m || /높이 \d+mm 에/.test(d)) {
    return { key: `route:${name}`, rule: c.rule, pic: "door", input: false, what: `${name} 안쪽 폭`,
      where: r?.kind === "corner" ? "꺾이는 곳 앞뒤 복도의 폭을 각각 재서, 들어오는 길에서 고쳐 주세요." : "문틀 안쪽 폭과 높이를 재서, 들어오는 길에서 고쳐 주세요." };
  }
  const need = Number(m[1]) + Number(m[2]);
  const err = state.measureError;
  const { passAt, failBelow } = thresholds(need, err);
  const doorless = /떼면/.test(d);
  return {
    key: `route:${name}`, rule: c.rule, pic: "door", target: { kind: "route", index }, input: true,
    what: `${name} 안쪽 폭`,
    where: r.kind === "door" ? "문짝을 활짝 열고, 문틀 안쪽에서 안쪽까지 가장 좁은 곳을 재 주세요." : "벽에서 벽까지, 가장 좁은 곳을 재 주세요.",
    assumed: r.width, passAt, failBelow, err,
    passText: `${mm(passAt)}mm 이상이면 ${doorless ? "문을 떼지 않고도 " : ""}지나가요`,
    failText: doorless ? "" : `${mm(failBelow)}mm보다 좁으면 못 지나가요`,
    why: `냉장고의 좁은 쪽 ${m[1]}mm에 손이 들어갈 ${m[2]}mm를 더하면 ${mm(need)}mm예요. 들어오는 길은 방을 잰 방법의 오차(${err}mm)만큼 더 잡아요.`,
  };
}

// 입력칸 없이 "여기를 재서 자리 정하기에서 고쳐 주세요" 로만 안내하는 항목
function infoStep(c) {
  const [head, name = ""] = c.rule.split(" — ");
  const near = (c.detail ?? "").match(/이\(가\) (.+?)와\(과\)/)?.[1];
  if (head === "문 열림") return { key: `door:${name}`, pic: "gap", input: false, what: `${name} 문 앞 공간`, where: "문을 활짝 열 때 문 끝이 지나는 자리에서 앞의 가구·벽까지 재서, 자리 정하기에서 가구 위치를 고쳐 주세요." };
  if (head === "서랍") return { key: `drawer:${name}`, pic: "gap", input: false, what: `${name} 서랍 앞 공간`, where: "냉장고 앞면에서 앞의 가구·벽까지 재서, 자리 정하기에서 가구 위치를 고쳐 주세요." };
  const who = near ?? "벽·가구";
  return { key: `gap:${who}`, pic: "gap", input: false, what: `냉장고와 ${who} 사이`,
    where: `냉장고가 설 자리에서 ${josa(who, "까지", "까지")}의 거리를 재서, 자리 정하기에서 ${who === "벽" ? "방 크기나 냉장고 자리" : "그 위치"}를 고쳐 주세요.` };
}

// verdict + 방 입력(state) + 방에 붙은 냉장고장 목록(validAlcoves) → 줄자로 잴 곳 목록 (순서대로)
export function tapeSteps(verdict, state, alcoves = []) {
  const border = (verdict?.checks ?? []).filter((c) => c.outcome === "경계");
  const steps = [];
  const add = (s) => s && !steps.some((x) => x.key === s.key) && steps.push(s);
  const tops = border.filter((c) => c.need != null && c.limit);
  tops.forEach((c) => add(topStep(c, state)));
  const topNames = new Set(tops.map((c) => c.limit));
  for (const c of border) {
    const head = c.rule.split(" — ")[0];
    if (head === "위 여유") continue;
    if (head === "반입") { add(routeStep(c, state)); continue; }
    if (head === "본체" || head === "설치 여유") {
      const near = (c.detail ?? "").match(/이\(가\) (.+?)와\(과\)/)?.[1];
      if (topNames.has(near)) continue;                       // 위 장 높이를 재면 같이 풀린다
      if (near === "벽") { const s = alcoveStep(verdict, state, alcoves); if (s) { add({ ...s, rules: ["본체", "설치 여유"] }); continue; } }
      add({ ...infoStep(c), rule: c.rule });
      continue;
    }
    if (tops.length) continue;                                // 문·서랍의 "확인"은 위 장 높이가 오차 안이라 생기기도 한다 — 먼저 그것부터
    add({ ...infoStep(c), rule: c.rule });
  }
  return steps;
}

// 잰 값을 방 입력에 넣는다. 고친 뒤 냉장고를 옮겨야 하면 { shift: [dx, dy] } 를 돌려준다. 못 찾으면 null
export function applyTape(step, value, state, rectOf) {
  const t = step.target;
  if (!t) return null;
  if (t.kind === "ceiling") state.ceiling = value;
  else if (t.kind === "obstacle" && state.obstacles[t.index]) Object.assign(state.obstacles[t.index], { bottom: value, measureError: TAPE_ERROR });
  else if (t.kind === "alcove-top" && state.alcoves?.[t.index]) Object.assign(state.alcoves[t.index], { top: value, measureError: TAPE_ERROR });
  else if (t.kind === "route" && state.route?.[t.index]) state.route[t.index].width = value;
  else if (t.kind === "alcove-width" && state.alcoves?.[t.index]) {
    const a = state.alcoves[t.index];
    Object.assign(a, { width: value, measureError: TAPE_ERROR });
    // 벽에서의 시작 위치는 그대로 두고 폭만 바꾼 뒤, 냉장고(설치 여유 포함)를 장 가운데로
    const [x, y, w, d] = rectOf(a);
    const mid = t.axis === 0 ? x + w / 2 : y + d / 2;
    const delta = Math.round(mid - t.center);
    return { shift: t.axis === 0 ? [delta, 0] : [0, delta] };
  } else return null;
  return { shift: null };
}

// 다시 판정한 결과에서 그 항목이 어떻게 됐나 → 화면에 보일 말
export function tapeOutcome(step, verdict) {
  // 이 단계가 풀려고 한 항목들 중 가장 나쁜 결과
  const rules = step.rules ?? [step.rule];
  const found = (verdict?.checks ?? []).filter((x) => rules.includes(x.rule)).map((x) => x.outcome);
  const outcome = ["실패", "경계", "제한"].find((o) => found.includes(o)) ?? "통과";
  const passWord = step.pic === "door" ? "지나가요" : "들어가요";
  if (outcome === "통과") return { level: "pass", mark: "✓", text: passWord };
  if (outcome === "실패") return { level: "fail", mark: "✕", text: step.pic === "door" ? "못 지나가요" : "안 들어가요" };
  return { level: "warn", mark: "△", text: "아직 빠듯해요" };
}
