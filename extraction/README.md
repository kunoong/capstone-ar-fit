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

## 본 시험 세트 (20장, 2026-09-28)

1주차 5장과 겹치지 않는 도면 20장이다. `fixtures/sources_main.csv`, 내려받기는 `python fetch.py --set main`(→ `fixtures/raw/main/`).

| 묶음 | 문서 | 형식 |
|---|---|---|
| LG 한국 8장 | M516, S634, W826, Q343, G646, J825M, M344, Z330 | 재료형 그림 3~4장씩 (빌트인·김치냉장고 포함) |
| 삼성 한국 5장 | rf90, rf75c, rs80f(양문형), rr40(1도어), rq58(김치냉장고) | 결과형 그림 한 장씩 |
| 미국 7장 | 삼성 rf22a, rf23a, rs27t, rt21m / LG lmx28, lmwc23, lsxs22 | Will It Fit 도면·사양서 PDF (인치) |

추출은 `runs/2026-09-28_claude_blind_main/`, 정답표 초안은 `fixtures/gold_main.json`(사람 확인 전), 사람이 볼 목록은 `CHECK_본시험.md`.

```bash
python score.py runs/2026-09-28_claude_blind_main --gold fixtures/gold_main.json
```

## 뽑는 칸

| 묶음 | 칸 |
|---|---|
| 치수 | width, height, depth_total(손잡이 포함), depth_body(손잡이 제외), depth_without_door |
| 문·개폐 | depth_open90, width_open_max, width_open90, open_angle_max(문별), door_thickness, door_side_protrusion_max, side_clearance_open90, depth_open_unspecified, door_front_protrusion_open90, depth_open_at_angle |
| 문 구성 | door_layout, door_widths |
| 여유 공간 | rear_clearance, top_clearance, side_clearance, drawer_pullout |

도면에 없는 칸은 `null`. **각도가 적혀 있지 않은 "문 열린 깊이"는 `depth_open90` 이 아니라 `depth_open_unspecified` 에 넣는다.** 이번 시험에서 이걸 틀렸다(`docs/09_로그.md`).

## 자동 추출 (Claude API)

도면 파일을 `claude-opus-5-5` 에 보내 추출 JSON 을 받는다. 프롬프트는 아래 "추출 프롬프트"를 **그대로** 쓴다(손으로 할 때와 같은 지시).

```bash
# 저장소 맨 위 .env 에 ANTHROPIC_API_KEY=sk-ant-... 한 줄 (git 에 안 올라감)
uv pip install -e ".[extract]"
python extraction/extract.py --dry-run          # 무엇을 보낼지만 확인 (돈 안 듦)
python extraction/extract.py                    # 본 시험 20장 → runs/<오늘>_claude-opus-5-5_auto/
python extraction/extract.py --docs rf90 M516   # 몇 장만
python extraction/score.py runs/<오늘>_claude-opus-5-5_auto --gold fixtures/gold_main.json
```

- 구조화 출력(json_schema)으로 칸 모양을 강제한다. API 가 "숫자·글자·null 중 하나" 같은 칸을 16개까지만 받아서, 값은 모두 글자로 받고 `""` 는 null, `"913"`·`"1,830"` 은 숫자로 되돌린다. 숫자로 못 읽는 값은 빼고 note 에 남긴다
- 모델이 거절하면 서버 쪽에서 다른 모델로 다시 돈다(`fallbacks: "default"`). 거절·잘림은 오류로 알린다
- 문서마다 토큰과 비용을 `_run` 에 남긴다. 이미 뽑은 문서는 다시 부르지 않는다
- **그림 형식은 파일 내용으로 정한다.** LG 도면은 이름이 `.png` 인데 실제로는 webp 라서, 확장자로 보내면 400 이 난다

## 모델명으로 도면 찾기

```bash
python extraction/find.py M876GBB231 RF85C90J1AP          # 도면 주소만
python extraction/find.py Z509MEEF33 --download           # fixtures/raw/found/<모델>/ 에 받기
python extraction/find.py Z509MEEF33 --extract            # 받아서 자동 추출 → products/<모델>.json (API 비용)
python extraction/find.py --refresh                       # 제조사 페이지를 다시 읽어 목록 갱신
python extraction/find_eval.py fixtures/find_eval_models.json   # 실제 모델명 55개로 평가
python extraction/build_library.py        # 도면이 있는 실제 모델 30개를 자동 추출해 products/ 에 (크기 대조 포함)
```

`--extract` 는 **제조사 제품 페이지 크기도 자동으로 가져와** product.json 의 `body.page_size_mm` 에 넣는다(`arfit.pagesize`). 판정기는 도면 크기와 비교해 큰 값을 쓴다(#42).
LG 는 제품 페이지 주소가 모델명으로 정해지고, 삼성은 분류 목록 API 로 모델명 → 상품 번호를 찾아 사양 API 에서 읽는다(삼성 목록은 `fixtures/samsung_goods.json` 에 저장, git 제외). 못 찾으면 비슷한 모델 값으로 채우지 않고 도면 크기만 쓴다.

코드에서 쓸 때는 `arfit.pipeline.product_from_model(모델명, 목록, client, 프롬프트, 폴더)` 하나로 도면 찾기 → 받기 → 자동 추출 → product.json 이 된다. 도면이 없으면 `DrawingNotFound` 를 낸다(판정 API 에서 "도면을 올려 주세요" 로 쓰면 된다).

제조사 한국 설치 가이드 두 곳을 읽어 `fixtures/catalog.json`(도면 주소·모델 규칙, 그림 자체는 없음)을 만든다.

- **LG** (`lge.co.kr/story/setup-guide/refrigerator-installation-guide`): 도면마다 모델 코드(M516 등)가 붙어 있고, 실제 모델명은 그 코드로 시작한다(M876GBB231 → M876). 그림의 대체 글(alt)에 제조사가 도면 수치를 글로 적어 두어서 크기(가로·높이·깊이)도 같이 저장한다
- **삼성** (`samsung.com/sec/buying-guide/`): 그림 설명에 `RF85*`, `RM***91*`, `RS84D*50` 같은 모델 규칙이 적혀 있다. 여러 개가 맞으면 글자가 더 많이 정해진 규칙을 고른다
- **못 찾으면 비슷한 모델로 추측하지 않고** "도면을 직접 올려 주세요"로 끝낸다. 규칙이 없는 그림(예: 삼성 김치플러스 3도어)과 두 대 묶음(페어) 그림은 쓰지 않는다
- 도면 그림은 제조사 저작물이라 `fixtures/raw/` 에만 받는다(git 제외)

## 추출 프롬프트

Claude 채팅창에 도면을 올리고 아래를 붙이면 된다. 결과 JSON 을 `runs/<날짜>_<모델>/` 에 문서별로 저장한 뒤 채점한다.

```
이 냉장고 설치 도면에서 아래 칸의 값을 JSON으로 뽑아 줘.
- 도면에 적힌 숫자만 쓰고, 계산하거나 추측하지 마. 없으면 null.
- 단위는 도면 그대로(mm 또는 인치). 분수는 "35 3/4" 처럼 문자열로.
- 각도가 적혀 있지 않은 "문 열린 깊이"는 depth_open_unspecified 에 넣고 depth_open90 은 null.
- "서랍 인출 기준"처럼 문 말고 서랍까지 뺀 상태의 깊이도 depth_open90 이 아니라 depth_open_unspecified 에 넣어.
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
| 삼성 한국 "후면 핸들 포함/미포함" | rf85·rf90·rq58 | 앞 손잡이가 아니라 **뒷면 운반 손잡이**. 두 깊이가 뒤쪽 기준으로 갈린다 |
| OCR 이 ° 를 **0** 으로도 읽음, 치수 화살표를 **1** 로 읽음 | 한국 그림 | 144°→1440, 20→201, 15→151, 16.5→76.5 |
| 글자 층 분수가 붙어 나옴 | 미국 PDF | "515/16" 은 그림을 봐야 51 5/16 인지 5 15/16 인지 가린다 |
| 글자 층에 그림에 없는 숫자가 숨어 있음 | rt21m | 다른 모델 값으로 보이는 21 3/8, 55 1/8 등. 글자 층만 믿으면 안 된다 |
| 값 대신 자리표시 "FPO" | lmwc23 | 최대 열림 폭이 비어 있다. null 로 둔다 |
| 90° 가 아닌 각도에서 잰 열림 깊이 | rr40(105°), rt21m(121°) | 지금 칸으로는 넣을 곳이 없다(`docs/09_로그.md` 제안 참고) |
| "(중하칸 인출 기준)" 이 붙은 90° 깊이 | 삼성 rf75c·rq58 | 문 90° 에 **서랍까지 뺀** 깊이. 추출과 정답표 초안이 **둘 다** 90° 칸에 넣었고 사람 확인(예건)에서 잡혔다 |
| 이름은 `.png` 인데 내용은 **webp** | LG 한국 도면 전부 | API 가 형식이 다르다고 400. 파일 앞부분으로 형식을 정한다 |
| 숫자 칸에 **`:`** 만 적힘 | 자동 추출 rt21m | 표의 이름표와 값 사이 기호를 값으로 읽은 것으로 보인다. 숫자로 못 읽으면 빼고 note 에 남긴다 |
