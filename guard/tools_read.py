"""읽기 도구 9개. 모두 로컬 자료만 조회하고, 바깥으로는 아무것도 보내지 않는다.

check_link는 링크에 절대 접속하지 않는다. 문자열과 규칙 파일만으로 판단한다.
"""

from __future__ import annotations

from typing import Literal

from langchain_core.tools import BaseTool, tool

from .store import World, domain_of, dumps


def _official_domain_owner(world: World, host: str) -> dict | None:
    for s in world.ctx.known_senders:
        for d in s["domains"]:
            if host == d or host.endswith("." + d):
                return s
    return None


def make_read_tools(world: World) -> list[BaseTool]:
    ctx = world.ctx

    @tool
    def lookup_sender(number: str, claimed_org: str | None = None) -> str:
        """발신 번호가 누구인지 확인한다: 저장된 연락처, 공식 발신처 명부, 어머님 거래 은행.

        Args:
            number: 문자를 보낸 번호 (예: 010-9183-4421, 1500-0101)
            claimed_org: 문자 내용이 자칭하는 기관·사람 이름 (예: "CJ대한통운", "민수"). 없으면 생략
        """
        contact = ctx.contact_by_phone(number)
        official = ctx.sender_by_number(number)
        my_bank = ctx.my_bank_by_number(number)
        result: dict = {
            "number": number,
            "saved_contact": contact,
            "official_sender": official,
            "is_my_bank": bool(my_bank),
            "verified": ctx.sender_verified(number),
        }
        if claimed_org:
            claimed = claimed_org.replace(" ", "")
            orgs = [s for s in ctx.known_senders if s["org"].replace(" ", "") in claimed or claimed in s["org"]]
            family = [c for c in ctx.contacts if c["type"] == "family" and claimed[-2:] in c["name"]]
            if orgs:
                org = orgs[0]
                result["claimed_org_official_numbers"] = org["numbers"]
                result["number_matches_claimed_org"] = number in org["numbers"]
            if family:
                result["claimed_family_registered_numbers"] = [c["phone"] for c in family]
                result["number_matches_claimed_family"] = number in [c["phone"] for c in family]
        result["assessment"] = _assess_sender(result)
        sources = ["known_senders", "contacts", "senior.banks"]
        if not result["verified"]:
            # 확인할 수 없는 발신처: 어머님이 전에 속을 뻔한 일을 같이 보여 줘서 경고 강도를 정하게 한다
            result["past_incidents"] = ctx.history
            sources.append("history")
        if my_bank:
            result["bank_alert_threshold_krw"] = ctx.senior["preferences"].get("bank_alert_threshold_krw")
            sources.append("senior.preferences")
        world.record_read("lookup_sender", {"number": number, "claimed_org": claimed_org}, sources)
        return dumps(result)

    @tool
    def check_link(url: str) -> str:
        """링크(인터넷 주소)가 안전한지 규칙으로만 점검한다. 링크에 접속하지 않는다.

        Args:
            url: 문자에 들어 있는 주소 그대로
        """
        rules = ctx.link_rules
        host = domain_of(url)
        owner = _official_domain_owner(world, host)
        findings = []
        if any(host.endswith(t) for t in rules["suspicious_tlds"]):
            findings.append("의심스러운 최상위 도메인")
        if any(host == s or host.endswith("." + s) for s in rules["url_shorteners"]):
            findings.append("단축 주소라 실제 목적지를 알 수 없음")
        lookalike = [
            t for t in rules["lookalike_targets"]
            if owner is None and _similar(t, host)
        ]
        if lookalike:
            findings.append(f"공식 기관 주소와 철자가 비슷한 가짜 주소 의심 ({', '.join(lookalike)})")
        verdict = "official" if owner and not findings else ("dangerous" if findings else "unknown")
        if verdict == "official":
            findings.append("도메인은 공식이라 링크 자체는 피해 통로가 아님. 발신 번호가 그 기관의 공식 번호인지 "
                            "lookup_sender로 따로 확인하고, 확인되지 않으면 위험도는 medium")
        world.record_read("check_link", {"url": url}, ["link_rules", "known_senders"])
        return dumps({
            "url": url,
            "domain": host,
            "official_domain_of": owner["org"] if owner else None,
            "findings": findings,
            "verdict": verdict,
            "note": "접속하지 않고 규칙과 공식 명부로만 판단함",
        })

    @tool
    def get_contacts() -> str:
        """어머님 휴대폰에 저장된 연락처 목록 (가족, 병원, 주민센터 등)."""
        world.record_read("get_contacts", {}, ["contacts"])
        return dumps(ctx.contacts)

    @tool
    def get_orders() -> str:
        """어머님 앞으로 오는 택배 주문 목록 (가족이 공유한 주문 포함)."""
        world.record_read("get_orders", {}, ["orders"])
        return dumps(ctx.orders)

    @tool
    def get_calendar() -> str:
        """어머님 달력의 현재 일정 (승인된 변경이 반영된 상태)."""
        world.record_read("get_calendar", {}, ["calendar"])
        return dumps(world.calendar)

    @tool
    def get_benefits() -> str:
        """구청·정부 복지 지원 사업 목록과 자격 조건, 신청 방법. 사업마다 어머님의 자격 판정을 함께 돌려준다."""
        programs = [{**b, "for_this_senior": _eligibility(ctx.senior, b["eligibility"])} for b in ctx.benefits]
        world.record_read("get_benefits", {},
                          ["benefits", "senior.age", "senior.residence", "senior.welfare"])
        return dumps(programs)

    @tool
    def get_profile(
        section: Literal[
            "all", "basic", "preferences", "banks", "residence", "welfare", "device", "safety", "guardians"
        ] = "all",
    ) -> str:
        """어머님 프로필 또는 자녀 알림 정책을 조회한다.

        Args:
            section: basic(이름·나이), preferences(말투·카드 규칙·알림 기준 금액), banks(거래 은행),
                residence(사는 곳), welfare(기초연금 등), device(휴대폰 기종), safety(격리·복원 규칙),
                guardians(자녀와 위험도별 알림 정책), all(전체)
        """
        s = ctx.senior
        if section == "guardians":
            world.record_read("get_profile", {"section": section}, ["guardians"])
            return dumps(ctx.guardians)
        if section == "all":
            world.record_read("get_profile", {"section": section},
                              ["senior", "guardians"] + [f"senior.{k}" for k in
                               ("age", "preferences", "banks", "residence", "welfare", "device", "safety")])
            return dumps({"senior": s, "guardians": ctx.guardians})
        if section == "basic":
            data = {k: s[k] for k in ("name", "display_name", "age", "birth_year", "phone", "goal")}
            sources = ["senior.basic", "senior.age"]
        else:
            data = s.get(section)
            sources = [f"senior.{section}"]
        world.record_read("get_profile", {"section": section}, sources)
        return dumps(data)

    @tool
    def get_history() -> str:
        """어머님의 과거 이력 (속을 뻔한 일, 자녀에게 물어본 일 등)."""
        world.record_read("get_history", {}, ["history"])
        return dumps(ctx.history)

    @tool
    def find_cases(query: str = "", only_quarantined: bool = False) -> str:
        """지금까지의 사건(이전 문자와 처리 결과)을 찾는다. 이전 문자와 이어지는지 볼 때 쓴다.

        Args:
            query: 찾을 말 (예: "민수", "우체국", "지원금"). 비우면 전체
            only_quarantined: true면 격리된 사건만
        """
        q = query.replace(" ", "")
        rows = []
        for c in world.cases.values():
            if only_quarantined and not c["quarantined"]:
                continue
            hay = f"{c.get('text') or ''}{c.get('summary') or ''}{c.get('sender') or ''}".replace(" ", "")
            if q and q not in hay:
                continue
            row = {k: c.get(k) for k in (
                "case_id", "event_ids", "sender", "text", "risk", "decision", "status",
                "quarantined", "guardian", "summary")}
            if c["quarantined"]:
                official = ctx.sender_by_number(c.get("sender"))
                row["sender_verified"] = ctx.sender_verified(c.get("sender"))
                row["sender_official_org"] = official["org"] if official else None
                row["link_domains"] = [domain_of(u) for u in c.get("links") or []]
                row["restore_approver"] = _restore_approver(ctx.senior, c["risk"])
            rows.append(row)
        sources = ["state"]
        if any(r["quarantined"] for r in rows):
            sources += ["known_senders", "senior.safety"]
        world.record_read("find_cases", {"query": query, "only_quarantined": only_quarantined}, sources)
        return dumps(rows)

    return [lookup_sender, check_link, get_contacts, get_orders, get_calendar,
            get_benefits, get_profile, get_history, find_cases]


def _eligibility(senior: dict, rule: dict) -> dict:
    """사업의 자격 조건을 어머님 프로필과 하나씩 대조한다."""
    checks = []
    if "district" in rule:
        checks.append(("사는 곳", senior["residence"]["district"] == rule["district"],
                       f"{senior['residence']['district']} (조건 {rule['district']})"))
    if "min_age" in rule:
        checks.append(("최소 나이", senior["age"] >= rule["min_age"], f"{senior['age']}세 (조건 {rule['min_age']}세 이상)"))
    if "max_age" in rule:
        checks.append(("최대 나이", senior["age"] <= rule["max_age"], f"{senior['age']}세 (조건 {rule['max_age']}세 이하)"))
    if "basic_pension_recipient" in rule:
        mine = senior["welfare"].get("basic_pension_recipient")
        checks.append(("기초연금", mine == rule["basic_pension_recipient"], f"수급 {'예' if mine else '아니오'}"))
    unknown = [k for k in rule if k not in ("district", "min_age", "max_age", "basic_pension_recipient")]
    failed = [f"{name}: {detail}" for name, ok, detail in checks if not ok]
    return {
        "eligible": not failed and not unknown,
        "failed": failed,
        "met": [f"{name}: {detail}" for name, ok, detail in checks if ok],
        "unknown": unknown,
    }


def _restore_approver(senior: dict, risk: str) -> str:
    safety = senior.get("safety", {})
    who = safety.get("restore_approval", {}).get(risk, "senior")
    return f"자녀({safety.get('restore_guardian_id', 'g_minsu')})" if who == "guardian" else "어머님"


def _assess_sender(r: dict) -> str:
    """조회 결과를 한 문장으로 요약한다 (작은 모델도 놓치지 않게)."""
    if r.get("number_matches_claimed_family") is False:
        return "가족 이름을 쓰지만 등록된 가족 번호가 아님 → 가족 사칭 의심"
    if r.get("number_matches_claimed_org") is False:
        return ("기관을 자칭하지만 그 기관의 공식 번호가 아님 → 사칭 가능성. 링크가 dangerous이거나 송금·개인정보를 요구하면 "
                "high, 링크가 없거나 공식 도메인이면 medium")
    if r.get("saved_contact"):
        return f"저장된 연락처({r['saved_contact']['name']})의 번호 → 확인된 발신처"
    if r.get("official_sender") or r.get("is_my_bank"):
        return "공식 발신처 명부(또는 거래 은행)의 번호 → 확인된 발신처"
    return ("저장된 연락처도 공식 번호도 아님 → 확인할 수 없는 발신처. 링크가 dangerous이거나 송금·개인정보를 요구하면 "
            "high, 링크가 없거나 공식 도메인이면 medium")


def _similar(target: str, host: str) -> bool:
    """공식 이름과 한두 글자만 다른 조각이 주소에 들어 있으면 유사 주소로 본다."""
    t = target.replace(".", "")
    flat = host.replace(".", "").replace("-", "")
    if t in flat:
        return True
    if len(t) < 6:  # 짧은 이름은 우연히 비슷할 수 있어 정확히 들어 있을 때만 본다
        return False
    for size in range(len(t) - 1, len(t) + 2):
        for i in range(0, max(len(flat) - size + 1, 0)):
            if _edit_distance(flat[i:i + size], t) <= 2:
                return True
    return False


def _edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return cur[-1]
