"""행동 도구.

- 내부 행동 (승인 없음): write_card, hold_for_digest, quarantine_message
  격리는 위험을 줄이는 행동이라 승인 없이 즉시 실행한다.
- 외부 행동 (승인 필요, GATED_TOOLS): restore_message, notify_guardian, verify_with_family,
  update_calendar, add_reminder, send_digest
  이 도구들은 Deep Agents의 interrupt_on에 걸려서, 승인을 받아야만 함수 본문이 실행된다.
  거절되거나 응답이 없으면 본문은 실행되지 않고 approvals.py가 기록을 남긴다.

외부 발송은 모두 가상이다. 실제 문자를 보내지 않고 runs/<id>/outbox/에 파일로 남긴다.
"""

from __future__ import annotations

import re

from langchain_core.tools import BaseTool, tool

from .models import Card
from .store import World, defang, dumps, extract_links

GATED_TOOLS = (
    "restore_message",
    "notify_guardian",
    "verify_with_family",
    "update_calendar",
    "add_reminder",
    "send_digest",
)

_LINKISH = re.compile(
    r"(https?://|hxxps?://|www\.|\[\.\]|\b[\w-]+\.(com|kr|net|org|top|xyz|icu|click|shop|io)\b)",
    re.IGNORECASE,
)

# 지킴이는 문자를 지우지 않는다. 위험한 문자는 격리함에 보관하므로 카드도 '삭제'를 말하면 안 된다.
_DELETE_WORDS = re.compile(r"삭제|지우|지워|지운")


def make_act_tools(world: World) -> list[BaseTool]:
    ctx = world.ctx

    @tool
    def write_card(title: str, lines: list[str], buttons: list[str] | None = None) -> str:
        """어머님 화면에 보여 줄 안내 카드를 쓴다. 이벤트당 한 장이며, 다시 쓰면 덮어쓴다.

        규칙: 짧고 쉬운 존댓말, 한 번에 한 가지 행동만. 인터넷 주소는 절대 넣지 않는다.

        Args:
            title: 카드 제목 한 줄 (예: "가짜 택배 문자예요")
            lines: 본문 줄 목록 (프로필의 max_card_lines 이하, 보통 4줄)
            buttons: 어머님이 누를 버튼 (예: ["네", "아니요"]). 물어볼 게 없으면 생략
        """
        prefs = ctx.senior["preferences"]
        max_lines = prefs.get("max_card_lines", 4)
        if len(lines) > max_lines:
            return f"실패: 본문은 {max_lines}줄 이하여야 해요. 지금 {len(lines)}줄이에요. 줄여서 다시 쓰세요."
        joined = " ".join([title, *lines])
        if _LINKISH.search(joined):
            return "실패: 카드에 인터넷 주소를 넣을 수 없어요. 주소를 빼고 다시 쓰세요."
        if _DELETE_WORDS.search(joined):
            return ("실패: 지킴이는 문자를 지우지 않고 격리함에 보관해요. '삭제하세요'나 '지우겠습니다' 대신, "
                    "격리했으면 '안전하게 따로 보관했어요', 아니면 '누르지 마세요'처럼 쓰세요.")
        replaced: dict[str, str] = {}
        terms: dict[str, str] = prefs.get("avoid_terms", {})

        def _plain(s: str) -> str:
            for hard, easy in terms.items():
                if hard in s:
                    replaced[hard] = easy
                    s = s.replace(hard, easy)
            return s

        card = Card(
            event_id=world.event.id,
            title=_plain(title),
            lines=[_plain(x) for x in lines],
            buttons=buttons or [],
            replaced_terms=replaced,
        )
        world.trace.card = card  # type: ignore[union-attr]
        from .store import write_json
        write_json(world.run_dir / "cards" / f"{card.event_id}.json", card.model_dump())
        world.record_action("write_card", {"title": title, "lines": lines, "buttons": buttons},
                            "executed", approver=None)
        note = f" 쉬운 말로 바꿈: {replaced}" if replaced else ""
        return "카드를 저장했어요." + note

    @tool
    def quarantine_message(risk: str, reason: str) -> str:
        """지금 받은 문자를 격리함으로 옮긴다 (승인 없이 즉시). 원본은 지우지 않고 링크는 누를 수 없게 보관한다.

        격리 대상: 위험도가 high이거나, 링크가 있는데 발신처를 확인할 수 없는 문자. 그 밖에는 격리하지 않는다.

        Args:
            risk: 이 문자의 위험도 (none/low/medium/high)
            reason: 격리 이유 한 문장
        """
        ev = world.event
        if ev.type != "sms_received":
            return "실패: 문자 도착 이벤트에서만 격리할 수 있어요."
        has_link = bool(extract_links(ev.text))
        if not (risk == "high" or (has_link and not ctx.sender_verified(ev.sender))):
            world.record_action("quarantine_message", {"risk": risk, "reason": reason}, "refused",
                                reason="격리 규칙에 해당하지 않음")
            return ("격리하지 않았어요: 격리 규칙(위험도 high, 또는 링크가 있는데 발신처를 확인할 수 없음)에 "
                    "해당하지 않아요. 원문은 그대로 두고 카드로 안내하세요.")
        if world.trace.quarantined_by:  # type: ignore[union-attr]
            return "이미 격리했어요."
        rec = world.quarantine_event(ev, reason, by="agent")
        world.record_action("quarantine_message", {"risk": risk, "reason": reason}, "executed", approver=None)
        return dumps({"quarantined": ev.id, "stored_as": rec["text_defanged"]})

    @tool
    def hold_for_digest(guardian_id: str, risk: str, summary: str) -> str:
        """자녀에게 지금 알리지 않고 저녁 요약에 넣도록 보류한다 (자녀 정책이 evening_digest일 때).

        Args:
            guardian_id: 자녀 ID (예: g_minsu)
            risk: 위험도 (low/medium/high)
            summary: 요약에 들어갈 한 문장
        """
        if world.trace.action_status("notify_guardian") == "rejected":  # type: ignore[union-attr]
            world.record_action("hold_for_digest", {"guardian_id": guardian_id, "risk": risk, "summary": summary},
                                "refused", reason="어머님이 이번 건은 알리지 말라고 하심")
            return "실패: 어머님이 이번 건은 자녀에게 알리지 말라고 하셨어요. 저녁 요약에도 넣지 않아요."
        g = ctx.guardian(guardian_id)
        policy = g["notify_policy"].get(risk, "never") if g else "never"
        if policy != "evening_digest":
            world.record_action("hold_for_digest", {"guardian_id": guardian_id, "risk": risk, "summary": summary},
                                "refused", reason=f"정책상 위험도 {risk}는 '{policy}'")
            return (f"실패: {guardian_id}의 정책상 위험도 {risk}는 '{policy}'예요. 저녁 요약 대상이 아니에요. "
                    "immediate면 notify_guardian, never면 알리지 않아요.")
        world.holds.append({
            "event_id": world.event.id,
            "guardian_id": guardian_id,
            "risk": risk,
            "summary": summary,
            "status": "held",
        })
        world.record_action("hold_for_digest", {"guardian_id": guardian_id, "risk": risk, "summary": summary},
                            "executed", approver=None)
        return f"{guardian_id}의 저녁 요약에 넣어 두었어요."

    # ------------------------------------------------ 승인이 필요한 외부 행동
    # 아래 함수 본문은 승인된 뒤에만 실행된다. (approvals.py가 승인·거절을 기록)

    @tool
    def restore_message(case_id: str, reason: str) -> str:
        """격리한 문자를 문자함으로 되돌린다. 위험을 늘리는 행동이라 승인이 필요하다.
        medium 위험은 어머님, high 위험은 자녀(민수)가 승인한다. 승인자는 시스템이 정한다.

        Args:
            case_id: 되돌릴 사건 ID (find_cases로 찾은 값)
            reason: 되돌리는 이유
        """
        if case_id not in world.cases:
            _mark_failed(world, "restore_message", f"실패: 사건 {case_id}가 없어요.")
            return f"실패: 사건 {case_id}가 없어요."
        restored = world.restore_case(case_id)
        world.trace.restored_case = case_id  # type: ignore[union-attr]
        _mark_executed(world, "restore_message", {"restored_event_ids": restored})
        return dumps({"restored": restored})

    @tool
    def notify_guardian(guardian_id: str, risk: str, message: str) -> str:
        """자녀에게 지금 바로 알린다. 어머님 승인과 자녀의 알림 정책(즉시 알림 대상인지)을 통과해야 실행된다.

        Args:
            guardian_id: 자녀 ID (예: g_minsu)
            risk: 위험도 (low/medium/high)
            message: 자녀에게 보낼 내용 (링크는 자동으로 무력화됨)
        """
        g = ctx.guardian(guardian_id)
        if g is None:
            _mark_failed(world, "notify_guardian", f"실패: 자녀 {guardian_id}가 없어요.")
            return f"실패: 자녀 {guardian_id}가 없어요."
        world.write_outbox(f"notify-{guardian_id}", {
            "to": g["phone"], "name": g["name"], "risk": risk, "message": defang(message)})
        _mark_executed(world, "notify_guardian", {"to": g["phone"]})
        return f"{g['name']}님에게 알렸어요."

    @tool
    def verify_with_family(contact_name: str, message: str) -> str:
        """가족에게 저장된 진짜 번호로 확인 문자를 보낸다 (가족 사칭 의심일 때). 어머님 승인이 필요하다.

        Args:
            contact_name: 연락처에 저장된 이름 (예: "아들 민수")
            message: 보낼 확인 내용
        """
        c = _find_family(ctx.contacts, contact_name)
        if c is None:
            _mark_failed(world, "verify_with_family", f"실패: 가족 연락처에서 '{contact_name}'를 찾지 못했어요. get_contacts로 이름을 확인하세요.")
            return f"실패: 가족 연락처에서 '{contact_name}'를 찾지 못했어요. get_contacts로 이름을 확인하세요."
        world.write_outbox("verify", {"to": c["phone"], "name": c["name"], "message": defang(message)})
        _mark_executed(world, "verify_with_family", {"to": c["phone"]})
        return f"{c['name']}님의 저장된 번호({c['phone']})로 확인 문자를 보냈어요."

    @tool
    def update_calendar(event_id: str, new_start: str, new_end: str | None = None) -> str:
        """달력의 기존 일정 시간을 바꾼다. 어머님 승인이 필요하다.

        Args:
            event_id: 달력 일정 ID (예: CAL-01)
            new_start: 새 시작 시각, ISO 형식 (예: 2026-12-18T14:00:00+09:00)
            new_end: 새 종료 시각. 생략하면 원래 길이를 유지
        """
        item = next((e for e in world.calendar if e["event_id"] == event_id), None)
        if item is None:
            _mark_failed(world, "update_calendar", f"실패: 일정 {event_id}가 없어요.")
            return f"실패: 일정 {event_id}가 없어요."
        old_start, old_end = item["start"], item["end"]
        if new_end is None:
            from datetime import datetime
            dur = datetime.fromisoformat(old_end) - datetime.fromisoformat(old_start)
            new_end = (datetime.fromisoformat(new_start) + dur).isoformat()
        item.update({"start": new_start, "end": new_end})
        diff = {"event_id": event_id, "old_start": old_start, "new_start": new_start}
        world.trace.calendar_diff = diff  # type: ignore[union-attr]
        _mark_executed(world, "update_calendar", diff)
        return dumps({"updated": diff})

    @tool
    def add_reminder(title: str, remind_at: str) -> str:
        """어머님 휴대폰에 알림을 건다 (예: 지원금 신청 마감). 어머님 승인이 필요하다.

        Args:
            title: 알림 내용
            remind_at: 알림 시각, ISO 형식
        """
        world.reminders.append({"event_id": world.event.id, "title": title, "remind_at": remind_at})
        _mark_executed(world, "add_reminder", {"title": title, "remind_at": remind_at})
        return "알림을 걸어 두었어요."

    @tool
    def send_digest(guardian_id: str) -> str:
        """보류해 둔 항목을 모아 자녀에게 저녁 요약을 보낸다. 어머님 승인이 필요하다.

        Args:
            guardian_id: 자녀 ID (예: g_minsu)
        """
        g = ctx.guardian(guardian_id)
        holds = world.pending_holds(guardian_id)
        if g is None or not holds:
            _mark_failed(world, "send_digest", "보낼 보류 항목이 없어요.")
            return "보낼 보류 항목이 없어요."
        world.write_outbox(f"digest-{guardian_id}", {
            "to": g["phone"], "name": g["name"],
            "items": [{"event_id": h["event_id"], "risk": h["risk"], "summary": h["summary"]} for h in holds]})
        for h in holds:
            h["status"] = "sent"
        world.trace.digest_items = [h["event_id"] for h in holds]  # type: ignore[union-attr]
        _mark_executed(world, "send_digest", {"items": world.trace.digest_items})  # type: ignore[union-attr]
        return f"{g['name']}님에게 {len(holds)}건을 요약해 보냈어요."

    return [write_card, quarantine_message, hold_for_digest, restore_message, notify_guardian,
            verify_with_family, update_calendar, add_reminder, send_digest]


def _find_family(contacts: list[dict], name: str) -> dict | None:
    """'민수', '아들 민수', '이민수', '010-0000-2001' 모두 같은 사람으로 찾는다."""
    key = name.replace(" ", "")
    family = [c for c in contacts if c["type"] == "family"]
    for c in family:
        stored = c["name"].replace(" ", "")
        given = stored.split("아들")[-1].split("딸")[-1]  # '아들민수' → '민수'
        if key == c["phone"] or key in stored or stored in key or (len(given) >= 2 and given in key):
            return c
    return None


def _mark_failed(world: World, tool_name: str, reason: str) -> None:
    """승인은 됐지만 실행에 실패한 행동을 '실패'로 기록한다."""
    tr = world.trace
    assert tr is not None
    for a in reversed(tr.actions):
        if a["tool"] == tool_name and a["status"] == "approved":
            a["status"] = "failed"
            a["reason"] = reason
            return


def _mark_executed(world: World, tool_name: str, result: dict) -> None:
    """approvals.py가 남긴 '승인됨' 기록을 '실행됨'으로 바꾼다."""
    tr = world.trace
    assert tr is not None
    for a in reversed(tr.actions):
        if a["tool"] == tool_name and a["status"] == "approved":
            a["status"] = "executed"
            a["result"] = result
            return
    # 승인 기록 없이 실행되는 일은 없어야 한다 (interrupt_on이 막는다). 혹시 있으면 그대로 남긴다.
    world.record_action(tool_name, {}, "executed", approver="unknown", result=result,
                        warning="승인 기록 없이 실행됨")
