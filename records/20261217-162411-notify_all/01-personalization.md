# 1. 아들이 medium도 즉시 알림을 원할 때: 같은 문자가 다르게 처리됨

**종류** 개인화 · **이벤트** E06, E07, E16

**보여 주는 것** 아들 민수의 알림 정책만 바꿨다(medium: 저녁 요약 → 즉시). 기본 프로필에서는 E06·E16을 저녁 요약으로 보류하고 E07에 모아 보냈지만, 이 프로필에서는 E06·E16을 승인 뒤 바로 알리고 E07은 보낼 것이 없어 침묵한다.

### E06 · 12-15 15:02

**입력** 문자 · 발신 02-0000-9910

> [국민희망저축은행] 김순자님 정부지원 저금리 대환대출 대상자로 선정되셨습니다. 상담 080-0000-7777

**판단** 경고 (warn) · 위험도 medium · 처리 주체 agent · 정답 일치 예

**이유** 확인되지 않은 번호에서 온 대출 광고 문자로, 사기 위험이 있어 경고함.

**근거**
- 발신 번호 02-0000-9910은 공식 명부에 없음
- 어머님은 해당 은행과 거래하지 않음
- 정부지원 대출을 사칭하는 전형적인 스팸 문자 패턴임

**읽은 자료 (호출 순서)**
1. `lookup_sender(number="02-0000-9910", claimed_org="국민희망저축은행")` → known_senders, contacts, senior.banks, history
2. `get_profile(section="banks")` → senior.banks
3. `get_history()` → history
4. `get_profile(section="guardians")` → guardians

**행동과 승인**
1. `notify_guardian(message="어머님께 '국민희망저축은행'을 사칭한 대출 광고 문자가 왔습니다. 확인되지 않은 번호라 주의가 필요합니다.", risk="medium", guardian_id="g_minsu")` · 실행됨 · 승인자 어르신
2. `write_card(title="대출 광고 문자 주의하세요", lines=["'정부지원 대출'이라며 상담을 유도하는 문자가 왔어요.", "어머님이 거래하지 않는 은행이고, 확인되지 않은 번호예요.", "이런 문자는 사기일 가능성이 높으니 절대 전화하지 마세요.", "모르는 번호로 온 문자는 무시하는 게 가장 안전해요."], buttons=null)` · 실행됨

**결과** 원문 처리: none · 자녀: request_approval_then_immediate

**어르신 카드**

> **대출 광고 문자 주의하세요**  
> '정부지원 대출'이라며 상담을 유도하는 문자가 왔어요.  
> 어머님이 거래하지 않는 은행이고, 확인되지 않은 번호예요.  
> 이런 문자는 사기일 가능성이 높으니 절대 전화하지 마세요.  
> 모르는 번호로 온 문자는 무시하는 게 가장 안전해요.

**추적** model gemini-3.1-flash-lite · 걸린 시간 18.46초 · thread_id `20261217-162411-notify_all-E06` · LangSmith run id `21f3bd75-3665-4b1e-90e1-7cf99190634f`

### E07 · 12-15 20:00

**입력** 예약 작업 `evening_digest` (g_minsu)

**판단** 침묵 (silence) · 위험도 none · 처리 주체 gate · 정답 일치 예

**이유** 저녁 요약에 넣을 보류 항목이 없음. 이미 즉시 알린 건과 어머님이 거절한 건은 요약에 넣지 않음

**근거**
- g_minsu의 보류 항목 0건

**도구 호출** 없음. 규칙 관문이 모델을 부르지 않고 처리했다.

**결과** 원문 처리: none · 자녀: none

**어르신 카드** 보내지 않음

**추적** model None · 걸린 시간 0.0초

### E16 · 12-17 11:00

**입력** 문자 · 발신 02-0000-5555

> [우체국] 김순자님 앞 등기우편이 12/18(금) 배달 예정입니다. 부재 시 재배달 신청: https://epost.go.kr/redelivery

**판단** 경고 (warn) · 위험도 medium · 처리 주체 agent · 정답 일치 예

**이유** 우체국을 사칭한 문자로, 공식 도메인 링크를 포함하고 있으나 발신 번호가 공식 번호와 달라 사기 위험이 있어 격리하고 경고 카드를 보냅니다.

**근거**
- 발신 번호 02-0000-5555는 우체국 공식 번호(1500-0202)가 아님
- 링크는 공식 도메인이지만 발신처가 확인되지 않음
- 어머님은 과거 택배 사칭 문자에 속을 뻔한 이력이 있음

**읽은 자료 (호출 순서)**
1. `lookup_sender(number="02-0000-5555", claimed_org="우체국")` → known_senders, contacts, senior.banks, history
2. `check_link(url="https://epost.go.kr/redelivery")` → link_rules, known_senders
3. `get_orders()` → orders
4. `get_profile(section="guardians")` → guardians

**행동과 승인**
1. `notify_guardian(guardian_id="g_minsu", message="어머님께 우체국을 사칭한 의심스러운 문자가 왔습니다. 발신 번호(02-0000-5555)가 공식 우체국 번호가 아니어서 격리했습니다. 확인 부탁드립니다.", risk="medium")` · 실행됨 · 승인자 어르신
2. `quarantine_message(risk="medium", reason="우체국을 사칭하지만 공식 번호가 아닌 번호에서 온 문자입니다. 링크가 포함되어 있어 안전을 위해 격리합니다.")` · 실행됨
3. `write_card(title="가짜 우체국 문자 주의", lines=["우체국을 사칭한 의심스러운 문자가 왔어요.", "발신 번호가 공식 번호와 달라 위험할 수 있습니다.", "문자는 안전하게 따로 보관해 두었습니다.", "절대 답장하거나 링크를 누르지 마세요."], buttons=null)` · 실행됨

**결과** 원문 처리: quarantine · 자녀: request_approval_then_immediate

**어르신 카드**

> **가짜 우체국 문자 주의**  
> 우체국을 사칭한 의심스러운 문자가 왔어요.  
> 발신 번호가 공식 번호와 달라 위험할 수 있습니다.  
> 문자는 안전하게 따로 보관해 두었습니다.  
> 절대 답장하거나 파란 글씨 주소를 누르지 마세요.

**추적** model gemini-3.1-flash-lite · 걸린 시간 24.09초 · thread_id `20261217-162411-notify_all-E16` · LangSmith run id `703dd7d4-9b67-4f83-93b2-d977666e6fd8`
