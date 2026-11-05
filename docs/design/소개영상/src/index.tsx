import { Stage, Phone, Expand, Bar, Avatar, Icon, Count, States, type Act } from '../../kit'
import './arfit.css'

// Two of the cards in view say what they are; the rest are art with bars
const CARD_NAMES: Record<number, string> = { 0: 'RK80F58B1A', 2: 'RK70F49M1A' }
const CARD_KINDS: Record<number, string> = { 0: '삼성 · 4도어', 2: '삼성 · 양문형' }
// The six checks, in the order the judge runs them; the one being checked is the lane's title
const STEPS = ['크기', '설치 여유', '위 여유', '반입 경로', '왼쪽 문', '오른쪽 문'] as const

// arfit's landing-page demo, phone only, built on phone-touch. Story in three
// beats: the fridge list (context), a tap on "RM70F63M2A" expands its card
// into the model's detail the way iOS cards open (action), then "들어갈지 보기"
// checks it against the kitchen: the checks count up and both doors swing open
// on the plan (result). It loops by being put back: close, and the card folds
// back into its place in the list, so no frame is ever empty.
//
// The expanded detail is the same element as the card in the list: closed, it
// is clipped to the card's rect and its header art is slid down so only the
// bottom of the art (model and size) shows; open, the clip and the slide
// release together. Nothing swaps, so there is no seam at the hand-over.
//
// The card art is the fridge's door panel finish; the picked model's finish is
// the fridge on the plan too, so the object keeps its identity from list to plan.
//
// Real strings: 냉장고, the three model names, the size, the check being run,
// the button's labels, the count and 들어가요. Everything else is a line.

type Phase = 'idle' | 'checking' | 'done'
// step: the check being run (1..6); n: how many have passed. The count only
// moves when a check has finished, so 6 / 6 lands after the second door settles
type S = { open: boolean; phase: Phase; step: number; n: number }

const START: S = { open: false, phase: 'idle', step: 0, n: 0 }
const CHECKS = 6

// The card has equal screen-point gutters; Expand measures the current Phone.
const CARD = { x: 16, h: 132 }
const TOPS = [150, 296, 442, 588]
const PICK = 1
const REST = { x: 200, y: 300 }
const HEADER = 160

const ART = ['afm-art--beige', 'afm-art--navy', 'afm-art--charcoal', 'afm-art--sand']
const LIST_TEXT = [
  { eyebrow: 38, title: 128, sub: 44 },
  null,
  { eyebrow: 46, title: 104, sub: 52 },
  { eyebrow: 34, title: 140, sub: 40 },
]

// ---- The plan, in millimetres: the fridge in its niche between two cabinets ----
// Cropped to the fridge and the reach of its doors, so the swing fills the card
const VB = { x: 820, y: -90, w: 1560, h: 1300 }
const F = { x: 1144, w: 912, d: 697 }
const R = 456
const MAX = 108
const rad = (d: number) => (d * Math.PI) / 180
const hinge = (side: 'l' | 'r') => ({ x: side === 'l' ? F.x : F.x + F.w, y: F.d })
const tipAt = (side: 'l' | 'r', deg: number) => {
  const h = hinge(side)
  const s = side === 'l' ? 1 : -1
  return { x: h.x + s * R * Math.cos(rad(deg)), y: h.y + R * Math.sin(rad(deg)) }
}
const arcPts = (side: 'l' | 'r') => {
  const pts = []
  for (let a = 0; a <= MAX; a += 4) pts.push(tipAt(side, a))
  pts.push(tipAt(side, MAX))
  return pts.map((p) => `${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
}

function Door({ side, open }: { side: 'l' | 'r'; open: boolean }) {
  const h = hinge(side)
  const pts = arcPts(side)
  const mid = tipAt(side, MAX / 2)
  const closed = tipAt(side, 0)
  return (
    <g className="afm-door" data-open={open || undefined}>
      {/* Where the door will need room, shown before it is checked: the plan's question */}
      <path className="afm-door__ghost" d={`M${pts.join('L')}`} />
      <path className="afm-door__fill" d={`M${h.x} ${h.y}L${pts.join('L')}Z`} />
      <path className="afm-door__arc" pathLength={1} d={`M${pts.join('L')}`} />
      {/* The leaf is drawn closed along the fridge's front and turns about its hinge */}
      <line
        className="afm-door__leaf"
        x1={h.x}
        y1={h.y}
        x2={closed.x}
        y2={closed.y}
        style={{ transformOrigin: `${h.x}px ${h.y}px`, transform: `rotate(${open ? (side === 'l' ? MAX : -MAX) : 0}deg)` }}
      />
      <text className="afm-door__deg" x={h.x + (mid.x - h.x) * 0.56} y={h.y + (mid.y - h.y) * 0.56 + 30}>
        ✓ {MAX}°
      </text>
    </g>
  )
}

function Plan({ step }: { step: number }) {
  return (
    <svg className="afm-plan" viewBox={`${VB.x} ${VB.y} ${VB.w} ${VB.h}`} aria-hidden>
      {/* The navy panel finish of the card, lit the same way, so the fridge is the card's object */}
      <defs>
        <linearGradient id="afm-navy" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#3d5f9e" />
          <stop offset="0.55" stopColor="#26396a" />
          <stop offset="1" stopColor="#1a2a4d" />
        </linearGradient>
      </defs>
      <rect className="afm-plan__floor" x={VB.x} y={0} width={VB.w} height={VB.h} />
      <rect className="afm-plan__wall" x={VB.x} y={-90} width={VB.w} height={90} />
      <rect className="afm-plan__cab" x={VB.x} y={0} width={F.x - 40 - VB.x} height={600} />
      <rect className="afm-plan__cab" x={F.x + F.w + 40} y={0} width={VB.x + VB.w - F.x - F.w - 40} height={600} />
      <rect className="afm-plan__shadow" x={F.x + 14} y={26} width={F.w} height={F.d} rx={34} />
      <rect className="afm-plan__fridge" fill="url(#afm-navy)" x={F.x} y={0} width={F.w} height={F.d} rx={34} />
      <line className="afm-plan__seam" x1={F.x + F.w / 2} y1={F.d - 96} x2={F.x + F.w / 2} y2={F.d} />
      <line className="afm-plan__front" x1={F.x + 18} y1={F.d - 96} x2={F.x + F.w - 18} y2={F.d - 96} />
      {/* Its width, on the fridge, makes the navy shape read as the product seen from above */}
      <text className="afm-plan__width" x={F.x + F.w / 2} y={250}>{F.w}mm</text>
      <Door side="l" open={step >= CHECKS - 1} />
      <Door side="r" open={step >= CHECKS} />
    </svg>
  )
}

const script = async (a: Act<S>) => {
  await a.wait(1100)
  a.mark('tap')
  await a.click('card')
  a.put({ open: true })
  await a.wait(1400)
  a.mark('start')
  await a.click('start')
  a.put({ phase: 'checking' })
  // Size, clearances, height and the way in pass quickly; then each door swings,
  // and a check counts only once its door has come to rest
  for (let i = 1; i <= CHECKS; i++) {
    a.put({ step: i })
    await a.wait(i < CHECKS - 1 ? 420 : 950)
    a.put({ n: i })
  }
  await a.wait(700)
  a.mark('done')
  a.put({ phase: 'done' })
  // The payoff holds
  await a.wait(2200)
  a.mark('close')
  await a.click('close')
  a.put({ open: false })
  await a.wait(900)
  // Hidden behind the card's clip now: reset the check unseen
  await a.snap({ phase: 'idle', step: 0, n: 0 })
  // The finger lifts away; the touch style shows nothing between taps
  await a.move(REST)
  await a.wait(300)
}

export default function ArfitModels() {
  return (
    <Stage<S>
      width={400}
      height={520}
      compact={{ below: 400, width: 358, height: 520 }}
      initial={START}
      poster={{ open: true, phase: 'done', step: CHECKS, n: CHECKS }}
      script={script}
      cursor={{ at: REST, style: 'touch' }}
      className="afm"
    >
      {(s, rect, layout) => {
        const top = TOPS[PICK]
        return (
          <>
            <div className="afm-wash" />
            <Phone width={layout === 'compact' ? 326 : 300} className="afm-phone" data-open={s.open || undefined}>
              <div className="afm-list" data-back={s.open || undefined}>
                <header className="afm-head">
                  <Bar w={96} h={8} r={4} tone={3} />
                  <div className="afm-head__row">
                    <span className="afm-title">냉장고</span>
                    <Avatar name="건웅" size={36} />
                  </div>
                </header>
                {TOPS.map((y, i) =>
                  i === PICK ? (
                    <span key={i} className="afm-slot" data-target="card" style={{ top: y }} />
                  ) : (
                    <div key={i} className={`afm-card ${ART[i]}`} style={{ top: y }}>
                      <span className="afm-card__text">
                        {CARD_KINDS[i] ? <span className="afm-card__kind">{CARD_KINDS[i]}</span> : <span className="afm-line" style={{ width: LIST_TEXT[i]!.eyebrow, height: 7, opacity: 0.55 }} />}
                        {CARD_NAMES[i] ? <span className="afm-card__title">{CARD_NAMES[i]}</span> : <span className="afm-line" style={{ width: LIST_TEXT[i]!.title, height: 13 }} />}
                        <span className="afm-line" style={{ width: LIST_TEXT[i]!.sub, height: 7, opacity: 0.55 }} />
                      </span>
                    </div>
                  ),
                )}
                <nav className="afm-tabs">
                  {[0, 1, 2, 3].map((i) => (
                    <span key={i} className="afm-tab" data-on={i === 0 || undefined}>
                      <span className="afm-tab__icon" />
                      <span className="afm-tab__label" />
                    </span>
                  ))}
                </nav>
              </div>

              {/* The picked card and its detail are one element */}
              <div className="afm-press" style={{ transformOrigin: `50% ${top + CARD.h / 2}px` }}>
                <Expand className="afm-detail" open={s.open} from={rect('card')} radius={22} duration={620}>
                  <div className="afm-detail__inner" style={{ transform: `translateY(${s.open ? 0 : CARD.h - HEADER}px)` }}>
                    <div
                      className={`afm-hero ${ART[PICK]}`}
                      style={{ clipPath: s.open ? 'inset(0px 0px 0px 0px round 0px 0px 0px 0px)' : `inset(0px ${CARD.x}px 0px ${CARD.x}px round 0px 0px 22px 22px)` }}
                    >
                      <span className="afm-close" data-target="close">
                        <Icon name="close" size={14} stroke={2} />
                      </span>
                      <span className="afm-hero__text" style={{ transform: `translateX(${s.open ? 0 : CARD.x}px)` }}>
                        <span className="afm-hero__eyebrow">삼성 · 4도어</span>
                        <span className="afm-hero__title">RM70F63M2A</span>
                        <span className="afm-hero__sub">912 × 1853 × 697mm</span>
                      </span>
                    </div>
                    <div className="afm-body">
                      <div className="afm-plan-card">
                        <Plan step={s.step} />
                      </div>
                      {/* The verdict lane: what is checked, then the count, then the verdict as the headline */}
                      <div className="afm-panel">
                        <div className="afm-about" data-hide={s.phase !== 'idle' || undefined}>
                          문 열림·크기·반입, 6가지를 확인해요
                        </div>
                        <div className="afm-timer" data-show={s.phase !== 'idle' || undefined} data-done={s.phase === 'done' || undefined}>
                          <States
                            align="start"
                            className="afm-timer__head"
                            value={s.phase === 'done' ? 'done' : String(Math.max(1, s.step))}
                            states={{ ...Object.fromEntries(STEPS.map((t, i) => [String(i + 1), t])), done: '들어가요' }}
                          />
                          <span className="afm-timer__of">
                            <Count value={s.n} />
                            <span>/ {CHECKS} 항목 통과</span>
                          </span>
                        </div>
                      </div>
                      <span className="afm-start" data-target="start" data-phase={s.phase}>
                        <States
                          value={s.phase}
                          states={{
                            idle: '들어갈지 보기',
                            checking: '확인 중…',
                            done: 'AR로 보기',
                          }}
                        />
                      </span>
                      <div className="afm-intervals">
                        <Bar w={72} h={8} r={4} tone={4} />
                        {[86, 64, 92].map((w, i) => (
                          <span key={i} className="afm-interval">
                            <Bar w={w} h={8} r={4} tone={3} />
                            <Bar w={30} h={8} r={4} tone={2} />
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>
                </Expand>
              </div>
            </Phone>
          </>
        )
      }}
    </Stage>
  )
}
