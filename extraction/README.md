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
| 문·개폐 | depth_open90, width_open_max, width_open90, open_angle_max(문별), door_thickness, door_side_protrusion_max, side_clearance_open90, depth_open_unspecified |
| 여유 공간 | rear_clearance, top_clearance, side_clearance, drawer_pullout |

도면에 없는 칸은 `null`. **각도가 적혀 있지 않은 "문 열린 깊이"는 `depth_open90` 이 아니라 `depth_open_unspecified` 에 넣는다.** 이번 시험에서 이걸 틀렸다(`docs/09_로그.md`).

## 추출 프롬프트

Claude 채팅창에 도면을 올리고 아래를 붙이면 된다. 결과 JSON 을 `runs/<날짜>_<모델>/` 에 문서별로 저장한 뒤 채점한다.

```
이 냉장고 설치 도면에서 아래 칸의 값을 JSON으로 뽑아 줘.
- 도면에 적힌 숫자만 쓰고, 계산하거나 추측하지 마. 없으면 null.
- 단위는 도면 그대로(mm 또는 인치). 분수는 "35 3/4" 처럼 문자열로.
- 각도가 적혀 있지 않은 "문 열린 깊이"는 depth_open_unspecified 에 넣고 depth_open90 은 null.
- 문이 여러 개면 open_angle_max 는 문별 목록.
- 확신이 낮은 값은 note 에 이유를 적어.
칸: doc, maker, unit, width, height, depth_total, depth_body, depth_without_door,
depth_open90, width_open_max, width_open90, open_angle_max, door_thickness,
door_side_protrusion_max, side_clearance_open90, depth_open_unspecified,
rear_clearance, top_clearance, side_clearance, drawer_pullout, note
```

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
