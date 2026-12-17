# 핵심 실행 기록

대회 제출물 "핵심 실행 기록 5건 이상(행동한 사례, 침묵·보류·승인 거절 사례 등)"을 담는 폴더다.
실행 한 번마다 `records/<run_id>/` 폴더가 하나씩 생긴다.

| 폴더 | 프로필 | 채점 | 담은 것 |
|---|---|---|---|
| [`20261217-153635-base/`](20261217-153635-base/README.md) | 기본 | 18/18 | 아래 사례 6건 |
| [`20261217-162411-notify_all/`](20261217-162411-notify_all/README.md) | 개인화 변형 (아들이 medium도 즉시 알림) | 18/18 | 기본과 처리가 달라지는 E06·E07·E16 |

## 고른 사례 6건 (기본 프로필)

| # | 종류 | 이벤트 | 보여 주는 것 |
|---|---|---|---|
| 1 | 행동 | E02, E03 | 가짜 택배 문자를 바로 격리하고, 승인 뒤 아들에게 알림. 재발송은 모델 없이 격리 |
| 2 | 행동 · 확인 | E04, E05 | 가족 사칭을 진짜 번호로 확인하고, 진짜 아들의 답장으로 사건을 닫음 |
| 3 | 정정 · 중복 침묵 | E09, E10 | 병원 예약 변경을 승인받아 달력에 반영하고, 같은 문자가 또 오면 침묵 |
| 4 | 보류 | E06, E07 | 대출 광고를 아들 정책에 따라 저녁 요약으로 미루고, 저녁에 모아 보냄 |
| 5 | 승인 거절 | E13, E18 | 어르신의 사기 문자 복원 요청을 아들이 거절해 격리 유지 |
| 6 | 침묵 | E08, E12 | 소액 결제와 자격 없는 지원 안내는 알리지 않음 |

각 기록은 입력 → 읽은 자료(도구 호출 순서) → 행동과 승인 → 최종 행동이나 보류 사유 → 어르신 카드 → 추적 id 순서로 적혀 있다.

## 만드는 법

LangSmith 추적을 켜면(`.env`의 `LANGSMITH_TRACING=true`와 키) 각 기록에 trace의 run id가 함께 남는다.

```bash
python -m guard.replay --profile base --model google_genai:gemini-3.1-flash-lite
python score.py runs/latest
python -m guard.records runs/latest
```

개인화 변형도 같은 방법으로 남긴다. `--profile notify_all`로 돌린 실행에서는 기본 프로필과 처리가 달라지는 E06·E07·E16만 `01-personalization.md` 한 건으로 정리한다.

```bash
python -m guard.replay --profile notify_all --model google_genai:gemini-3.1-flash-lite
python score.py runs/latest
python -m guard.records runs/latest
```

각 폴더에는 다음이 들어간다.

- `README.md`: 사례 목록과 정답 일치 여부
- `01-…md` ~ `06-…md`: 사례별 기록
- `decisions.jsonl`: 이 사례들의 결정 로그 원본
- `cards.html`, `score.md`, `run.json`: 카드 화면, 그 실행의 채점표, 실행 정보
