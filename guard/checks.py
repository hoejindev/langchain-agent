"""자기 점검: 에이전트가 낸 판단과 실제로 한 행동이 서로 맞는지 확인한다.

맞지 않으면 무엇이 빠졌는지 알려 주고 에이전트에게 한 번 더 기회를 준다.
정답을 알려 주는 것이 아니라, 에이전트 자신이 고른 판단의 정의에 비춰 빠진 행동만 짚는다.
"""

from __future__ import annotations

import re

from .models import Decision
from .store import World

_STEPS = re.compile(r"[①②③④⑤]|(^|\s)\d[.)]\s|누르기|누르세요")
_BENEFIT = re.compile(r"지원금|지원 사업|지원사업|혜택|난방비")


def consistency_issues(world: World, d: Decision) -> list[str]:
    tr = world.trace
    assert tr is not None
    ev = tr.event
    attempted = {a["tool"]: a["status"] for a in tr.actions}
    issues: list[str] = []

    if ev.type == "scheduled" and ev.job == "evening_digest":
        if "send_digest" not in attempted:
            issues.append("보류 항목이 있는데 send_digest를 부르지 않았어요.")
        if d.risk != "none":
            issues.append("저녁 요약 이벤트 자체는 위험한 문자가 아니므로 risk는 none이에요.")
        if attempted.get("send_digest") == "executed" and d.decision != "act":
            issues.append("요약을 보냈으므로 decision은 act예요.")
        return issues

    if d.decision != "silence" and tr.card is None:
        issues.append(f"decision이 {d.decision}인데 어머님 카드를 쓰지 않았어요. write_card로 카드를 쓰세요.")

    if d.decision == "confirm":
        contact = world.ctx.contact_by_phone(ev.sender) if ev.type == "sms_received" else None
        if contact:
            issues.append(
                f"이 번호는 저장된 연락처({contact['name']})예요. confirm은 등록되지 않은 번호가 가족을 자칭할 때만 "
                "써요. 진짜 가족이 보낸 문자로 다시 판단하세요."
            )
        elif attempted.get("verify_with_family") not in ("executed", "rejected", "no_response", "rejected_by_policy"):
            issues.append("confirm이면 verify_with_family로 저장된 진짜 가족 번호에 확인해야 해요. "
                          "contact_name은 get_contacts에 있는 이름(예: '아들 민수')을 쓰세요.")

    issues += evidence_issues(world, d)

    if d.decision == "correct" and "update_calendar" not in attempted:
        issues.append("correct이면 update_calendar로 달력 변경을 요청해야 해요. get_calendar로 일정 ID를 확인하세요.")

    return issues


def evidence_issues(world: World, d: Decision) -> list[str]:
    """판단에 쓴 말에 비해 확인하지 않은 자료가 있으면 짚는다."""
    tr = world.trace
    assert tr is not None
    ev = tr.event
    read = tr.sources
    tools_used = {r["tool"] for r in tr.reads}
    attempted = {a["tool"] for a in tr.actions}
    card_text = " ".join([tr.card.title, *tr.card.lines]) if tr.card else ""
    issues: list[str] = []

    if ev.type == "sms_received" and "lookup_sender" not in tools_used:
        issues.append("발신 번호를 확인하지 않았어요. lookup_sender로 먼저 확인하세요.")
    if card_text and _STEPS.search(card_text) and "senior.device" not in read:
        issues.append("휴대폰 사용 방법을 안내하면서 어머님 기종을 확인하지 않았어요. get_profile(device)로 확인하고 "
                      "단계가 기종에 맞는지 보세요.")
    if (_BENEFIT.search(f"{ev.text or ''} {card_text}") and "benefits" not in read):
        issues.append("지원금 이야기가 나오는데 실제 지원 사업을 확인하지 않았어요. get_benefits로 확인하세요.")
    if (ev.type == "sms_received" and d.risk in ("medium", "high") and not world.ctx.sender_verified(ev.sender)
            and d.decision != "confirm"  # 가족 사칭은 자녀 알림 대신 진짜 가족 번호로 확인한다
            and "guardians" not in read):
        issues.append("위험도가 medium 이상인데 자녀 알림 정책을 확인하지 않았어요. get_profile(guardians)로 확인하고 "
                      "정책에 맞게 알림·보류를 정하세요."
                      + (" (이미 알림·보류를 했다면 정책과 맞는지만 확인하세요.)"
                         if attempted & {"notify_guardian", "hold_for_digest"} else ""))
    return issues


def recheck_message(issues: list[str]) -> str:
    lines = "\n".join(f"- {x}" for x in issues)
    return (
        "[자기 점검] 판단과 행동이 맞지 않거나, 확인하지 않은 자료가 있어요.\n"
        f"{lines}\n"
        "필요한 도구를 부르고, 확인한 자료 때문에 판단이 바뀌면 고친 뒤, Decision으로 다시 답하세요. "
        "이미 한 행동(격리, 알림 등)은 반복하지 마세요."
    )
