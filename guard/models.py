"""데이터 모델: 입력 이벤트, 에이전트의 최종 판단, 안내 카드."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DecisionType = Literal["act", "warn", "confirm", "correct", "hold", "silence"]
Risk = Literal["none", "low", "medium", "high"]
CaseStatus = Literal["열림", "경고함", "보류", "승인 대기", "확인 중", "완료", "거절됨"]

DECISION_KO = {
    "act": "안내",
    "warn": "경고",
    "confirm": "가족 확인",
    "correct": "정정",
    "hold": "보류",
    "silence": "침묵",
}


class Event(BaseModel):
    """재생기가 넣어 주는 입력 이벤트 한 건 (events.jsonl의 한 줄)."""

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    id: str
    ts: str
    type: Literal["sms_received", "scheduled", "senior_request"]
    sender: str | None = Field(default=None, alias="from")
    text: str | None = None
    job: str | None = None
    guardian_id: str | None = None


class Decision(BaseModel):
    """이 이벤트에 대한 최종 판단. 필요한 도구를 모두 쓴 뒤 마지막에 한 번만 낸다."""

    decision: DecisionType = Field(
        description=(
            "act=진짜 문자이고 어머님이 할 일이 있어 안내, warn=사기·위험 경고, "
            "confirm=가족 사칭 의심이라 진짜 가족에게 확인, correct=기존 일정·상태가 바뀌어 정정, "
            "hold=위험하지만 급하지 않아 보류, silence=할 일이 없어 아무것도 하지 않음"
        )
    )
    risk: Risk = Field(description="이 문자(또는 관련 사건)의 위험도")
    reason: str = Field(description="판단 근거. 조회한 자료의 구체적인 사실을 들어 한두 문장 (한국어)")
    evidence: list[str] = Field(
        default_factory=list,
        description="근거가 된 사실 목록. 예: '발신 번호 010-9183-4421은 공식 명부에 없음'",
    )
    related_case_id: str | None = Field(
        default=None,
        description="이번 이벤트가 이어지는 기존 사건 ID (find_cases 결과의 case_id). 새 사건이면 null",
    )
    related_case_status: CaseStatus | None = Field(
        default=None,
        description="related_case_id 사건의 새 상태. 예: 진짜 가족이 '나 아니야'라고 답하면 '완료'",
    )


class Card(BaseModel):
    """어머님 화면에 보여 주는 안내 카드."""

    event_id: str
    decision: DecisionType | None = None
    title: str
    lines: list[str]
    buttons: list[str] = Field(default_factory=list)
    replaced_terms: dict[str, str] = Field(default_factory=dict)
