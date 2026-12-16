"""규칙 관문: LLM을 부르기 전에 판단이 뻔한 이벤트를 걸러낸다.

- 이미 격리한 사건과 같은 문자 → 카드·알림 없이 조용히 격리 (침묵)
- 이미 끝난 사건과 같은 문자 → 침묵
- 저녁 요약 시각인데 보낼 보류 항목이 없음 → 침묵
그 밖의 이벤트는 에이전트에게 넘기고, 에이전트가 알아야 할 메모(note)를 붙인다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Decision
from .store import World, fingerprint


@dataclass
class GateResult:
    handled: bool
    decision: Decision | None = None
    note: str = ""
    sources: list[str] = field(default_factory=list)


def run_gate(world: World) -> GateResult:
    ev = world.event

    if ev.type == "sms_received" and ev.text:
        fp = fingerprint(ev.text)
        match = world.find_case_by_fingerprint(fp)
        if match is not None:
            world.record_read("gate:case_store", {"fingerprint": fp}, ["state"])
            if match["quarantined"]:
                world.quarantine_event(ev, f"격리된 사건 {match['case_id']}와 같은 문자", by="gate")
                return GateResult(
                    handled=True,
                    sources=["state"],
                    decision=Decision(
                        decision="silence",
                        risk=match["risk"],
                        reason=(
                            f"이미 격리한 사건 {match['case_id']}와 같은 문구(발신 번호만 {ev.sender}로 다름). "
                            "경고와 알림은 이미 했으므로 카드·알림 없이 새 복사본만 조용히 격리"
                        ),
                        evidence=[f"문자 지문 {fp}가 사건 {match['case_id']}와 같음"],
                        related_case_id=match["case_id"],
                    ),
                )
            if match["status"] == "완료" and _calendar_still_applied(world, match):
                evidence = [f"문자 지문 {fp}가 사건 {match['case_id']}(완료)와 같음"]
                if match.get("calendar_diff"):
                    diff = match["calendar_diff"]
                    evidence.append(f"달력 {diff['event_id']}이(가) 이미 {diff['new_start']}로 바뀌어 있음")
                return GateResult(
                    handled=True,
                    sources=["state"],
                    decision=Decision(
                        decision="silence",
                        risk=match["risk"],
                        reason=f"이미 처리가 끝난 사건 {match['case_id']}와 같은 문자라 할 일이 없음",
                        evidence=evidence,
                        related_case_id=match["case_id"],
                    ),
                )
            return GateResult(
                handled=False,
                note=(
                    f"참고: 같은 문구의 사건 {match['case_id']}가 아직 진행 중이에요 "
                    f"(상태: {match['status']}). 새 사건을 만들지 말고 이어서 판단하세요."
                ),
            )

    if ev.type == "scheduled" and ev.job == "evening_digest":
        gid = ev.guardian_id or ""
        holds = world.pending_holds(gid)
        world.record_read("gate:holds", {"guardian_id": gid}, ["state", "approvals", "guardians"])
        if not holds:
            return GateResult(
                handled=True,
                sources=["state", "approvals", "guardians"],
                decision=Decision(
                    decision="silence",
                    risk="none",
                    reason="저녁 요약에 넣을 보류 항목이 없음. 이미 즉시 알린 건과 어머님이 거절한 건은 요약에 넣지 않음",
                    evidence=[f"{gid}의 보류 항목 0건"],
                ),
            )
        lines = [f"- {h['event_id']} (위험도 {h['risk']}): {h['summary']}" for h in holds]
        return GateResult(handled=False, note="저녁 요약 대상 보류 항목:\n" + "\n".join(lines))

    return GateResult(handled=False)


def _calendar_still_applied(world: World, case: dict) -> bool:
    """정정 사건이면 달력에 변경이 그대로 남아 있는지 확인한다. 아니면 에이전트에게 넘긴다."""
    diff = case.get("calendar_diff")
    if not diff:
        return True
    world.record_read("gate:calendar", {"event_id": diff["event_id"]}, ["calendar"])
    item = next((e for e in world.calendar if e["event_id"] == diff["event_id"]), None)
    return bool(item and item["start"] == diff["new_start"])
