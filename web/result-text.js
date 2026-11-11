// 판정 결과(verdict.json) → 결과 화면에 쓸 쉬운 말 (#59 화면 시안).
// 화면(DOM)과 상관없는 부분만 — Node 에서도 시험할 수 있게. 판정기 원문(detail)은 "자세히"로 그대로 둔다.

const SEVERITY = ["통과", "제한", "경계", "실패"];
export const LEVEL = { 통과: "pass", 제한: "warn", 경계: "warn", 실패: "fail" };

// 받침 있으면 을/이/과, 없으면 를/가/와. 숫자는 읽는 소리로(영·일·삼·육·칠·팔 은 받침), 그 밖에 한글이 아니면 둘 다
const DIGIT_FINAL = { 0: true, 1: true, 2: false, 3: true, 4: false, 5: false, 6: true, 7: true, 8: true, 9: false };
export function josa(word, withFinal, withoutFinal) {
  const last = String(word ?? "").trim().slice(-1);
  if (last in DIGIT_FINAL) return `${word}${DIGIT_FINAL[last] ? withFinal : withoutFinal}`;
  const code = last.charCodeAt(0) - 0xac00;
  if (!(code >= 0 && code <= 11171)) return `${word}${withFinal}(${withoutFinal})`;
  return `${word}${code % 28 ? withFinal : withoutFinal}`;
}

// "문 열림 — 냉장실 왼쪽" → { kind: "문", name: "냉장실 왼쪽" }
function parse(rule) {
  const [head, name] = rule.split(" — ");
  const kind = { "문 열림": "문", 서랍: "서랍", 반입: "반입" }[head] ?? head;
  return { kind, name: name ?? "" };
}

function worstOf(checks) {
  return checks.reduce((a, c) => (!a || SEVERITY.indexOf(c.outcome) > SEVERITY.indexOf(a.outcome) ? c : a), null);
}

const SHORT = {
  들어감: "들어가요",
  "들어감 — 문 제한": "들어가지만 문이 끝까지 안 열려요",
  "놓을 수는 있지만 쓸 수 없음": "놓을 수는 있지만 쓰기 불편해요",
  "안 들어감": "들어가지 않아요",
  경계: "거의 맞아요 — 한 곳만 확인해 주세요",
};

// 결과 머리: 색 등급, 짧은 판정, 큰 한 문장, 아래 설명(판정기 원문)
export function conclusion(verdict) {
  const checks = verdict?.checks ?? [];
  const worst = worstOf(checks);
  const level = LEVEL[worst?.outcome] ?? "pass";
  const label = SHORT[verdict?.overall] ?? verdict?.overall ?? "";
  if (!worst || worst.outcome === "통과") {
    const model = verdict?.meta?.model;
    return { level, label, sentence: `${model ? `${model} 냉장고가` : "냉장고가"} 이 자리에 들어가고 문도 끝까지 열려요`, sub: "" };
  }
  const others = checks.filter((c) => c !== worst && c.outcome !== "통과").length;
  const sub = [subOf(worst, verdict), others ? `이 밖에 ${others}곳을 더 봐 주세요 — 아래 항목별 결과` : ""].filter(Boolean).join(" ");
  return { level, label, sentence: sentenceOf(worst, verdict), sub };
}

// 결과 머리에 가장 크게 세울 숫자 하나 — 판정기가 준 값만 쓴다. 마땅한 숫자가 없으면 null
export function keyFigure(verdict) {
  const checks = verdict?.checks ?? [];
  const worst = worstOf(checks);
  if (!worst) return null;
  const passed = checks.filter((c) => c.outcome === "통과").length;
  if (worst.outcome === "통과") return { value: `${passed}/${checks.length}`, caption: "항목 모두 통과" };
  const { kind, name } = parse(worst.rule);
  const d = worst.detail ?? "";
  if (worst.outcome === "경계") {
    const err = Number(d.match(/측정 오차 (\d+)mm/)?.[1] ?? verdict?.meta?.measure_error);
    return Number.isFinite(err) ? { value: `±${err}mm`, caption: "재는 오차 안이라 줄자로 확인이 필요해요" } : null;
  }
  if (kind === "문") {
    const angle = worst.contact?.angle ?? verdict?.meta?.achievable_angles?.[name];
    return angle != null ? { value: `${angle}°`, caption: `${name} 문이 열리는 각도` } : null;
  }
  if (kind === "위 여유") {
    const short = d.match(/(\d+)mm 모자람/)?.[1];
    return short ? { value: `${short}mm`, caption: `${worst.limit ?? "위"} 아래로 모자라는 높이` } : null;
  }
  if (kind === "반입") {
    const margin = Number(d.match(/여유 (-\d+)mm/)?.[1]);
    return margin < 0 ? { value: `${-margin}mm`, caption: `${name}에서 모자라는 폭` } : null;
  }
  return null;
}

// 판정기 원문의 "이(가)", "와(과)" 를 앞 낱말에 맞는 조사로 — "벽와(과)" → "벽과"
export function plain(text) {
  const pairs = { "이(가)": ["이", "가"], "을(를)": ["을", "를"], "와(과)": ["과", "와"], "은(는)": ["은", "는"] };
  return String(text ?? "").replace(/(이\(가\)|을\(를\)|와\(과\)|은\(는\))/g, (mark, _m, offset, all) => {
    // 앞 글자로 고른다. "공간(뒤 50mm, 옆 50mm)이(가)" 처럼 괄호로 끝나면 괄호 앞 글자로
    const before = all.slice(0, offset).replace(/\([^()]*\)$/, "");
    const last = before.slice(-1) || "가";
    return josa(last, ...pairs[mark]).slice(last.length);
  });
}

// 결론 아래 한두 문장 — 왜 그런지와 무엇을 하면 되는지. 판정기 원문은 "판정기 원문" 접기 안에 그대로 있다
const cmOf = (mm) => Math.max(1, Math.round(mm / 10));
function subOf(c, verdict) {
  const { kind } = parse(c.rule);
  const d = c.detail ?? "";
  const border = c.outcome === "경계";
  const err = Number(d.match(/측정 오차 (\d+)mm/)?.[1] ?? verdict?.meta?.measure_error ?? 30);
  const near = d.match(/^(?:\S.*?)이\(가\) (.+?)와\(과\)/)?.[1];
  switch (kind) {
    case "본체":
      if (border) return `냉장고 옆과 ${near ? josa(near, "", "") : "벽·가구"} 사이가 ${cmOf(err)}cm도 안 돼요. 재는 오차보다 작아서, 그 사이를 줄자로 재 주세요.`;
      return `냉장고가 ${near ? josa(near, "과", "와") : "벽·가구와"} 겹쳐요. 다른 자리를 찾거나 더 작은 모델을 골라 보세요.`;
    case "설치 여유": {
      const gap = d.match(/\((뒤 \d+mm, 옆 \d+mm)\)/)?.[1];
      const want = gap ? `제조사가 띄우라는 공간(${gap})` : "제조사가 띄우라는 공간";
      return border ? `${want}이 거의 딱 맞아요. 냉장고 뒤·옆 틈을 줄자로 재 주세요.`
        : `${want}이 ${near ? josa(near, "과", "와") : "벽·가구와"} 겹쳐요. 열이 빠지지 않아 고장이 날 수 있어요.`;
    }
    case "위 여유": {
      if (border && c.need != null) return `줄자로 바닥에서 ${c.limit ?? "위 수납장"} 아랫면까지 재서 ${Math.round(c.need)}mm 넘으면 들어가요.`;
      const short = d.match(/(\d+)mm 모자람/)?.[1];
      return short ? `${c.limit ?? "위 수납장"} 아랫면이 ${cmOf(Number(short))}cm 낮아요. 키가 더 작은 모델을 찾아보세요.` : "";
    }
    case "문": {
      if (border) return "문을 끝까지 열 때 앞의 가구·벽과 아슬아슬해요. 문 앞 공간을 줄자로 재 주세요.";
      const f = c.fix;
      if (f?.move && f.mm > 0) return `${josa(f.move, "을", "를")} 약 ${Math.ceil(f.mm / 10)}cm 옮기면 끝까지 열려요.`;
      const angle = verdict?.meta?.achievable_angles?.[parse(c.rule).name];
      return angle != null && angle < 90 ? "90°도 못 열어서 칸 안의 물건을 꺼내기 어려워요." : "90°까지는 열려서 쓸 수는 있지만, 끝까지는 못 열어요.";
    }
    case "서랍":
      return border ? "서랍을 끝까지 뺄 때 앞이 아슬아슬해요. 서랍 앞 공간을 줄자로 재 주세요." : "서랍 앞에 가구·벽이 있어 끝까지 못 빼요.";
    case "반입":
      if (/문을 떼면/.test(d)) return "냉장고 문을 떼면 지나갈 수 있어요. 설치 기사와 미리 확인해 주세요.";
      return border ? "폭이 재는 오차만큼 빠듯해요. 문틀 안쪽 폭을 줄자로 다시 재 주세요." : "이 폭으로는 냉장고(운반 여유 포함)가 지나가지 못해요.";
    default:
      return plain(d);
  }
}

function sentenceOf(c, verdict) {
  const { kind, name } = parse(c.rule);
  const angle = verdict?.meta?.achievable_angles?.[name];
  const border = c.outcome === "경계";
  switch (kind) {
    case "문":
      if (border) return `${name} 문이 거의 닿아요 — 줄자로 확인해 주세요`;
      if (c.contact) return `${name} 문이 ${josa(c.contact.name, "에", "에").replace(/\(.*\)$/, "")} 닿아 ${c.contact.angle}°까지만 열려요`;
      return angle != null ? `${name} 문이 ${angle}°까지만 열려요` : `${name} 문을 끝까지 못 열어요`;
    case "서랍":
      return border ? `${name} 서랍이 거의 닿아요 — 줄자로 확인해 주세요` : `${name} 서랍을 끝까지 못 빼요`;
    case "반입":
      return border ? `${josa(name, "을", "를")} 겨우 지나가요 — 설치 기사와 확인해 주세요` : `${josa(name, "을", "를")} 지나가지 못해요`;
    case "본체":
      return border ? "냉장고 옆이 벽·가구와 거의 닿아요" : "냉장고가 이 자리에 안 들어가요";
    case "설치 여유":
      return border ? "뒤·옆 띄울 공간이 재는 오차만큼 빠듯해요" : "뒤·옆에 띄울 공간이 모자라요";
    case "위 여유": {
      const limit = c.limit ?? "위 수납장";
      return border ? `위 ${josa(limit, "과", "와")}의 틈이 재는 오차보다 작아요` : `위 ${josa(limit, "에", "에").replace(/\(.*\)$/, "")} 닿아요`;
    }
    default:
      return c.detail ?? c.rule;
  }
}

// 항목별 결과 — 이름과 결과를 쉬운 말로
export function items(verdict) {
  const angles = verdict?.meta?.achievable_angles ?? {};
  return (verdict?.checks ?? []).map((c) => {
    const { kind, name } = parse(c.rule);
    const o = c.outcome;
    const check = o === "경계" ? "줄자로 확인" : null;
    let label, short;
    switch (kind) {
      case "본체": [label, short] = ["본체가 자리에 들어가나", check ?? (o === "통과" ? "들어감" : "안 들어감")]; break;
      case "설치 여유": [label, short] = ["뒤·옆 띄울 공간", check ?? (o === "통과" ? "충분" : "모자람")]; break;
      case "위 여유": [label, short] = [`위 ${c.limit ?? "수납장·천장"} 아래 여유`, check ?? (o === "통과" ? "충분" : "모자람")]; break;
      case "문": {
        const a = angles[name];
        [label, short] = [`${name} 문`, check ?? (o === "통과" ? (a != null ? `${a}° 끝까지` : "끝까지") : a != null ? `${a}°까지` : "못 엶")];
        break;
      }
      case "서랍": [label, short] = [`${name} 서랍 빼기`, check ?? (o === "통과" ? "끝까지" : "못 뺌")]; break;
      case "반입": [label, short] = [`${name} 지나가기`, o === "경계" ? "확인 필요" : o === "통과" ? "지나감" : "못 지나감"]; break;
      default: [label, short] = [c.rule, o];
    }
    return { label, short, outcome: o, level: LEVEL[o] ?? "pass", detail: plain(c.detail) };
  });
}

// "이렇게 하면 돼요" — 판정기가 준 해결 숫자(fix)를 문장으로
const DIRECTION = { "1,0": "오른쪽", "-1,0": "왼쪽", "0,1": "아래쪽", "0,-1": "위쪽" };
export function fixes(verdict) {
  // 같은 가구를 같은 만큼 옮기면 되는 문들은 한 줄로: "… — 상단 오른쪽·하단 오른쪽 문이 끝까지 열려요"
  const byAction = new Map();
  for (const c of verdict?.checks ?? []) {
    const f = c.fix;
    if (!f?.move || !(f.mm > 0)) continue;
    const dir = DIRECTION[(f.direction ?? []).map((v) => Math.round(v)).join(",")];
    const cm = Math.round(f.mm / 10);
    const action = `${josa(f.move, "을", "를")} 냉장고에서 약 ${cm}cm 더 떨어뜨리기${dir ? ` (평면도 ${dir}으로)` : ""}`;
    const doors = byAction.get(action) ?? [];
    const name = parse(c.rule).name;
    if (!doors.includes(name)) doors.push(name);
    byAction.set(action, doors);
  }
  return [...byAction].map(([action, doors]) => `${action} — ${doors.join("·")} 문이 끝까지 열려요`);
}

// 경계일 때 "줄자로 여기만 재 주세요" — 판정기가 기준값(need, limit)을 준 항목
export function measures(verdict) {
  return (verdict?.checks ?? []).filter((c) => c.outcome === "경계" && c.need != null && c.limit)
    .map((c) => ({ rule: c.rule, need: Math.round(c.need), limit: c.limit,
      what: `바닥 → ${c.limit} 아랫면`, text: `${Math.round(c.need)}mm 넘으면 들어가요 (냉장고 높이 + 위 여유)` }));
}
