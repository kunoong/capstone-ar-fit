# 추출기 — 도면에서 치수와 문 정보 뽑기

## 시험 세트 (5장, 2026-09-28)

| 문서 | 제조사 | 시장 | 형식 | 단위 |
|---|---|---|---|---|
| rf85 | 삼성 | 한국 | 결과형 그림 (JPG) | mm |
| S836 | LG | 한국 | 재료형 그림 4장 (PNG) | mm |
| T875 | LG | 한국 | 재료형 그림 4장 (PNG) | mm |
| rf261 | 삼성 | 미국 | Will It Fit 도면 (PDF) | 인치 |
| lfxs | LG | 미국 | 사양서 표 (PDF) | 인치 |

도면은 제조사 저작물이라 저장소에 올리지 않는다. `python fetch.py` 로 `fixtures/raw/` 에 내려받는다(git 제외).

## 뽑는 칸

| 묶음 | 칸 |
|---|---|
| 치수 | width, height, depth_total(손잡이 포함), depth_body(손잡이 제외), depth_without_door |
| 문·개폐 | depth_open90, width_open_max, width_open90, open_angle_max(문별), door_thickness, door_side_protrusion_max, side_clearance_open90, depth_open_unspecified, door_front_protrusion_open90, depth_open_at_angle |
| 문 구성 | door_layout, door_widths |
| 여유 공간 | rear_clearance, top_clearance, side_clearance, drawer_pullout |

도면에 없는 칸은 `null`. **각도가 적혀 있지 않은 "문 열린 깊이"는 `depth_open90` 이 아니라 `depth_open_unspecified` 에 넣는다.** 이번 시험에서 이걸 틀렸다(`docs/09_로그.md`).

## 추출 프롬프트

Claude 채팅창에 도면을 올리고 아래를 붙이면 된다. 결과 JSON 을 `runs/<날짜>_<모델>/` 에 문서별로 저장한 뒤 채점한다.

```
이 냉장고 설치 도면에서 아래 칸의 값을 JSON으로 뽑아 줘.
- 도면에 적힌 숫자만 쓰고, 계산하거나 추측하지 마. 없으면 null.
- 단위는 도면 그대로(mm 또는 인치). 분수는 "35 3/4" 처럼 문자열로.
- 각도가 적혀 있지 않은 "문 열린 깊이"는 depth_open_unspecified 에 넣고 depth_open90 은 null.
- 문이 여러 개면 open_angle_max 는 {"문 이름": 각도} 형태로 (예: {"상단 오른쪽": 135, "하단 오른쪽": 145}).
  문 이름에 왼쪽/오른쪽, 상단/하단을 넣어. 경첩 방향과 문 구성을 이 이름으로 판단한다.
- door_layout 은 그림을 보고 다음 중 하나로: "좌우 2문", "상하 좌우 4문", "상 좌우 2문 + 하 서랍", "양문형",
  "1문 왼쪽 경첩", "1문 오른쪽 경첩", "상하 1문씩 왼쪽 경첩", "상하 1문씩 오른쪽 경첩". 모르면 null.
- 문 폭이 따로 적혀 있으면 door_widths 에 [왼쪽, 오른쪽].
- 문 90° 때 문 끝이 문 앞면보다 튀어나온 길이만 적혀 있으면 door_front_protrusion_open90 (전체 깊이는 depth_open90).
- 90° 가 아닌 각도로 연 전체 깊이는 depth_open_at_angle 에 {"angle": 각도, "depth": 깊이}.
- 확신이 낮은 값은 note 에 이유를 적어.
칸: doc, maker, unit, width, height, depth_total, depth_body, depth_without_door,
depth_open90, width_open_max, width_open90, open_angle_max, door_thickness,
door_side_protrusion_max, side_clearance_open90, depth_open_unspecified,
door_front_protrusion_open90, depth_open_at_angle, door_layout, door_widths,
rear_clearance, top_clearance, side_clearance, drawer_pullout, note
```

## product.json 으로 바꾸기

```bash
python to_product.py runs/2026-09-28_claude_blind      # → products/<문서>.json
```

추출 칸을 판정기가 먹는 모양(`docs/02_설계.md` 의 product.json)으로 바꾼다. 인치는 mm 로, 분수 문자열도 읽는다.
도면에 없어서 추정한 것은 전부 `provenance.defaults_used` 에 남긴다.

- 문 구성: 각도가 이름과 함께 오면 그대로, 목록이면 좌우 2문(메모에 상단·하단이 있으면 상하 2단 × 좌우), 없으면 좌우 2문
- 문 폭: 도면에 없으면 본체 폭의 절반
- 최대 돌출: 없고 최대 폭이 있으면 `(최대 폭 − 본체 폭) / 2`
- **말이 안 되는 90° 깊이는 판정에서 뺀다.** 90° 깊이가 `문 뺀 깊이 + 문 폭 × 0.7` 보다 작으면
  90° 값일 수 없다고 보고 `unused.depth_open90_rejected` 로 옮긴다. 1주차 시험에서 틀렸던 LG 사양서 값(36⅞″)이
  이 검사에 걸린다 — 추출 실수가 판정으로 번지는 것을 막는 장치다.

## 채점

```bash
python score.py runs/2026-09-28_claude_blind
```

칸 단위로 맞음/틀림을 센다. 허용 오차는 1.6mm(1/16인치). 정답에 없는 칸에 값을 넣으면 "엉뚱한 칸"으로 따로 센다.

## 정답표(`fixtures/gold.json`)는 어떻게 만들었나

- **미국 PDF 2장** — 문서 안의 글자 층을 프로그램으로 뽑아 정답으로 썼다. 추출한 눈과 독립적이다.
- **한국 그림 3장** — 글자 층이 없다. 추출 결과와 **OCR(EasyOCR)의 판독이 숫자 하나까지 일치**하는 것을 확인했다.
  다만 숫자를 어느 칸에 넣을지(뜻)는 사람이 판단한 것이라 **`human_checked` 가 아직 거짓**이다. 두 사람이 도면을 보고 확인해야 한다.

## 발견한 함정

| 함정 | 어디서 | 대응 |
|---|---|---|
| "DOOR" 가 **"D00R"**(숫자 0)로 적혀 있음 | 삼성 미국 도면 글자 층 | 글자 검색에 기대지 말 것 |
| "29¼" 가 **"291" + "/4"** 로 쪼개져 있음 | 삼성 미국 도면 글자 층 | 단순히 읽으면 291인치가 됨 |
| "143°" 를 **"1439"** 로 읽음 | OCR | 각도 뒤의 ° 를 숫자로 착각. 각도 칸은 0~180 범위 검사 |
| "Total with Door Open" 에 **각도가 없음** | LG 미국 사양서 | 90° 값으로 넣으면 필요한 공간을 약 20cm 적게 잡음 |
