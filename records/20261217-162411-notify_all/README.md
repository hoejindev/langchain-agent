# 핵심 실행 기록 · 20261217-162411-notify_all

- 프로필: notify_all · 모델: google_genai:gemini-3.1-flash-lite
- LangSmith 추적: 켜짐 (프로젝트 senior-phone-guard, 각 기록의 run id로 검색)
- 이 실행의 채점: 18/18 전 항목 통과

각 기록은 입력 → 읽은 자료 → 도구 호출과 승인 → 최종 행동이나 보류 사유 순서로 따라갈 수 있다. 원본은 같은 폴더의 `decisions.jsonl`(이 사례들의 결정 로그 줄)과 `cards.html`(카드 화면)이다.

| # | 종류 | 사례 | 이벤트 | 판단 · 위험도 | 정답 일치 |
|---|---|---|---|---|---|
| 1 | 개인화 | [아들이 medium도 즉시 알림을 원할 때: 같은 문자가 다르게 처리됨](01-personalization.md) | E06, E07, E16 | warn · medium → silence · none → warn · medium | 예 / 예 / 예 |
