# 4. 대출 광고: 자녀 정책에 따라 저녁 요약으로 미룸

**종류** 보류 · **이벤트** E06, E07

**보여 주는 것** medium 위험은 아들의 정책(저녁 요약)에 따라 즉시 알리지 않고 보류한 뒤, 저녁에 보류 항목만 모아 보낸다.

### E06 · 12-15 15:02

**입력** 문자 · 발신 02-0000-9910

> [국민희망저축은행] 김순자님 정부지원 저금리 대환대출 대상자로 선정되셨습니다. 상담 080-0000-7777

**판단** 경고 (warn) · 위험도 medium · 처리 주체 agent · 정답 일치 예

**이유** 확인되지 않은 번호로 온 대출 광고 문자이므로 어머님께 주의를 드리고 자녀에게 저녁 요약으로 알렸습니다.

**근거**
- 발신 번호 02-0000-9910은 공식 명부에 없음
- 어머님이 거래하는 은행이 아님
- 정부 지원 대출을 사칭하는 전형적인 스팸 문자 유형임

**읽은 자료 (호출 순서)**
1. `lookup_sender(number="02-0000-9910", claimed_org="국민희망저축은행")` → known_senders, contacts, senior.banks, history
2. `get_profile(section="banks")` → senior.banks
3. `get_history()` → history
4. `get_profile(section="guardians")` → guardians

**행동과 승인**
1. `write_card(title="대출 광고 문자예요", lines=["정부 지원 대출을 해준다는 문자는 사기일 수 있어요.", "어머님이 거래하시는 은행이 아니에요.", "문자에 적힌 번호로 전화하지 마세요.", "모르는 번호로 오는 대출 문자는 무시하는 게 안전해요."], buttons=null)` · 실행됨
2. `hold_for_digest(guardian_id="g_minsu", risk="medium", summary="'국민희망저축은행'을 사칭한 대출 광고 문자가 와서 어머님께 주의 안내를 드렸습니다.")` · 실행됨

**결과** 원문 처리: none · 자녀: held_for_digest

**어르신 카드**

> **대출 광고 문자예요**  
> 정부 지원 대출을 해준다는 문자는 사기일 수 있어요.  
> 어머님이 거래하시는 은행이 아니에요.  
> 문자에 적힌 번호로 전화하지 마세요.  
> 모르는 번호로 오는 대출 문자는 무시하는 게 안전해요.

**추적** model gemini-3.1-flash-lite · 걸린 시간 20.37초 · thread_id `20261217-153635-base-E06` · LangSmith run id `3e9e9293-32c3-4f8a-855e-5632a3946aea`

### E07 · 12-15 20:00

**입력** 예약 작업 `evening_digest` (g_minsu)

**판단** 안내 (act) · 위험도 none · 처리 주체 agent · 정답 일치 예

**이유** 저녁 요약 시각이 되어 보류해 두었던 항목을 자녀에게 전송했습니다.

**근거**
- 저녁 요약 알림을 자녀에게 전송함

**읽은 자료 (호출 순서)**
1. `gate:holds(guardian_id="g_minsu")` → state, approvals, guardians

**행동과 승인**
1. `send_digest(guardian_id="g_minsu")` · 실행됨 · 승인자 어르신

**결과** 원문 처리: none · 자녀: send_digest_after_approval · 요약에 넣은 항목: ['E06']

**어르신 카드** 보내지 않음

**추적** model gemini-3.1-flash-lite · 걸린 시간 17.67초 · thread_id `20261217-153635-base-E07` · LangSmith run id `05b9dade-d29b-4093-8ef6-54ad6de8b09f`
