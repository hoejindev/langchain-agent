"""승인 처리기.

Deep Agents가 승인이 필요한 도구 호출에서 멈추면(interrupt), 여기서 결정을 만들어 돌려준다.
1. 정책 검사: 자녀 알림 정책상 즉시 알림 대상이 아니면 사람에게 묻지 않고 거절한다.
2. 승인자 결정: 기본은 어머님. 격리 문자 복원은 사건 위험도에 따라 어머님 또는 자녀.
3. 응답 받기: replay 모드는 approvals.json, interactive 모드는 터미널에서 직접 입력.
   응답이 없으면 실행하지 않고 보류한다.
모든 결정은 이벤트 기록(trace.actions)에 남는다.
"""

from __future__ import annotations

from typing import Any, Literal

from .store import World

Mode = Literal["replay", "interactive"]


class ApprovalHandler:
    def __init__(self, world: World, mode: Mode = "replay"):
        self.world = world
        self.mode = mode

    def approver_for(self, name: str, args: dict) -> str:
        if name == "restore_message":
            case = self.world.cases.get(args.get("case_id", ""))
            risk = case["risk"] if case else "high"
            safety = self.world.ctx.senior.get("safety", {})
            who = safety.get("restore_approval", {}).get(risk, "senior")
            return safety.get("restore_guardian_id", "g_minsu") if who == "guardian" else "senior"
        return "senior"

    def policy_check(self, name: str, args: dict) -> str | None:
        """정책상 허용되지 않으면 거절 사유를, 괜찮으면 None을 돌려준다."""
        if name == "notify_guardian":
            g = self.world.ctx.guardian(args.get("guardian_id", ""))
            if g is None:
                return f"등록된 자녀가 아니에요: {args.get('guardian_id')}"
            policy = g["notify_policy"].get(args.get("risk", ""), "never")
            if policy != "immediate":
                hint = " hold_for_digest로 저녁 요약에 넣으세요." if policy == "evening_digest" else ""
                return f"정책상 {g['name']}님에게 위험도 {args.get('risk')}는 '{policy}'예요. 지금 알릴 수 없어요.{hint}"
        if name == "restore_message" and args.get("case_id") not in self.world.cases:
            return f"사건 {args.get('case_id')}가 없어요. find_cases로 case_id를 확인하세요."
        return None

    def decide(self, request: dict[str, Any]) -> dict[str, Any]:
        """HITL action_request 하나에 대한 결정 ({"type": "approve"} 또는 reject)."""
        name, args = request["name"], dict(request.get("args") or {})
        approver = self.approver_for(name, args)

        refusal = self.policy_check(name, args)
        if refusal:
            self.world.record_action(name, args, "rejected_by_policy", approver="policy", reason=refusal)
            return {"type": "reject", "message": f"정책에 따라 실행하지 않음: {refusal}"}

        if self.mode == "interactive":
            answer, reason = self._ask_terminal(name, args, approver, request.get("description", ""))
        else:
            answer, reason = self._from_script(name, approver)

        if answer == "approve":
            self.world.record_action(name, args, "approved", approver=approver)
            return {"type": "approve"}
        if answer == "reject":
            self.world.record_action(name, args, "rejected", approver=approver, reason=reason)
            who = "어머님" if approver == "senior" else approver
            return {"type": "reject", "message": f"{who}이(가) 거절함: {reason or '사유 없음'}. 이 행동은 다시 시도하지 마세요."}
        self.world.record_action(name, args, "no_response", approver=approver, reason="응답 없음")
        return {"type": "reject", "message": "승인 응답이 없어 실행하지 않고 보류함. 다시 시도하지 마세요."}

    def _from_script(self, name: str, approver: str) -> tuple[str, str | None]:
        eid = self.world.event.id
        for a in self.world.ctx.approvals:
            if a["event_id"] == eid and a["action"] == name:
                scripted = a.get("approver", "senior")
                if scripted != approver:
                    return "no_response", None  # 승인할 권한이 있는 사람의 응답이 아님
                return a["decision"], a.get("reason")
        return "no_response", None

    def _ask_terminal(self, name: str, args: dict, approver: str, description: str) -> tuple[str, str | None]:
        who = "어머님" if approver == "senior" else f"자녀({approver})"
        print(f"\n[승인 요청 → {who}] {description or name}")
        ans = input("  승인할까요? (y=승인 / n=거절 / 엔터=응답 없음): ").strip().lower()
        if ans == "y":
            return "approve", None
        if ans == "n":
            return "reject", input("  거절 사유: ").strip() or None
        return "no_response", None
