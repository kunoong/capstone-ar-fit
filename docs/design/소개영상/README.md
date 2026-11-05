# 소개 영상

랜딩 페이지·README·발표에 쓰는 휴대폰 데모. 실제 앱을 녹화한 것이 아니라, 앱의 한 흐름을 따로 그린 장면이다.

![arfit 소개 영상](arfit-demo.webp)

- 흐름: 냉장고 목록 → RM70F63M2A 카드가 화면으로 펼쳐짐 → "들어갈지 보기" → 크기·설치 여유·위 여유·반입 경로·왼쪽 문·오른쪽 문을 차례로 확인(문이 돌며 열림) → "들어가요 · 6 / 6 항목 통과" → 닫으면 목록으로 (약 12초 반복)
- 숫자(108°, 6개 항목)는 판정기 샘플(`examples/samples/product_rm70f90.json`)에 맞춘 장면용 값이다. 판정기와 연결돼 있지 않다
- 정지 이미지: `1-목록.png`, `2-확인중.png`, `3-결과.png`

## 만든 방법

[benjitaylor/skills](https://github.com/benjitaylor/skills)의 Stageshow 스킬(MIT)로 만들었다. 출발점은 그 저장소의 `examples/phone-touch`이고, 구조(무대 400×520, 위에 고정한 휴대폰, 카드가 화면으로 펼쳐지는 동작)는 그대로 두고 내용과 모양만 arfit 것으로 바꿨다.

- `src/index.tsx`, `src/arfit.css` — 장면 소스. Stageshow 의 `kit/` 이 있어야 돌아간다(이 저장소에는 넣지 않음). 다시 만들려면 그 저장소의 `stageshow/examples/` 아래에 폴더째 넣고 `?capture=<폴더 이름>` 으로 연다
- `src/REHEARSAL.md` — 확인 기록: 촬영 검사(`film.mjs --gate`) 1280·400·390 폭과 박자별 장면 통과, 별도 검토 3회의 지적과 대응, 확인하지 못한 것
- 영상은 Chrome 화면 녹화(CDP screencast)를 Pillow 로 이어 붙였다

같은 디자인을 실제 앱(`web/`)에도 적용했다: 패널 색 모델 카드, 결과 화면의 네이비 헤더, 큰 결론 제목, 평면도의 네이비 냉장고와 문이 지나갈 자리(점선), 결과가 처음 보일 때 문이 돌며 열림.
