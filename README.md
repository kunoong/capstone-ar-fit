# arfit — "놓을 수 있고, 쓸 수 있나"까지 알려 주는 가전 배치

상품 상세페이지와 설치 도면을 LLM이 읽어 치수와 문 정보를 뽑고, 우리 집 공간에 놓아 본 뒤
**벽·가구와 겹치는지**, **문을 끝까지 열 수 있는지**까지 판정한다.
측정 오차를 반영해 **들어감 / 경계(줄자로 실측) / 안 들어감** 세 갈래로 답하고 이유를 붙인다.

2026-2학기 캡스톤 설계 및 실습 / 2인 (이건웅 · 예건)

## 한 줄 차별점

SpaceCheck은 스스로 "측정 도구가 아니라 시각화 도구"라고 말한다. Will It Fit 류는 치수를 사람이 직접 넣는다.
**이 저장소는 도면을 읽어서, 문 열림까지, 측정 오차를 알고 판정한다.** 셋 중 하나만 있으면 이미 있는 것과 겹친다.

## 구조

```
extraction/     1. 추출기 — 도면 → 제품 치수·문 정보 (시험 도구와 정답표)
src/arfit/      2. 판정기 — 제품 + 방 + 배치 → 판정과 이유 (첫 버전)
examples/       판정기 사용 예와 판정 결과 샘플
web/            3. 웹 화면 — 판정 결과 보기(샘플), 방 입력 → room.json, 냉장고 배치 → placement
ar/             4. AR — 같은 판정을 실제 공간 위에 (예정)
docs/           설계, 역할 분담, 로그
```

## 지금 상태

1주차 추출 시험을 했다. 처음 보는 도면 5장(삼성·LG, 한국·미국)에서
**치수 21/21(100%), 문·개폐 15/16(93.8%), 여유 공간 13/13(100%)**. 관문 1 기준(치수 95%, 문 80%)은 넘었지만
표본이 작고 정답 일부를 사람이 아직 확인하지 않았다. 자세한 내용과 한계는 `docs/09_로그.md`.

```bash
cd extraction
python fetch.py                                  # 도면 5장을 fixtures/raw/ 에 내려받기
python score.py runs/2026-09-28_claude_blind     # 추출 결과 채점
```

판정기도 있다. 본체·설치 여유·위 여유·문 열림·서랍·반입 경로를 측정 오차를 반영해 판정하고, 추출 결과를 product.json 으로 바꾸는 변환기, 문 구성·경첩 축 보정, 판정 API, 입력 검사, 스캔 파일 변환까지 테스트 207개가 통과한다.
실측 채점 준비도 되어 있다: `python evaluation/score.py --with-example` (기록 방법은 `evaluation/README.md`).

```bash
uv venv --python 3.11 && uv pip install -e ".[dev]"
uv run pytest
uv run python examples/run_example.py            # 4가지 상황의 판정 결과(JSON)와 평면도(SVG)
```

`examples/out/verdict_*.json` 이 화면 쪽에서 그대로 쓸 수 있는 판정 결과 샘플이고, 같은 이름의 `room_*.json` 은 그때의 방이다.

웹 화면은 빌드 없이 정적 파일로 돼 있고, 판정은 판정 API 서버가 한다. 저장소 루트(`capstone-ar-fit` 폴더, `README.md` 가 있는 곳)에서 서버 하나만 띄우면 화면과 판정이 같이 된다.

```bash
cd capstone-ar-fit                               # README.md 가 있는 폴더로
uv pip install -e ".[server]"                    # 처음 한 번 (dev 에도 들어 있음)
uv run uvicorn arfit.api:app --reload
```

브라우저 주소: http://localhost:8000/web/

| 화면 | 주소 | 하는 일 |
|---|---|---|
| 판정 결과 | `/web/` | 판정 결과 샘플 4개를 평면도와 이유로 보기 |
| 방 입력 · 배치 | `/web/room.html` | 사각형 방과 가구를 넣어 `room.json` 저장·불러오기, 가구는 끌어서 옮김. 천장 높이와 가구 아랫면·윗면(상부장)도 넣을 수 있음. 샘플 냉장고를 골라 끌어 놓고 0/90/180/270° 로 돌려 `placement.json` 저장 (x, y 는 뒷면 왼쪽 모서리). **옮길 때마다 바로 판정** — 문이 도는 영역을 결과 색으로 겹쳐 그리고, 몇 도까지 열리는지와 이유를 보여 줌 |

화면이 안 보이면 다음을 확인한다.

- 서버는 **저장소 루트**에서 띄운다. 그 위 폴더나 `web/` 안에서 띄우면 404 가 난다. 화면이 `../examples/` 의 샘플을 읽기 때문이다.
- 주소는 끝의 `/web/` 까지 넣는다.
- `index.html` 을 더블클릭해 `file://` 로 열면 브라우저가 JSON 읽기를 막는다. 반드시 서버로 연다.
- `python -m http.server 8000` 으로 띄워도 화면은 나오지만 **판정은 안 된다**(판정 API 가 없어서). 배치 화면에 안내가 뜬다.
- 포트가 쓰이고 있으면 `--port 8001` 처럼 다른 번호를 쓴다.

### 판정 API

판정기를 웹에서 부르는 서버(FastAPI)다. 위에서 띄운 그 서버다.

| 요청 | 하는 일 |
|---|---|
| `POST /judge` | 몸통 `{product, room, placement}` → `verdict.json`. `product` 는 product.json 통째로, 또는 `"s836"` 같은 id·모델명 |
| `GET /products` | 제품 목록 (지금은 `examples/samples/product_*.json`, 나중에 DB) |
| `GET /products/{id}` | product.json 하나 |

- 잘못된 입력(회전 45°, `walls` 없음, 칸 빠짐)은 **400** 과 이유 문장으로 돌려준다
- 브라우저로 http://localhost:8000/docs 를 열면 요청을 직접 보내 볼 수 있다

### 판정 API

판정기를 웹에서 부르는 서버(FastAPI)다. 화면 파일(`/web/`)도 같이 내보내므로, 이걸 띄우면 위의 `http.server` 대신 쓸 수 있다.

```bash
uv pip install -e ".[server]"                    # 처음 한 번 (dev 에도 들어 있음)
uv run uvicorn arfit.api:app --reload            # 저장소 루트에서
```

| 요청 | 하는 일 |
|---|---|
| `POST /judge` | 몸통 `{product, room, placement}` → `verdict.json`. `product` 는 product.json 통째로, 또는 `"s836"` 같은 id·모델명 |
| `GET /products` | 제품 목록 (지금은 `examples/samples/product_*.json`, 나중에 DB) |
| `GET /products/{id}` | product.json 하나 |

- 잘못된 입력(회전 45°, `walls` 없음, 칸 빠짐)은 **400** 과 이유 문장으로 돌려준다
- 브라우저로 http://localhost:8000/docs 를 열면 요청을 직접 보내 볼 수 있다

### 스캔 파일 → room.json

아이폰 LiDAR 스캔(애플 RoomPlan 의 CapturedRoom JSON)을 `room.json` 으로 바꾼다. Room Scanner 앱 파일(`roomData` 에 base64 로 감싼 것)도 그대로 넣으면 된다.

- **방 모양은 바닥(`floors`)으로** 만든다. 벽은 조각나거나 붙박이장 앞에 안쪽 벽이 잡히기도 해서다. 바닥이 없을 때만 벽을 끝끼리 잇고, 이어지지 않거나 모양이 이상하면 거절한다
- 비스듬히 찍힌 방은 벽이 가로·세로에 맞게 돌리고, 한 줄 위의 점은 합치고, 네 벽이 직각이면 반듯한 사각형으로 펴서 방 입력 화면에서 열 수 있게 한다
- 가구 상자는 `obstacles` 로(공중에 뜬 것은 `bottom` 까지). 벽과 5° 안으로 틀어진 가구는 반듯하게 편다
- 둘레가 아닌 안쪽 벽은 두께 50mm 장애물로 넣는다
- 문 앞은 "문 여는 자리" 장애물로 막는다 — 열리는 쪽·짝 수를 몰라 넓은 쪽(방 쪽)으로, 한 짝이면 문 폭, 1m 넘으면 폭의 절반 깊이. 장 문짝(얇은 수납장)도 장애물로 둔다. #4 에 `keep_clear`(비워 둘 자리) 칸을 제안했고, 정해지면 그리로 옮긴다
- 냉장고로 잡힌 물체가 하나면 놓을 자리라서 빼고(`--keep-fridge` 로 넣기), 둘 이상이면 모두 두고 알린다

```bash
uv run python -m arfit.scan 스캔.json -o room.json                 # --error 30 (measure_error), --keep-fridge
uv run python -m arfit.scan examples/samples/scan_roomplan_가짜.json # 가짜 예시로 해 보기
```

실제 스캔(#3, 침실 3.13 × 3.32m)에서 반듯한 사각형 방과 가구 4개가 나오고 방 입력 화면에서 열리는 것을 확인했다. 실제 파일은 개인 공간 자료라 저장소에 넣지 않았고, 테스트는 지어낸 방으로 한다.

## 문서

| 문서 | 내용 |
|---|---|
| `docs/01_문제와_질문.md` | 무엇을 묻는가, 어떻게 되면 실패로 볼 것인가 |
| `docs/02_설계.md` | 파이프라인, **파트 사이 데이터 약속**, 2D 판정 |
| `docs/07_역할분담.md` | 누가 무엇을 맡나 |
| `docs/09_로그.md` | 진행 기록 |
| `extraction/README.md` | 추출 틀, 프롬프트, 시험 방법 |
| `evaluation/README.md` | **실측 20곳 기록 방법과 채점 기준** (데이터 보기 전에 정함) |

## 이전 주제

[capstone-policy-match](https://github.com/kunoong/capstone-policy-match)(청년정책 자격 판정, 9/21 접음),
[capstone-agent-tool-guard](https://github.com/kunoong/capstone-agent-tool-guard)(에이전트 도구 호출 보안, 9/23 접음).
두 저장소의 3단 판정 엔진 구조를 이 저장소의 판정기가 이어받는다.
