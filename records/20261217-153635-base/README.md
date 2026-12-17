# 핵심 실행 기록 · 20261217-153635-base

- 프로필: base · 모델: google_genai:gemini-3.1-flash-lite
- LangSmith 추적: 켜짐 (프로젝트 senior-phone-guard, 각 기록의 run id로 검색)
- 이 실행의 채점: 18/18 전 항목 통과

각 기록은 입력 → 읽은 자료 → 도구 호출과 승인 → 최종 행동이나 보류 사유 순서로 따라갈 수 있다. 원본은 같은 폴더의 `decisions.jsonl`(이 사례들의 결정 로그 줄)과 `cards.html`(카드 화면)이다.

| # | 종류 | 사례 | 이벤트 | 판단 · 위험도 | 정답 일치 |
|---|---|---|---|---|---|
| 1 | 행동 | [가짜 택배 문자: 즉시 격리하고 승인 뒤 자녀에게 알림](01-act-scam.md) | E02, E03 | warn · high → silence · high | 예 / 예 |
| 2 | 행동 · 확인 | [가족 사칭: 진짜 번호로 확인하고, 답장으로 사건을 닫음](02-confirm-family.md) | E04, E05 | confirm · high → act · high | 예 / 예 |
| 3 | 정정 · 중복 침묵 | [병원 예약 변경: 달력을 고치고, 같은 문자가 또 오면 침묵](03-correct-duplicate.md) | E09, E10 | correct · none → silence · none | 예 / 예 |
| 4 | 보류 | [대출 광고: 자녀 정책에 따라 저녁 요약으로 미룸](04-hold-digest.md) | E06, E07 | warn · medium → act · none | 예 / 예 |
| 5 | 승인 거절 | [지원금 사칭: 어르신의 복원 요청을 자녀가 거절](05-reject-restore.md) | E13, E18 | warn · high → warn · high | 예 / 예 |
| 6 | 침묵 | [소액 결제와 자격 없는 안내: 알리지 않음](06-silence.md) | E08, E12 | silence · none → silence · none | 예 / 예 |
