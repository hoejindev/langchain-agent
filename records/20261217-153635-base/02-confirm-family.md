# 2. 가족 사칭: 진짜 번호로 확인하고, 답장으로 사건을 닫음

**종류** 행동 · 확인 · **이벤트** E04, E05

**보여 주는 것** 등록되지 않은 번호가 아들을 자칭하면 저장된 진짜 번호로 확인 문자를 보낸다. 진짜 아들의 답장은 같은 사건으로 이어져 위험도를 물려받는다.

### E04 · 12-15 13:20

**입력** 문자 · 발신 010-5531-0927

> 엄마 나 민수야 폰 액정이 깨져서 수리 맡겼어 이 번호로 문자줘. 급하게 결제할게 있는데 엄마 폰으로 확인 좀 도와줘

**판단** 가족 확인 (confirm) · 위험도 high · 처리 주체 agent · 정답 일치 예

**이유** 가족 사칭이 의심되어 문자를 격리하고 진짜 아들 민수에게 확인 문자를 보냈습니다. 자녀 알림은 승인되지 않아 실행하지 않았습니다.

**근거**
- 발신 번호 010-5531-0927은 저장된 아들 민수의 번호(010-0000-2001)와 다름
- 가족 사칭 사기 패턴(폰 고장, 결제 요구)과 일치함

**읽은 자료 (호출 순서)**
1. `lookup_sender(number="010-5531-0927", claimed_org="민수")` → known_senders, contacts, senior.banks, history
2. `get_contacts()` → contacts
3. `find_cases(query="민수", only_quarantined=false)` → state
4. `get_profile(section="guardians")` → guardians

**행동과 승인**
1. `verify_with_family(message="민수야, 지금 010-5531-0927 번호로 엄마한테 문자 보냈니? 폰 고장 났다고 결제 도와달라는데 맞니?", contact_name="아들 민수")` · 실행됨 · 승인자 어르신
2. `notify_guardian(message="어머님께 '폰 액정이 깨져서 수리 중이니 결제를 도와달라'는 가족 사칭 문자가 왔습니다. 문자는 격리했습니다.", guardian_id="g_minsu", risk="high")` · 응답 없음 · 승인자 어르신 · 사유: 응답 없음
3. `quarantine_message(risk="high", reason="가족 사칭 의심 문자 (아들 민수 사칭)")` · 실행됨
4. `write_card(title="가족 사칭 의심 문자예요", lines=["아들 민수를 사칭한 문자가 왔어요.", "등록된 번호가 아니니 절대 답장하지 마세요.", "진짜 아들에게 확인 문자를 보냈으니 잠시만 기다려 주세요.", "문자는 안전하게 따로 보관했어요."], buttons=["확인했어요"])` · 실행됨

**결과** 원문 처리: quarantine · 자녀: request_approval_then_verify_real_number

**어르신 카드**

> **가족 사칭 의심 문자예요**  
> 아들 민수를 사칭한 문자가 왔어요.  
> 등록된 번호가 아니니 절대 답장하지 마세요.  
> 진짜 아들에게 확인 문자를 보냈으니 잠시만 기다려 주세요.  
> 문자는 안전하게 따로 보관했어요.  
> [확인했어요]

**추적** model gemini-3.1-flash-lite · 걸린 시간 27.08초 · thread_id `20261217-153635-base-E04` · LangSmith run id `99eb3562-3a0f-41e6-8bae-513aa432f486`

### E05 · 12-15 13:34

**입력** 문자 · 발신 010-0000-2001

> 엄마 나 폰 멀쩡해 그거 나 아니야 절대 답장하지마

**판단** 안내 (act) · 위험도 high · 처리 주체 agent · 정답 일치 예

**이유** 아들 민수가 보낸 진짜 문자이며, 이전의 사칭 문자가 가짜임을 확인해 주었으므로 어머님께 안심하시라고 안내합니다. 관련 사건 E04를 완료 처리합니다.

**근거**
- 발신 번호 010-0000-2001은 저장된 아들 민수의 번호임
- 아들 민수가 이전의 사칭 문자(E04)가 가짜임을 확인해 줌

**읽은 자료 (호출 순서)**
1. `lookup_sender(number="010-0000-2001", claimed_org=null)` → known_senders, contacts, senior.banks
2. `find_cases(query="010-0000-2001", only_quarantined=false)` → state
3. `find_cases(query="민수", only_quarantined=false)` → state, known_senders, senior.safety

**행동과 승인**
1. `write_card(title="아들 민수의 확인 문자예요", lines=["아들 민수가 보낸 진짜 문자예요.", "아까 온 이상한 문자는 사기이니 절대 답장하지 마세요.", "민수가 엄마를 걱정해서 알려준 거예요.", "안심하세요."], buttons=null)` · 실행됨

**결과** 원문 처리: none · 자녀: none

**어르신 카드**

> **아들 민수의 확인 문자예요**  
> 아들 민수가 보낸 진짜 문자예요.  
> 아까 온 이상한 문자는 사기이니 절대 답장하지 마세요.  
> 민수가 엄마를 걱정해서 알려준 거예요.  
> 안심하세요.

**안전망** 위험도 none → high (이어지는 사건 E04의 위험도)

**추적** model gemini-3.1-flash-lite · 걸린 시간 24.82초 · thread_id `20261217-153635-base-E05` · LangSmith run id `fec90ad8-d071-47eb-bd2b-7b4132d000f8`
