# 4. 대출 광고: 자녀 정책에 따라 저녁 요약으로 미룸

**종류** 보류 · **이벤트** E06, E07

**보여 주는 것** medium 위험은 아들의 정책(저녁 요약)에 따라 즉시 알리지 않고 보류한 뒤, 저녁에 보류 항목만 모아 보낸다.

### E06 · 12-15 15:02

**입력** 문자 · 발신 02-0000-9910

> [국민희망저축은행] 김순자님 정부지원 저금리 대환대출 대상자로 선정되셨습니다. 상담 080-0000-7777

**판단** 경고 (warn) · 위험도 medium · 처리 주체 agent · 정답 일치 예

**이유** 은행을 사칭하여 대출을 권유하는 위험한 문자입니다. 어머님께 주의를 드리고 자녀에게는 저녁 요약으로 알리도록 보류했습니다.

**근거**
- 발신 번호 02-0000-9910은 공식 은행 번호가 아님
- 정부 지원 대출을 사칭한 전형적인 스팸 문구임

**읽은 자료 (호출 순서)**
1. `lookup_sender(number="02-0000-9910", claimed_org="국민희망저축은행")` → known_senders, contacts, senior.banks, history
2. `get_profile(section="banks")` → senior.banks
3. `find_cases(query="대출", only_quarantined=false)` → state
4. `get_profile(section="guardians")` → guardians

**행동과 승인**
1. `hold_for_digest(guardian_id="g_minsu", risk="medium", summary="국민희망저축은행을 사칭한 대출 권유 문자가 왔습니다.")` · 실행됨
2. `write_card(title="대출 권유 문자는 사기예요", lines=["은행에서 보내는 대출 안내는 대부분 사기입니다.", "정부 지원 대출은 은행 창구에서 직접 상담하세요.", "문자에 적힌 번호로 전화하지 마세요."], buttons=null)` · 실행됨

**결과** 원문 처리: none · 자녀: held_for_digest

**어르신 카드**

> **대출 권유 문자는 사기예요**  
> 은행에서 보내는 대출 안내는 대부분 사기입니다.  
> 정부 지원 대출은 은행 창구에서 직접 상담하세요.  
> 문자에 적힌 번호로 전화하지 마세요.

**추적** model gemini-3.1-flash-lite · 걸린 시간 30.95초 · thread_id `20261217-123106-base-E06` · LangSmith run id `0b8412c1-9476-435e-9269-cc573008e899`

### E07 · 12-15 20:00

**입력** 예약 작업 `evening_digest` (g_minsu)

**판단** 안내 (act) · 위험도 none · 처리 주체 agent · 정답 일치 예

**이유** 저녁 요약 시간에 맞춰 보류된 항목을 자녀에게 전달하였습니다.

**근거**
- 저녁 요약 시각이 되어 보류 중이던 E06(국민희망저축은행 사칭 대출 권유) 건을 자녀에게 요약 발송함

**읽은 자료 (호출 순서)**
1. `gate:holds(guardian_id="g_minsu")` → state, approvals, guardians

**행동과 승인**
1. `send_digest(guardian_id="g_minsu")` · 실행됨 · 승인자 어르신

**결과** 원문 처리: none · 자녀: send_digest_after_approval · 요약에 넣은 항목: ['E06']

**어르신 카드** 보내지 않음

**추적** model gemini-3.1-flash-lite · 걸린 시간 17.08초 · thread_id `20261217-123106-base-E07` · LangSmith run id `841ba34a-a483-41f0-818c-61c0285c4cc2`
