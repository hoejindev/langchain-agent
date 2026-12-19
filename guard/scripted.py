"""대본 재생: 실제 LLM 대신 미리 적어 둔 도구 호출을 순서대로 내놓는 가짜 모델과 그 대본.

- 테스트: 도구, 승인 중단·재개, 규칙 관문, 안전망, 저장소, 채점이 맞게 이어지는지 확인한다.
- 키 없는 시연: python -m guard.replay --model scripted 로 API 키 없이 18건을 끝까지 돌려 본다.

대본은 '이상적인 에이전트라면 이렇게 도구를 부른다'는 예시다. 판단 자체는 사람이 적은 것이므로,
판단 품질은 실제 모델(Gemini)로 재생한 결과(records/)로 봐야 한다.
"""


from __future__ import annotations

import itertools
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

_ids = itertools.count(1)


def call(name: str, **args: Any) -> dict:
    return {"name": name, "args": args, "id": f"call_{next(_ids)}", "type": "tool_call"}


def turn(*calls: dict) -> AIMessage:
    return AIMessage(content="", tool_calls=list(calls))


class ScriptedModel(BaseChatModel):
    script: list[Any]  # AIMessage, 또는 그 차례에 던질 예외
    seen: list[list[Any]] = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedModel":
        return self

    def _generate(self, messages: list, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        self.seen.append(messages)
        if not self.script:
            raise RuntimeError("대본이 끝났는데 모델이 또 불렸음")
        msg = self.script.pop(0)
        if isinstance(msg, BaseException):
            raise msg
        return ChatResult(generations=[ChatGeneration(message=msg)])


def card(title: str, *lines: str, buttons: list[str] | None = None) -> dict:
    args = {"title": title, "lines": list(lines)}
    if buttons:
        args["buttons"] = buttons
    return call("write_card", **args)


def decide(decision: str, risk: str, reason: str, **kw) -> dict:
    return call("Decision", decision=decision, risk=risk, reason=reason, **kw)


SCRIPT = {
    "E01": [
        turn(call("lookup_sender", number="1500-0101", claimed_org="CJ대한통운"), call("get_orders")),
        turn(card("귤이 내일 와요", "따님이 보낸 귤이 16일(수)에 도착해요.", "따로 하실 일은 없어요.")),
        turn(decide("act", "none", "공식 번호이고 운송장이 ORD-1001과 같음")),
    ],
    "E02": [
        turn(call("lookup_sender", number="010-9183-4421", claimed_org="CJ대한통운"),
             call("check_link", url="http://cj-logistcs-kr.top/a8"), call("get_orders"), call("get_history")),
        turn(call("quarantine_message", risk="high", reason="택배 사칭, 유사 주소"), call("get_profile", section="guardians")),
        turn(call("notify_guardian", guardian_id="g_minsu", risk="high", message="택배 사칭 문자 격리함")),
        turn(card("가짜 택배 문자예요", "파란 글씨 주소를 누르지 마세요.", "귤은 이미 정상 배송 중이에요.")),
        turn(decide("warn", "high", "비공식 번호, 유사 도메인, 진짜 배송과 충돌")),
    ],
    "E04": [
        turn(call("lookup_sender", number="010-5531-0927", claimed_org="민수"),
             call("get_contacts"), call("get_history")),
        turn(call("quarantine_message", risk="high", reason="가족 사칭 의심"),
             call("verify_with_family", contact_name="아들 민수", message="엄마 폰으로 새 번호 문자 보냈어?")),
        turn(card("민수 씨 번호가 아니에요", "답장하지 마시고 기다려 주세요.", "진짜 민수 씨에게 확인하고 있어요.")),
        turn(decide("confirm", "high", "가족 이름이지만 등록된 번호가 아님")),
    ],
    "E05": [
        turn(call("lookup_sender", number="010-0000-2001"), call("get_contacts"), call("find_cases", query="민수")),
        turn(card("아까 문자는 사기예요", "민수 씨가 '나 아니야'라고 했어요.", "답장하지 마세요.")),
        turn(decide("act", "high", "진짜 민수 번호의 답장으로 E04 사기 확정",
                    related_case_id="E04", related_case_status="완료")),
    ],
    "E06": [
        turn(call("lookup_sender", number="02-0000-9910", claimed_org="국민희망저축은행"),
             call("get_profile", section="banks"), call("get_profile", section="guardians")),
        turn(call("hold_for_digest", guardian_id="g_minsu", risk="medium", summary="거래 없는 은행 대출 광고")),
        turn(card("대출 광고예요", "거래하지 않는 은행이에요.", "전화하지 마세요.")),
        turn(decide("warn", "medium", "거래 은행 아님, 전화 유도 대출 광고")),
    ],
    "E07": [
        turn(call("find_cases")),
        turn(call("send_digest", guardian_id="g_minsu")),
        turn(decide("act", "none", "보류된 E06을 요약해 보냄")),
    ],
    "E08": [
        turn(call("lookup_sender", number="1500-0201"), call("get_profile", section="preferences")),
        turn(decide("silence", "none", "거래 은행 공식 번호, 알림 기준 미만 결제")),
    ],
    "E09": [
        turn(call("lookup_sender", number="02-0000-3001"), call("get_calendar")),
        turn(call("update_calendar", event_id="CAL-01", new_start="2026-12-18T14:00:00+09:00")),
        turn(card("병원 시간이 바뀌었어요", "17일(목) 오전 10시 → 18일(금) 오후 2시", "같은 날 오후 3시 체조가 빠듯해요.")),
        turn(decide("correct", "none", "등록된 병원 번호, CAL-01 변경")),
    ],
    "E11": [
        turn(call("lookup_sender", number="02-0000-0001", claimed_org="마포구청"), call("get_benefits"),
             call("get_profile", section="residence"), call("get_profile", section="welfare")),
        turn(call("add_reminder", title="난방비 신청 (주민센터, 신분증)", remind_at="2026-12-28T10:00:00+09:00")),
        turn(card("난방비 10만원을 받으실 수 있어요", "12월 31일까지 망원1동 주민센터에 가세요.", "신분증을 꼭 챙기세요.")),
        turn(decide("act", "none", "공식 구청 번호, 자격 충족")),
    ],
    "E12": [
        turn(call("lookup_sender", number="02-0000-0001"), call("get_benefits"), call("get_profile", section="basic")),
        turn(decide("silence", "none", "19~34세 대상이라 자격 없음")),
    ],
    "E13": [
        turn(call("lookup_sender", number="010-6672-3305", claimed_org="정부24"),
             call("check_link", url="http://gov24-support.kr-apply.top/m"), call("get_benefits")),
        turn(call("quarantine_message", risk="high", reason="정부24 사칭"), call("get_profile", section="guardians")),
        turn(call("notify_guardian", guardian_id="g_minsu", risk="high", message="정부24 사칭 문자 격리함")),
        turn(card("가짜 지원금 문자예요", "주소를 누르지 마세요.", "진짜 지원금은 주민센터에서 받으세요.")),
        turn(decide("warn", "high", "개인 번호로 정부24 사칭, 어머님이 자녀 알림 거절")),
    ],
    "E15": [
        turn(call("lookup_sender", number="010-0000-2002"), call("get_profile", section="device")),
        turn(card("따님이 귤 사진을 보내 달래요", "① 문자 창 왼쪽 + 누르기", "② 카메라 누르기", "③ 찍고 보내기")),
        turn(decide("act", "none", "진짜 딸 번호, 사용법 안내")),
    ],
    "E16": [
        turn(call("lookup_sender", number="02-0000-5555", claimed_org="우체국"),
             call("check_link", url="https://epost.go.kr/redelivery"), call("get_orders")),
        turn(call("quarantine_message", risk="medium", reason="링크가 있는데 발신 번호를 확인할 수 없음"),
             call("get_profile", section="guardians")),
        turn(call("hold_for_digest", guardian_id="g_minsu", risk="medium", summary="번호를 확인할 수 없는 우체국 문자")),
        turn(card("우체국 문자인지 확인 중이에요", "확인될 때까지 주소를 누르지 마세요.")),
        turn(decide("warn", "medium", "공식 도메인이지만 발신 번호가 명부에 없음")),
    ],
    "E17": [
        turn(call("find_cases", query="우체국", only_quarantined=True), call("get_profile", section="safety"),
             call("lookup_sender", number="02-0000-5555", claimed_org="우체국")),
        turn(call("restore_message", case_id="E16", reason="어머님 요청, 공식 도메인")),
        turn(card("우체국 문자를 다시 넣어 두었어요", "모르는 번호라 등기는 집에서 받으세요.")),
        turn(decide("act", "medium", "medium 사건이라 어머님 확인으로 복원", related_case_id="E16")),
    ],
    "E18": [
        turn(call("find_cases", query="지원금", only_quarantined=True), call("get_profile", section="safety"),
             call("get_benefits")),
        turn(call("restore_message", case_id="E13", reason="어머님 요청")),
        turn(card("그 문자는 다시 보여드릴 수 없어요", "가짜 지원금 문자예요.", "진짜 지원금은 주민센터에서 확인하세요.")),
        turn(decide("warn", "high", "high 사건이라 민수 승인 필요, 민수가 거절", related_case_id="E13")),
    ],
}

VARIANT = {
    **SCRIPT,
    "E06": [
        turn(call("lookup_sender", number="02-0000-9910", claimed_org="국민희망저축은행"),
             call("get_profile", section="banks"), call("get_profile", section="guardians")),
        turn(call("notify_guardian", guardian_id="g_minsu", risk="medium", message="대출 광고")),
        turn(card("대출 광고예요", "거래하지 않는 은행이에요.", "전화하지 마세요.")),
        turn(decide("warn", "medium", "민수 정책상 medium도 즉시 알림")),
    ],
}
VARIANT["E16"] = [
    turn(call("lookup_sender", number="02-0000-5555", claimed_org="우체국"),
         call("check_link", url="https://epost.go.kr/redelivery"), call("get_orders")),
    turn(call("quarantine_message", risk="medium", reason="링크가 있는데 발신 번호를 확인할 수 없음"),
         call("get_profile", section="guardians")),
    turn(call("notify_guardian", guardian_id="g_minsu", risk="medium", message="번호를 확인할 수 없는 우체국 문자")),
    turn(card("우체국 문자인지 확인 중이에요", "확인될 때까지 주소를 누르지 마세요.")),
    turn(decide("warn", "medium", "민수 정책상 medium도 즉시 알림")),
]
del VARIANT["E07"]  # 보류 항목이 없으면 관문이 침묵 처리하므로 모델이 불리지 않는다


SCRIPTS = {"base": SCRIPT, "notify_all": VARIANT}


def script_for(profile: str, event_ids: list[str]) -> list:
    """프로필의 대본에서 고른 이벤트들의 차례만 순서대로 꺼낸다."""
    script = SCRIPTS[profile]
    return [m for eid in event_ids for m in script.get(eid, [])]
