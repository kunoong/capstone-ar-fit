# 정답표 확인 — 본 시험 20장 중 애매한 칸 (담당: 예건)

본 시험 정답표(`fixtures/gold_main.json`)는 미국 PDF 7장은 문서 안 글자로, 한국 그림 13장은 OCR 로 숫자를 읽고 **칸 배정은 모델이 했다.**
추출한 쪽도 같은 계열 모델이라, 둘이 똑같이 틀린 칸은 채점에서 맞은 것으로 나온다. 그래서 사람이 봐야 한다.

도면은 `python fetch.py --set main` 으로 받으면 `fixtures/raw/main/` 에 생긴다. 아래 줄마다 맞으면 ✅, 틀리면 맞는 값이나 뜻을 적어 주면 된다.
다 보면 `gold_main.json` 의 `_meta.human_checked` 를 `true` 로 바꾼다.

**특히 봐 줄 것 세 가지**

1. **Q343·M344 의 폭** — 본체 595 와 도어부 584 중 무엇을 제품 폭으로 볼지. 추출은 584, 정답표는 595 로 갈려 이번 시험의 틀린 4칸이 전부 여기서 나왔다.
2. **rf75c·rq58 의 "서랍 인출 기준" 깊이** — 추출과 정답표가 둘 다 90° 열린 깊이 칸에 넣었다. 문이 아니라 서랍 기준 값이라면 둘 다 틀린 것이다.
3. **LG 한국 도면의 문 두께 111** — S634·W826·J825M·Z330 이 모두 111 인데, 그림 속 문보다 두꺼워 보인다는 지적이 추출 쪽에서 나왔다.

| 문서 | 칸 | 정답표 값 | 왜 애매한가 | 확인 |
|---|---|---|---|---|
| M516 | door_side_protrusion_max | 122 | 이름표는 '측면 최소 필요 거리'. 110° 열린 문 끝이 본체 옆면 밖으로 나간 거리로 보고 배정. 90° 기준이 아니라 side_clearance_open90 에는 넣지 않음 | |
| M516 | open_angle_max | [110] | 문이 둘인데 각도는 왼쪽 문에만 적힘 | |
| M516 | top_clearance | 15 | OCR 은 '151'(숫자 옆 화살표를 1로 읽음). 그림상 15 | |
| S634 | open_angle_max | [143, 144] | OCR 은 '1439', '1440'(각도 기호 °를 9 또는 0으로 읽음). 0~180 검사 후 143, 144 | |
| W826 | top_clearance | 20 | OCR 은 '201'. 그림상 20 | |
| Q343 | width | 595 | 본체 폭 595(윗면)와 도어부 너비 584(정면·윗면) 두 값. 본체 폭으로 595 선택 | |
| Q343 | side_clearance | 16.5 | 본체 옆 16.5, 문 옆 22 두 값. 본체 기준 16.5 선택. 정면도에는 22만 보임 | |
| Q343 | top_clearance | 20 | OCR 은 '201'(화살표를 1로 읽음). 그림상 20 | |
| Q343 | side_clearance | 16.5 | OCR 은 16.5를 '6.5'와 '76.5'로 읽음. 그림상 양쪽 16.5 | |
| G646 | door_side_protrusion_max | 135 | 이름표 '측면 최소 필요 거리'. 110° 열린 문 끝이 옆면 밖으로 나간 거리로 배정(M516 과 같은 판단) | |
| G646 | open_angle_max | [110] | 문이 둘인데 각도는 왼쪽 문에만 적힘. OCR 은 '110°'를 '1109'로 읽음 | |
| G646 | top_clearance | 9 | OCR 은 '91'(화살표를 1로 읽음). 그림상 9 | |
| M344 | width | 595 | 본체 595와 도어부 584 두 값. 본체 폭으로 595 선택 | |
| M344 | side_clearance | 16.5 | 본체 옆 16.5, 문 옆 22 두 값. 본체 기준 16.5 선택 | |
| M344 | top_clearance | 20 | OCR 은 '201'. 그림상 20 | |
| M344 | side_clearance | 16.5 | OCR 은 한쪽을 '76.5'로 읽음. 그림상 양쪽 16.5 | |
| rf75c | depth_open90 | 1353 | 도면에 '(중하칸 인출 기준)' — 문 90°와 함께 가운데 서랍을 뺀 상태의 전체 깊이. 순수 문 90° 깊이인지 사람 확인 필요 | |
| rr40 | depth_open90 | null | 1,240은 문을 105°(최대)로 연 깊이. 90°도 아니고 각도가 적혀 있어 depth_open_unspecified 도 아니라 어느 칸에도 넣지 않음. 칸 설계 확인 필요 | |
| rr40 | rear_clearance | null | 뒷벽 여유 숫자 없음('최소 700'만). 700-688 계산은 금지라 null | |
| rr40 | width | 595 | 595는 두 대 중 오른쪽(유리문) 제품 아래에만 적힘. 왼쪽 제품 폭은 따로 없어 같은 폭으로 보고 채택 | |
| rq58 | depth_open90 | 1454 | '(후면핸들 포함)(중실 인출 기준)' — 문 90°+가운데 서랍 인출 상태 깊이. rf75c 와 같은 판단 | |
| rq58 | open_angle_max | [125] | 문 둘이 그려졌으나 각도는 왼쪽 하나에만 적힘 | |
| rt21m | rear_clearance | "1" | 본문 '1" minimum clearance at rear'. 그림에는 뒤 2"로 그려져 있어 충돌 | |
| rt21m | side_clearance | "3/8" | 본문 '3/8" at sides and top'. 그림에는 옆 2"로 그려져 있어 충돌 | |
| rt21m | side_clearance_open90 | "2.5" | 본문 '2.5" of clearance on hinge side ... where handle may make contact' — 90°라고 명시되지 않음 | |
| rt21m | depth_open90 | null | 59 7/8 은 121°(최대) 열림 깊이. 90°도 아니고 각도가 적혀 있어 unspecified 도 아님. 칸 없음 | |
| lmwc23 | depth_open90 | "43 3/8" | 같은 문서 1쪽은 각도 없이, 2쪽은 90°로 적음. 2쪽 기준 depth_open90 으로 두고 depth_open_unspecified 는 null | |
| lsxs22 | rear_clearance | null | 'Installation Clearance 2"' 만 있고 뒤·옆·위 구분이 없음. 배정할 수 없어 rear/top/side 모두 null | |

## 끝나면

틀린 줄은 채팅이나 로그로 알려 주면 `gold_main.json` 을 고치고 다시 채점한다(`python score.py runs/2026-09-28_claude_blind_main --gold fixtures/gold_main.json`).
점수가 떨어질 수 있다. 그게 정상이다.
