# 재봄 — 사기 전에 재 봄

[![tests](https://github.com/kunoong/capstone-ar-fit/actions/workflows/test.yml/badge.svg)](https://github.com/kunoong/capstone-ar-fit/actions/workflows/test.yml)

냉장고를 사기 전에 **우리 집 자리에 들어가는지**, **문을 끝까지 열 수 있는지**까지 휴대폰으로 알려 주는 서비스다.
제조사 설치 도면을 LLM이 읽어 치수와 문 정보를 뽑고, 판정기가 측정 오차를 반영해 **들어감 / 확인(줄자로 재기) / 안 들어감** 으로 답하고 이유와 고칠 방법을 붙인다.
서비스 이름은 **재봄**(재어 봄)이고, 저장소·파이썬 패키지·API 는 코드 이름 `arfit` 을 그대로 쓴다.

- **공개 데모:** https://arfit-xmt8.onrender.com/web/room.html (휴대폰으로 열기, 무료 서버라 처음 30초쯤 걸림)
- 2026-2학기 캡스톤 설계 및 실습 / 2인 (이건웅 · 예건)

<p align="center"><img src="docs/design/소개영상/arfit-demo.webp" width="320" alt="재봄 소개 영상 — 냉장고를 고르면 우리 집 주방에서 문이 끝까지 열리는지 확인한다"></p>

## 무엇을 하나

| 기능 | 내용 |
|---|---|
| 모델부터 | 모델명 하나로 도면에서 읽은 크기·문 정보를 불러와 평면도에 놓으면 바로 판정. "상단 왼쪽 문이 식탁에 닿아 13°까지만 열려요 — 식탁을 약 21cm 옮기면 돼요" 처럼 결론과 고칠 방법 |
| 자리부터 찾기 | 모델을 안 정했으면 자리 하나에 등록 모델 전부를 놓아 보고 들어가요 · 확인 · 어려워요로 나눔 (`POST /fit`) |
| 줄자 안내 | 측정 오차 안이라 단정할 수 없으면 "거의 맞아요 ±30mm" 로 답하고 줄자로 잴 곳 하나만 알려 줌. 잰 값을 넣으면 다시 판정 |
| 설치 점검표 | 판정 결과를 설치 기사·가족에게 보낼 한 장으로 |
| 아이폰 AR | 판정 결과를 AR Quick Look 으로 실제 바닥 위에 — 실물 같은 냉장고와 문이 도는 영역(판정 색) |
| 스캔 불러오기 | 아이폰 LiDAR 스캔(RoomPlan)을 방 모양·가구·문으로 바꿈. 주소·위경도는 버림 |
| 홈 화면 앱 | PWA — 홈 화면에 추가하면 앱처럼 열림 |

## 차별점

SpaceCheck은 스스로 "측정 도구가 아니라 시각화 도구"라고 말하고, IKEA Kreativ는 정확도 97%·오차 6cm 이하라고 밝힌다. Will It Fit 류는 치수를 사람이 직접 넣는다.
**이 저장소는 도면을 읽어서, 문 열림까지, 측정 오차를 알고 판정한다.** 셋 중 하나만 있으면 이미 있는 것과 겹친다. 출처와 비교는 `docs/01_문제와_질문.md`, `docs/12_중간발표_피드백_보강.md`.

## 구조

```mermaid
flowchart LR
  D[제조사 설치 도면] -->|LLM 추출<br>extraction/| P[product.json<br>제품 DB]
  H[우리 집<br>스캔 · 줄자 · 예시 주방] -->|room.json| J
  P --> J{{판정기<br>src/arfit/judge.py}}
  J -->|verdict.json<br>통과 · 확인 · 실패 + 이유| W[휴대폰 웹<br>web/room.html]
  J --> A[아이폰 AR<br>GET /ar.usdz]
  J --> F[자리부터 찾기<br>POST /fit]
```

파트 사이 데이터 모양(product.json · room.json · placement · verdict.json)은 `docs/02_설계.md` 에 약속으로 적고, 약속을 경계로 나눠 동시에 만들었다.

```
extraction/     1. 추출기 — 도면 → 제품 치수·문 정보 (시험 도구, 정답표, 추출 결과)
src/arfit/      2. 판정기와 서버 — judge(판정) · fit(자리부터 찾기) · api(FastAPI) · productdb · scan · arscene(AR)
web/            3. 휴대폰 웹 — room.html(세 단계 화면) · field.html(실측 기록) · PWA
evaluation/     4. 평가 — 실측 기록·채점(score.py), 폭만 재기 비교(width_only.py), 냉장고장 시뮬레이션(alcove_sim.py)
examples/       판정기 사용 예와 판정 결과 샘플
tests/          테스트 376개 (pytest)
docs/           문제 정의 · 설계 · 역할 · 로그 · 화면 · 브랜드
```

## 결과

| 무엇 | 결과 | 기준·근거 |
|---|---|---|
| 도면 추출 (본 시험 20장, 사람 손 없이) | 치수 **97.3%**(72/74칸), 문·개폐 **91.8%**(56/61칸) | 9월에 먼저 정한 기준 치수 95%·문 80%를 넘음. `docs/09_로그.md` 2026-09-29 |
| 실제 자리 채점 (S01·S02, 두 사람이 각자 줄자) | 판정 4건 모두 "확인", **틀린 "들어감" 0건** | 2곳이라 일치율은 결론 내지 않음(11/23 결과 전에 기록). `evaluation/results/채점_20261130.json` |
| 냉장고장 시뮬레이션 (실측 아님) | 폭 950mm 장에서 깊이 600 → 800mm 일 때 통과 18 → 8개, 문이 장 옆벽에 닿는 모델 1 → 19개 | 등록 모델 30개, 제품 값은 사람 확인 전. `evaluation/results/냉장고장시뮬_20261116.md` |

실측 기준(일치 90%, 경계 20% 이하, 틀린 "들어감" 0건)은 데이터를 보기 전에 `evaluation/README.md` 에 적었고, 결과를 보고 바꾸지 않는다.

## 빠른 시작

```bash
uv venv --python 3.11 && uv pip install -e ".[dev]"
uv run pytest                                     # 테스트 376개
uv run uvicorn arfit.api:app --reload             # 서버 + 웹 화면 → http://localhost:8000/web/room.html
uv run python examples/run_example.py             # 4가지 상황의 판정 결과(JSON)와 평면도(SVG)
uv run python evaluation/score.py                 # 실측 자리 채점
```

## 개발 방식

- **데이터 약속 먼저:** 파트 사이 JSON 모양을 1주차에 `docs/02_설계.md` 로 정하고, 상대 쪽이 없을 때는 가짜 데이터로 먼저 만들었다
- **기준은 결과 전에:** 추출 정확도·실측 채점 기준을 시험 전에 적고, 바꿀 때는 결과를 보기 전에 로그에 이유를 남겼다(`docs/09_로그.md`)
- **브랜치 → PR → 리뷰 → 머지:** 머지한 PR 60개, 이슈로 할 일과 결정을 남김. 역할은 `docs/07_역할분담.md`
- **테스트가 규칙을 지킨다:** 판정 규칙·입력 검사·API·AR 파일·스캔 변환·PWA 까지 pytest 376개, push·PR 마다 GitHub Actions 로 돌린다(`.github/workflows/test.yml`)
- **개인 정보:** 스캔 파일의 주소·위경도는 브라우저와 서버 두 곳에서 지우고, 스캔 원본·사진은 저장소에 올리지 않는다

## 자세히

웹 화면(`web/room.html`)은 모델부터 고르거나 **자리부터 찾기**로 시작하고, 결과에서 **줄자 안내**와 **설치 점검표 보내기**까지 한다. 브랜드와 색 토큰은 `docs/11_브랜드.md`, `web/tokens.css`.

웹 화면은 빌드 없이 정적 파일로 돼 있고, 판정은 판정 API 서버가 한다. 저장소 루트(`capstone-ar-fit` 폴더, `README.md` 가 있는 곳)에서 서버 하나만 띄우면 화면과 판정이 같이 된다.

```bash
cd capstone-ar-fit                               # README.md 가 있는 폴더로
uv pip install -e ".[server]"                    # 처음 한 번 (dev 에도 들어 있음)
uv run uvicorn arfit.api:app --reload
```

브라우저 주소: http://localhost:8000/web/room.html

| 화면 | 주소 | 하는 일 |
|---|---|---|
| 판정 결과 샘플 | `/web/index.html` | 판정 결과 샘플 4개를 평면도와 이유로 보기 (`/`, `/web/` 은 `room.html` 로 바로 감) |
| 방 입력 · 배치 | `/web/room.html` | **세 단계 화면**(① 모델명 검색 → ② 자리 정하기 → ③ 결과, 휴대폰 먼저). 결과는 **한 문장 결론**(예: "상단 오른쪽 문이 식탁에 닿아 31°까지만 열려요"), **이렇게 하면 돼요**(가구를 몇 cm 옮기면 되는지), 쉬운 말 항목별 결과, 평면도의 **닿는 점**, 경계일 때 **줄자로 여기만** 재서 다시 판정. ② 에서 **스캔한 주방**(아이폰 LiDAR 파일)을 열면 꺾인 방 모양·가구·문을 그대로 가져오고, 지금 냉장고 자리에 새 냉장고를 놓고, 스캔한 문을 눌러 반입 경로에 넣음 — 집 주소·위치는 브라우저에서 지우고 모양만 보냄. 직접 입력이면 사각형 방과 가구를 넣어 `room.json` 저장·불러오기, 가구는 끌어서 옮김. 천장 높이와 가구 아랫면·윗면(상부장)도 넣을 수 있음. 제품 DB 의 냉장고(제조사별, 사람 확인 전이면 표시)를 골라 끌어 놓고 0/90/180/270° 로 돌려 `placement.json` 저장 (x, y 는 뒷면 왼쪽 모서리). **냉장고장**(벽, 시작 위치, 폭, 깊이, 위 장 아랫면 — 냉장고를 끌어 안에 넣을 수 있음)과 **반입 경로**(문·복도·꺾이는 곳, 순서대로)도 넣음. **옮길 때마다 바로 판정** — 문이 도는 영역을 결과 색으로 겹쳐 그리고, 몇 도까지 열리는지와 이유를 보여 줌 |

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
| `GET /products?maker=LG&q=G646` | 제품 찾기 — 제조사(정확히), 모델명 일부. 둘 다 없으면 전부. `human_checked` 가 거짓이면 사람 확인 전 |
| `GET /products/{id}` | product.json 하나 |
| `POST /products?id=...` | product.json **새로** 넣기 (201). id 를 안 주면 모델명으로 만든다. 같은 id 가 이미 있으면 **409** — 모르고 덮어쓰지 않도록 |
| `PUT /products/{id}` | product.json 넣거나 **바꾸기**. 없으면 201, 있으면 200 |
| `POST /scan` | 아이폰 LiDAR 스캔(RoomPlan JSON, 앱 파일 그대로도 됨) → `{room, notes, hints}`. `hints` 는 고를 문(`doors`)과 지금 냉장고 자리(`fridge`). 판정에 쓰는 모양만 남기고 버리며 **저장하지 않는다**(읽기 전용 서버에서도 됨) |
| `GET /ar.usdz?req=...` | 판정 결과를 아이폰 AR Quick Look 용 **USDZ** 로. `req` 는 `POST /judge` 몸통 JSON 을 base64url 로 감싼 것 (아래 AR) |

넣을 때 판정기가 못 읽는 제품, NaN·무한대가 든 제품, 폭·깊이가 0 이하인 제품은 **400** 으로 거절하고 저장하지 않는다.

- 잘못된 입력(회전 45°, `walls` 없음, 칸 빠짐)은 **400** 과 이유 문장으로 돌려준다
- 브라우저로 http://localhost:8000/docs 를 열면 요청을 직접 보내 볼 수 있다

### 제품 DB

product.json 을 SQLite 파일 하나(`data/products.db`, git 에 안 올림)에 JSON 그대로 저장한다. 서버를 켜면 샘플 제품 두 개(`s836`, `rm70f90`)와 `extraction/products` 의 실제 판매 모델 product.json 중 DB 에 없는 것을 채워 넣는다(있는 것은 안 건드림).

```bash
uv run python -m arfit.productdb import extraction/products                                        # product.json 넣기
uv run python -m arfit.productdb import --extraction extraction/runs/2026-09-28_claude_blind_main_v2  # 추출 결과를 바꿔서 넣기 (20개)
uv run python -m arfit.productdb list --maker 삼성 --q rf                                           # 찾기
```

다른 DB 파일을 쓰려면 환경 변수 `ARFIT_DB` 나 `--db` 로 경로를 준다.

제조사 표기 정리(#49·#51) 전에 만든 로컬 `data/products.db` 에는 "Samsung" 같은 예전 표기가 남아 검색에서 빠질 수 있다. 그럴 땐 `data/products.db` 를 지우고 서버를 다시 켜면 처음부터 채운다(배포는 켤 때마다 새로 만들어 상관없다).

### AR — 아이폰에서 실제 자리 위에 띄우기

배치 화면에서 판정이 나오면 **"AR 로 보기"** 링크가 생긴다. 아이폰 Safari 로 누르면 **AR Quick Look** 이 열려 냉장고와 문이 도는 영역을 실제 바닥 위에 띄운다(앱·맥 필요 없음). 다른 기기에서는 USDZ 파일을 내려받는다.

- 냉장고 본체는 반투명 상자(판정기가 쓴 높이) — 본체·설치 여유·위 여유 중 **가장 나쁜 결과 색**(다 통과면 흰색). 설치 여유는 본체 둘레 바닥 띠, 문이 도는 영역·서랍은 바닥에 깐 얇은 판(통과 파랑, 제한·경계 노랑, 실패 빨강)
- 겉모습을 아는 모델(`src/arfit/looks.json`, 29개)은 본체를 **실물처럼** 그린다: 제품 색·마감, 문 사이 틈, 스퀘어 핸들. 그때 판정 색은 본체 대신 본체 둘레 바닥 테두리에 칠한다 (#84)
- 방에서 냉장고를 돌려 놓았어도 AR 에서는 **앞면이 나를 보게** 되돌린다. 반입 경로·방 벽·가구는 AR 에 나오지 않는다(화면에 안내)
- 원점은 냉장고 바닥 가운데 — Quick Look 에서 화면을 눌러 놓은 뒤 끌고 돌려서 실제 자리에 맞춘다
- 서버에 `usd-core` 가 필요하다(`.[server]` 와 Dockerfile 에 들어 있음). 아이폰 카메라·AR 은 **HTTPS 에서만** 되므로 공개 주소(#34)에서 연다

### 시연용 공개 주소 (Render)

휴대폰에서 열고 발표장에서 시연하려고 판정 API 와 웹 화면을 한 컨테이너로 Render 무료 플랜에 올린다(`Dockerfile`, `render.yaml`). HTTPS 는 Render 가 붙여 준다. 비밀값은 필요 없다(API 키는 도면 추출에만 쓴다).

처음 한 번:

1. https://render.com 에 GitHub 계정으로 가입
2. 저장소가 비공개라 **저장소 주인(kunoong)이** Render 의 GitHub 앱에 이 저장소 접근을 허락해야 한다 (GitHub → Settings → Applications → Render → Repository access)
3. Render 대시보드 → **New → Blueprint** → 이 저장소 고르기 → `render.yaml` 대로 `arfit` 서비스가 만들어진다
4. 몇 분 뒤 `https://arfit-xxxx.onrender.com/web/room.html` 같은 주소가 생긴다

그 뒤로는 master 에 머지될 때마다 알아서 다시 올라간다.

- **무료 플랜은 15분 동안 요청이 없으면 잠든다.** 처음 열 때 30초~1분 걸리니 발표 전에 한 번 열어 둔다
- **읽기 전용**(`ARFIT_READONLY=1`, `render.yaml` 에 켜 둠): 공개 주소라 누구나 부를 수 있어서 `POST`/`PUT /products` 는 403. 판정·제품 보기·AR 은 그대로
- 요청 몸통은 **1MB** 까지(넘으면 413), AR 주소의 판정 입력은 16,000자까지(넘으면 414)
- 제품 DB 는 컨테이너 안의 임시 파일이라 **다시 올라갈 때마다 처음 상태**(샘플 2 + `extraction/products`)로 돌아간다. `POST /products` 로 넣은 것은 사라진다 — 시연용이라 그대로 둔다
- 같은 구성을 내 컴퓨터에서: `docker build -t arfit . && docker run -p 8000:8000 arfit`

### 스캔 파일 → room.json

아이폰 LiDAR 스캔(애플 RoomPlan 의 CapturedRoom JSON)을 `room.json` 으로 바꾼다. Room Scanner 앱 파일(`roomData` 에 base64 로 감싼 것)도 그대로 넣으면 된다.

- **방 모양은 바닥(`floors`)으로** 만든다. 벽은 조각나거나 붙박이장 앞에 안쪽 벽이 잡히기도 해서다. 바닥이 없을 때만 벽을 끝끼리 잇고, 이어지지 않거나 모양이 이상하면 거절한다
- 비스듬히 찍힌 방은 벽이 가로·세로에 맞게 돌리고, 한 줄 위의 점은 합치고, 네 벽이 직각이면 반듯한 사각형으로 편다. 꺾인 방(ㄱ자 주방 등)은 그 모양 그대로 둔다 — 방 입력 화면도 그 모양으로 연다
- 가구 상자는 `obstacles` 로(공중에 뜬 것은 `bottom` 까지). 벽과 5° 안으로 틀어진 가구는 반듯하게 편다
- 둘레가 아닌 안쪽 벽은 두께 50mm 장애물로 넣는다
- 문 앞은 "문 여는 자리" 장애물로 막는다 — 열리는 쪽·짝 수를 몰라 넓은 쪽(방 쪽)으로, 한 짝이면 문 폭, 1m 넘으면 폭의 절반 깊이. 장 문짝(얇은 수납장)도 장애물로 둔다. #4 에 `keep_clear`(비워 둘 자리) 칸을 제안했고, 정해지면 그리로 옮긴다
- 냉장고로 잡힌 물체가 하나면 놓을 자리라서 빼고(`--keep-fridge` 로 넣기), 둘 이상이면 모두 두고 알린다. 하나면 **지금 냉장고 자리**(앞면 가운데·폭·문 방향)를 알려 준다
- 앱 파일에는 **집 주소·위도·경도·방 이름·사진**도 들어 있다. `strip()` 이 벽·바닥·문·창·가구의 종류·크기·위치만 남긴다. 웹 화면은 브라우저에서 먼저 거르고(`stripScan`), 서버도 한 번 더 거른다. 스캔 파일은 저장소·이슈에 올리지 않는다
- **냉장고가 "문" 입구 안에 있으면** 그 문은 냉장고장(움푹한 자리) 입구로 보고 문 여는 자리를 만들지 않는다(#52). 냉장고장 폭·깊이·위 장 아랫면 높이는 스캔으로 알 수 없어 줄자로 재서 `--alcove 폭,깊이,위장높이` 로 주면 냉장고 뒤 벽에 붙여 `alcoves` 로 넣는다
- **반입 경로**(`route`): 판정기는 목록의 모든 곳을 지나가야 통과로 보므로, 드나드는 문이 하나일 때만 자동으로 넣는다. 여럿이면 알림에 나오는 번호로 `--route-door N` (지나가는 순서대로 여러 번)
- 바닥 둘레 중 **벽이 없는 곳**(거실로 트인 곳 등)과 높이 떠 있는 가전(후드를 가스레인지로 잡은 것 등), 바닥이 여럿인 것을 알린다

```bash
uv run python -m arfit.scan 스캔.json -o room.json                 # --error 30 (measure_error), --keep-fridge
uv run python -m arfit.scan 주방.json -o room.json --alcove 950,760,1817 --route-door 3   # 냉장고장·반입 문
uv run python -m arfit.scan examples/samples/scan_roomplan_가짜.json # 가짜 예시로 해 보기
```

실제 스캔(#3, 침실·주방)으로 확인했다. 실제 파일은 개인 공간 자료(주방 파일에는 앱이 넣은 주소·위도·경도도 있다)라 저장소에 넣지 않았고, 테스트는 지어낸 방으로 한다. 변환 결과에는 위치 정보가 들어가지 않는다.

## 문서

| 문서 | 내용 |
|---|---|
| `docs/01_문제와_질문.md` | 무엇을 묻는가, 어떻게 되면 실패로 볼 것인가 |
| `docs/02_설계.md` | 파이프라인, **파트 사이 데이터 약속**, 2D 판정 |
| `docs/07_역할분담.md` | 누가 무엇을 맡나 |
| `docs/08_화면시안.md` | 화면 시안 |
| `docs/09_로그.md` | 진행 기록 |
| `extraction/README.md` | 추출 틀, 프롬프트, 시험 방법 |
| `evaluation/README.md` | **실측 기록 방법(field.html)과 채점 기준** (데이터 보기 전에 정함) |
| `docs/10_화면_다듬기.md` · `docs/11_브랜드.md` | 화면 레퍼런스와 재봄 브랜드·색 토큰 |
| `docs/12_중간발표_피드백_보강.md` | 중간발표 피드백과 근거(원문 확인) |

## 이전 주제

[capstone-policy-match](https://github.com/kunoong/capstone-policy-match)(청년정책 자격 판정, 9/21 접음),
[capstone-agent-tool-guard](https://github.com/kunoong/capstone-agent-tool-guard)(에이전트 도구 호출 보안, 9/23 접음).
두 저장소의 3단 판정 엔진 구조를 이 저장소의 판정기가 이어받는다.
