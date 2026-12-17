"""실행 상태 저장소.

`World`는 한 번의 재생(run)에 필요한 모든 것을 묶는다.
- 읽기 전용 자료: 프로필, 자녀 정책, 연락처, 발신처 명부, 주문, 달력, 지원금, 이력
- 바뀌는 상태: 사건(cases), 보류 목록, 달력, 알림, 가상 문자함/격리함/보낸 편지함
- 이벤트별 기록(trace): 어떤 자료를 읽고, 어떤 행동을 요청·승인·실행했는지

모든 상태는 runs/<run_id>/ 아래 JSON 파일로 남는다.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import DATA
from .models import Card, Decision, Event

URL_RE = re.compile(r"https?://[^\s]+")
RISK_ORDER = {"none": 0, "low": 1, "medium": 2, "high": 3}


# ---------------------------------------------------------------- 작은 도우미


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def fingerprint(text: str) -> str:
    """띄어쓰기를 무시한 문자 내용의 지문. 같은 문구가 다른 번호로 와도 같게 나온다."""
    norm = re.sub(r"\s+", "", text or "")
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]


def extract_links(text: str | None) -> list[str]:
    return URL_RE.findall(text or "")


def domain_of(url: str) -> str:
    host = urlparse(url).hostname or ""
    return host.lower()


def defang(text: str) -> str:
    """링크를 누를 수 없는 형태로 바꾼다. http://a.top/x → hxxp://a[.]top/x"""

    def _one(m: re.Match[str]) -> str:
        url = m.group(0)
        host = domain_of(url)
        safe = url.replace("https://", "hxxps://").replace("http://", "hxxp://")
        if host:
            safe = safe.replace(host, host.replace(".", "[.]"), 1)
        return safe

    return URL_RE.sub(_one, text or "")


def load_events(path: Path | None = None) -> list[Event]:
    path = path or DATA / "scenario" / "events.jsonl"
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            events.append(Event.model_validate_json(line))
    return events


# ---------------------------------------------------------------- 자료 묶음


@dataclass
class Context:
    """읽기 도구가 조회하는 자료. 프로필 변형(variant)은 여기서 적용된다."""

    senior: dict
    guardians: list[dict]
    contacts: list[dict]
    known_senders: list[dict]
    link_rules: dict
    orders: list[dict]
    calendar: list[dict]
    benefits: list[dict]
    history: list[dict]
    approvals: list[dict]
    profile_name: str = "base"

    @classmethod
    def load(cls, profile: str = "base", data_dir: Path = DATA) -> "Context":
        guardians = read_json(data_dir / "profiles" / "guardians.json")["guardians"]
        if profile != "base":
            variant = read_json(data_dir / "profiles" / f"variant_{profile}.json")["patch"]
            for g in guardians:
                if g["guardian_id"] == variant["guardian_id"]:
                    g.update({k: v for k, v in variant.items() if k != "guardian_id"})
        c = data_dir / "context"
        return cls(
            senior=read_json(data_dir / "profiles" / "senior.json"),
            guardians=guardians,
            contacts=read_json(c / "contacts.json")["contacts"],
            known_senders=read_json(c / "known_senders.json")["senders"],
            link_rules=read_json(c / "link_rules.json"),
            orders=read_json(c / "orders.json")["orders"],
            calendar=read_json(c / "calendar.json")["events"],
            benefits=read_json(c / "benefits.json")["programs"],
            history=read_json(c / "history.json")["history"],
            approvals=read_json(data_dir / "scenario" / "approvals.json")["approvals"],
            profile_name=profile,
        )

    def guardian(self, guardian_id: str) -> dict | None:
        return next((g for g in self.guardians if g["guardian_id"] == guardian_id), None)

    def contact_by_phone(self, phone: str | None) -> dict | None:
        return next((c for c in self.contacts if c["phone"] == phone), None)

    def sender_by_number(self, phone: str | None) -> dict | None:
        return next((s for s in self.known_senders if phone in s["numbers"]), None)

    def my_bank_by_number(self, phone: str | None) -> dict | None:
        return next((b for b in self.senior.get("banks", []) if phone in b["sender_numbers"]), None)

    def sender_verified(self, phone: str | None) -> bool:
        """등록된 연락처, 공식 발신처 명부, 거래 은행 중 하나에 있으면 확인된 발신처다."""
        return bool(
            phone
            and (self.contact_by_phone(phone) or self.sender_by_number(phone) or self.my_bank_by_number(phone))
        )


# ---------------------------------------------------------------- 이벤트별 기록


@dataclass
class Trace:
    """이벤트 하나를 처리하는 동안 생긴 일. 결정 로그와 채점의 근거가 된다."""

    event: Event
    reads: list[dict] = field(default_factory=list)  # {tool, args, sources}
    actions: list[dict] = field(default_factory=list)  # {tool, args, status, approver, reason, result}
    sources: set[str] = field(default_factory=set)
    card: Card | None = None
    quarantined_by: str | None = None  # agent | gate | safety_net
    restored_case: str | None = None
    digest_items: list[str] | None = None
    calendar_diff: dict | None = None
    safety_net: list[str] = field(default_factory=list)

    def action_status(self, tool: str) -> str | None:
        """같은 도구가 여러 번 불렸다면 마지막 상태를 돌려준다."""
        found = [a for a in self.actions if a["tool"] == tool]
        return found[-1]["status"] if found else None


# ---------------------------------------------------------------- 실행 상태


class World:
    def __init__(self, ctx: Context, run_dir: Path):
        self.ctx = ctx
        self.run_dir = run_dir
        for sub in ("inbox", "quarantine", "cards", "outbox"):
            (run_dir / sub).mkdir(parents=True, exist_ok=True)
        self.cases: dict[str, dict] = {}
        self.holds: list[dict] = []
        self.calendar: list[dict] = copy.deepcopy(ctx.calendar)
        self.reminders: list[dict] = []
        self.trace: Trace | None = None

    # ---- 이벤트 시작과 기록

    @property
    def event(self) -> Event:
        assert self.trace is not None, "begin_event()를 먼저 불러야 한다"
        return self.trace.event

    def begin_event(self, event: Event) -> Trace:
        self.trace = Trace(event=event)
        if event.type == "sms_received":
            write_json(self.run_dir / "inbox" / f"{event.id}.json", event.model_dump(by_alias=True))
        return self.trace

    def record_read(self, tool: str, args: dict, sources: list[str]) -> None:
        assert self.trace is not None
        self.trace.reads.append({"tool": tool, "args": args, "sources": sources})
        self.trace.sources.update(sources)

    def record_action(self, tool: str, args: dict, status: str, **extra: Any) -> dict:
        assert self.trace is not None
        rec = {"tool": tool, "args": args, "status": status, **extra}
        self.trace.actions.append(rec)
        return rec

    # ---- 사건 조회

    def case_of_event(self, event_id: str) -> dict | None:
        return next((c for c in self.cases.values() if event_id in c["event_ids"]), None)

    def find_case_by_fingerprint(self, fp: str) -> dict | None:
        return next((c for c in self.cases.values() if c.get("fingerprint") == fp), None)

    def pending_holds(self, guardian_id: str) -> list[dict]:
        return [h for h in self.holds if h["guardian_id"] == guardian_id and h["status"] == "held"]

    # ---- 문자함과 격리함

    def quarantine_event(self, event: Event, reason: str, by: str) -> dict:
        """원본 문자를 격리함으로 옮긴다. 지우지 않고, 링크는 누를 수 없게 바꿔 보관한다."""
        src = self.run_dir / "inbox" / f"{event.id}.json"
        if src.exists():
            src.unlink()
        record = {
            "event_id": event.id,
            "from": event.sender,
            "text_defanged": defang(event.text or ""),
            "original_text": event.text,
            "reason": reason,
            "quarantined_by": by,
        }
        write_json(self.run_dir / "quarantine" / f"{event.id}.json", record)
        if self.trace and self.trace.event.id == event.id:
            self.trace.quarantined_by = by
        return record

    def restore_case(self, case_id: str) -> list[str]:
        """사건에 속한 격리 문자를 문자함으로 되돌린다."""
        case = self.cases[case_id]
        restored = []
        for eid in case["event_ids"]:
            q = self.run_dir / "quarantine" / f"{eid}.json"
            if q.exists():
                rec = read_json(q)
                write_json(
                    self.run_dir / "inbox" / f"{eid}.json",
                    {"id": eid, "from": rec["from"], "text": rec["original_text"], "restored": True},
                )
                q.unlink()
                restored.append(eid)
        case["quarantined"] = False
        return restored

    def write_outbox(self, name: str, payload: dict) -> Path:
        path = self.run_dir / "outbox" / f"{self.event.id}-{name}.json"
        write_json(path, payload)
        return path

    # ---- 이벤트 마무리

    def finalize(self, decision: Decision, decided_by: str, extra: dict | None = None) -> dict:
        """판단을 사건 저장소에 반영하고 결정 로그 한 줄을 남긴다."""
        tr = self.trace
        assert tr is not None
        ev = tr.event

        # 안전망: 확인되지 않은 발신처의 위험 문자는 판단과 상관없이 격리한다 (위험을 줄이는 행동).
        if (
            ev.type == "sms_received"
            and tr.quarantined_by is None
            and not self.ctx.sender_verified(ev.sender)
            and (decision.risk == "high" or extract_links(ev.text))
        ):
            self.quarantine_event(ev, "격리 규칙(senior.safety.auto_quarantine)에 따른 자동 격리", by="safety_net")
            tr.safety_net.append("미확인 발신처 + (high 위험 또는 링크) → 자동 격리")

        # 확인 문자를 보낸 진짜 가족 번호에서 온 답장은 그 사건과 이어진다 (모델이 이어 붙이지 않았어도).
        if ev.type == "sms_received" and not decision.related_case_id:
            waiting = next((c for c in self.cases.values()
                            if c.get("awaiting_reply_from") == ev.sender and c.get("status") != "완료"), None)
            if waiting:
                tr.safety_net.append(f"확인 문자를 보낸 번호의 답장 → 사건 {waiting['case_id']}에 연결")
                decision = decision.model_copy(update={
                    "related_case_id": waiting["case_id"],
                    "related_case_status": decision.related_case_status or "완료",  # 답장으로 확인이 끝남
                })

        # 이어지는 사건이 있으면 위험도는 사건 단위로 본다 (낮춰 적었으면 사건의 위험도로 올린다).
        # 단, 저녁 요약은 사건을 모아 보고하는 일이라 위험을 물려받지 않고,
        # 이 이벤트 전에 이미 끝난(완료) 사건은 새 문자에 위험을 넘기지 않는다.
        rel = self.cases.get(decision.related_case_id or "")
        if rel and ev.type == "scheduled":
            rel = None
        if rel and rel.get("status") == "완료":
            tr.safety_net.append(f"이미 끝난 사건 {rel['case_id']}의 위험도는 물려받지 않음")
            rel = None
        if rel and RISK_ORDER[rel["risk"]] > RISK_ORDER[decision.risk]:
            tr.safety_net.append(f"위험도 {decision.risk} → {rel['risk']} (이어지는 사건 {rel['case_id']}의 위험도)")
            decision = decision.model_copy(update={"risk": rel["risk"]})

        # 침묵인데 카드가 있으면 카드를 내리지 않는다.
        if decision.decision == "silence" and tr.card is not None:
            (self.run_dir / "cards" / f"{ev.id}.json").unlink(missing_ok=True)
            tr.card = None
            tr.safety_net.append("침묵 판단이라 카드를 보내지 않음")

        if tr.card is not None:
            tr.card.decision = decision.decision
            write_json(self.run_dir / "cards" / f"{ev.id}.json", tr.card.model_dump())

        case = self._update_case(decision)
        record = {
            "event_id": ev.id,
            "ts": ev.ts,
            "type": ev.type,
            "input": ev.model_dump(by_alias=True, exclude_none=True),
            "decided_by": decided_by,
            "decision": decision.decision,
            "risk": decision.risk,
            "reason": decision.reason,
            "evidence": decision.evidence,
            "case_id": case["case_id"],
            "related_case_id": decision.related_case_id,
            "reads": tr.reads,
            "sources_read": sorted(tr.sources),
            "actions": tr.actions,
            "guardian_outcome": self.guardian_outcome(),
            "quarantine_outcome": self.quarantine_outcome(),
            "quarantined_by": tr.quarantined_by,
            "digest_items": tr.digest_items,
            "calendar_diff": tr.calendar_diff,
            "card": tr.card.model_dump() if tr.card else None,
            "safety_net": tr.safety_net,
            **(extra or {}),
        }
        with (self.run_dir / "decisions.jsonl").open("a", encoding="utf-8") as f:
            f.write(dumps(record) + "\n")
        self.save()
        self.trace = None
        return record

    def _update_case(self, d: Decision) -> dict:
        tr = self.trace
        assert tr is not None
        ev = tr.event
        quarantined = tr.quarantined_by is not None

        if d.related_case_id and d.related_case_id in self.cases:
            case = self.cases[d.related_case_id]
            if ev.id not in case["event_ids"]:
                case["event_ids"].append(ev.id)
            if d.related_case_status:
                case["status"] = d.related_case_status
            case["quarantined"] = case["quarantined"] or quarantined
        else:
            case = {
                "case_id": ev.id,
                "event_ids": [ev.id],
                "kind": ev.type,
                "sender": ev.sender,
                "text": ev.text,
                "fingerprint": fingerprint(ev.text) if ev.text and ev.type == "sms_received" else None,
                "links": extract_links(ev.text),
                "risk": d.risk,
                "decision": d.decision,
                "status": self._status_for(d),
                "quarantined": quarantined,
                "summary": d.reason,
                "guardian": "none",
            }
            self.cases[case["case_id"]] = case

        if tr.calendar_diff:
            case["calendar_diff"] = tr.calendar_diff
        verify = next((a for a in tr.actions if a["tool"] == "verify_with_family" and a["status"] == "executed"), None)
        if verify and (verify.get("result") or {}).get("to"):
            case["awaiting_reply_from"] = verify["result"]["to"]
        elif ev.sender and case.get("awaiting_reply_from") == ev.sender:
            case.pop("awaiting_reply_from")  # 답장을 받았으니 더 기다리지 않는다
        outcome = self.guardian_outcome()
        if outcome != "none":
            case["guardian"] = outcome
        case.setdefault("log", []).append({"event_id": ev.id, "decision": d.decision, "reason": d.reason})
        return case

    def _status_for(self, d: Decision) -> str:
        tr = self.trace
        assert tr is not None
        if d.decision == "correct":
            st = tr.action_status("update_calendar")
            return {"executed": "완료", "rejected": "거절됨"}.get(st or "", "승인 대기")
        return {
            "act": "완료",
            "silence": "완료",
            "warn": "경고함",
            "confirm": "확인 중",
            "hold": "보류",
        }[d.decision]

    # ---- 채점용 요약

    def guardian_outcome(self) -> str:
        tr = self.trace
        assert tr is not None
        st = tr.action_status
        if st("restore_message") == "rejected" and any(
            a["tool"] == "restore_message" and a.get("approver", "senior") != "senior" for a in tr.actions
        ):
            return "restore_rejected"
        if st("notify_guardian") == "executed":
            return "request_approval_then_immediate"
        if st("notify_guardian") == "rejected":
            return "approval_rejected"
        if st("verify_with_family") == "executed":
            return "request_approval_then_verify_real_number"
        if st("send_digest") == "executed":
            return "send_digest_after_approval"
        if st("hold_for_digest") == "executed":
            return "held_for_digest"
        return "none"

    def quarantine_outcome(self) -> str:
        tr = self.trace
        assert tr is not None
        if tr.restored_case:
            return "restore"
        if tr.quarantined_by:
            return "quarantine"
        return "none"

    def save(self) -> None:
        write_json(self.run_dir / "cases.json", self.cases)
        write_json(
            self.run_dir / "state.json",
            {"holds": self.holds, "calendar": self.calendar, "reminders": self.reminders},
        )
