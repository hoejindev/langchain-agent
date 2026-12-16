"""자기 점검: 에이전트가 낸 판단과 실제로 한 행동이 서로 맞는지 확인한다.

맞지 않으면 무엇이 빠졌는지 알려 주고 에이전트에게 한 번 더 기회를 준다.
정답을 알려 주는 것이 아니라, 에이전트 자신이 고른 판단의 정의에 비춰 빠진 행동만 짚는다.
"""

from __future__ import annotations

from .models import Decision
from .store import World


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

    if d.decision == "correct" and "update_calendar" not in attempted:
        issues.append("correct이면 update_calendar로 달력 변경을 요청해야 해요. get_calendar로 일정 ID를 확인하세요.")

    return issues


def recheck_message(issues: list[str]) -> str:
    lines = "\n".join(f"- {x}" for x in issues)
    return (
        "[자기 점검] 판단과 행동이 맞지 않는 곳이 있어요.\n"
        f"{lines}\n"
        "필요한 도구를 부르거나 판단을 고친 뒤, Decision으로 다시 답하세요. "
        "이미 한 행동(격리, 알림 등)은 반복하지 마세요."
    )
