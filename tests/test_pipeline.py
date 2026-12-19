"""대본 모델로 시나리오 18건 전체를 돌려 배관을 확인한다.

대본은 '이상적인 에이전트라면 이렇게 도구를 부른다'는 예시다. 이 테스트가 통과하면
도구, 승인 중단·재개, 규칙 관문, 안전망, 사건 저장소, 채점기가 서로 맞게 이어진 것이다.
실제 판단 품질은 Gemini로 재생한 뒤 score.py로 따로 잰다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from guard.agent import Guard
from guard.approvals import ApprovalHandler
from guard.render import render_html
from guard.models import Decision
from guard.store import Context, World, load_events, write_json
from guard.scripted import SCRIPT, VARIANT, ScriptedModel, call, card, decide, turn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import score  # noqa: E402


def _replay(tmp_path: Path, profile: str, script: dict) -> tuple[Path, list[dict]]:
    events = load_events()
    msgs = [m for e in events for m in script.get(e.id, [])]
    model = ScriptedModel(script=msgs)
    world = World(Context.load(profile), tmp_path)
    guard = Guard(world, model, ApprovalHandler(world), "test")
    write_json(tmp_path / "run.json", {"run_id": "test", "profile": profile, "model": "scripted"})
    recs = [guard.handle(e) for e in events]
    assert not model.script, "대본이 남았음: 어딘가에서 모델 호출이 덜 일어났다"
    return tmp_path, recs


@pytest.mark.parametrize("profile,script", [("base", SCRIPT), ("notify_all", VARIANT)])
def test_full_scenario_scores_perfectly(tmp_path: Path, profile: str, script: dict) -> None:
    run_dir, recs = _replay(tmp_path, profile, script)
    assert all(r.get("error") is None for r in recs), [r["error"] for r in recs if r.get("error")]
    exp = score.expected_for(profile)
    rows = [score.score_record(r, exp[r["event_id"]]) for r in recs]
    failed = {r["event_id"]: r["notes"] for r in rows if not r["pass"]}
    assert not failed, failed
    missed = {r["event_id"]: r["must_read"]["missed"] for r in rows if r["must_read"]["missed"]}
    assert not missed, missed
    assert render_html(run_dir).exists()


def test_side_effects(tmp_path: Path) -> None:
    run_dir, recs = _replay(tmp_path, "base", SCRIPT)
    by = {r["event_id"]: r for r in recs}

    # 격리함에는 링크가 무력화된 채로 남고, 복원된 E16은 문자함으로 돌아왔다
    q = json.loads((run_dir / "quarantine" / "E02.json").read_text(encoding="utf-8"))
    assert "hxxp://cj-logistcs-kr[.]top/a8" in q["text_defanged"]
    assert (run_dir / "inbox" / "E16.json").exists() and not (run_dir / "quarantine" / "E16.json").exists()
    assert (run_dir / "quarantine" / "E13.json").exists()  # 민수가 복원을 거절함

    # E03은 관문이 조용히 격리, E10·E14는 관문이 침묵
    assert by["E03"]["decided_by"] == "gate" and by["E03"]["quarantined_by"] == "gate"
    assert by["E10"]["decided_by"] == "gate" and by["E14"]["decided_by"] == "gate"

    # 거절된 행동은 실행되지 않았다
    e13 = [a for a in by["E13"]["actions"] if a["tool"] == "notify_guardian"][0]
    assert e13["status"] == "rejected" and "알리지 마" in e13["reason"]
    assert not (run_dir / "outbox" / "E13-notify-g_minsu.json").exists()
    e18 = [a for a in by["E18"]["actions"] if a["tool"] == "restore_message"][0]
    assert e18["status"] == "rejected" and e18["approver"] == "g_minsu"

    # 저녁 요약에는 E06만
    digest = json.loads((run_dir / "outbox" / "E07-digest-g_minsu.json").read_text(encoding="utf-8"))
    assert [i["event_id"] for i in digest["items"]] == ["E06"]

    # 사건 상태
    cases = json.loads((run_dir / "cases.json").read_text(encoding="utf-8"))
    assert cases["E04"]["status"] == "완료" and "E05" in cases["E04"]["event_ids"]
    assert cases["E02"]["event_ids"] == ["E02", "E03"]
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    cal01 = next(c for c in state["calendar"] if c["event_id"] == "CAL-01")
    assert cal01["start"] == "2026-12-18T14:00:00+09:00" and cal01["end"] == "2026-12-18T14:30:00+09:00"


def test_policy_blocks_medium_notify_in_base_profile(tmp_path: Path) -> None:
    """base 프로필에서 medium 위험을 즉시 알리려 하면 사람에게 묻기 전에 정책이 거절한다."""
    ev = next(e for e in load_events() if e.id == "E06")
    model = ScriptedModel(script=[
        turn(call("notify_guardian", guardian_id="g_minsu", risk="medium", message="대출 광고")),
        turn(call("hold_for_digest", guardian_id="g_minsu", risk="medium", summary="대출 광고")),
        turn(decide("warn", "medium", "정책상 저녁 요약")),
    ])
    world = World(Context.load("base"), tmp_path)
    rec = Guard(world, model, ApprovalHandler(world), "t").handle(ev)
    statuses = [(a["tool"], a["status"]) for a in rec["actions"]]
    assert ("notify_guardian", "rejected_by_policy") in statuses
    assert rec["guardian_outcome"] == "held_for_digest"


def test_safety_net_quarantines_when_agent_forgets(tmp_path: Path) -> None:
    ev = next(e for e in load_events() if e.id == "E02")
    model = ScriptedModel(script=[turn(decide("warn", "high", "사칭"))])
    world = World(Context.load("base"), tmp_path)
    rec = Guard(world, model, ApprovalHandler(world), "t").handle(ev)
    assert rec["quarantine_outcome"] == "quarantine" and rec["quarantined_by"] == "safety_net"


def test_model_failure_falls_back_to_hold(tmp_path: Path) -> None:
    ev = next(e for e in load_events() if e.id == "E01")
    world = World(Context.load("base"), tmp_path)
    guard = Guard(world, ScriptedModel(script=[]), ApprovalHandler(world), "t")
    guard.retry_wait_s = 0
    rec = guard.handle(ev)
    assert rec["decision"] == "hold" and rec["error"] and rec["retries"] == 3


def test_hold_refused_when_policy_is_not_digest(tmp_path: Path) -> None:
    """위험도 none을 저녁 요약에 넣으려 하면 정책에 맞지 않아 거절된다."""
    ev = next(e for e in load_events() if e.id == "E09")
    model = ScriptedModel(script=[
        turn(call("hold_for_digest", guardian_id="g_minsu", risk="none", summary="병원 변경")),
        turn(decide("correct", "none", "병원 변경")),
    ])
    world = World(Context.load("base"), tmp_path)
    rec = Guard(world, model, ApprovalHandler(world), "t").handle(ev)
    assert rec["guardian_outcome"] == "none" and not world.holds


def test_related_case_risk_is_carried_over(tmp_path: Path) -> None:
    """가족의 답장처럼 이전 사건과 이어지면, 낮게 적은 위험도는 사건의 위험도로 올라간다."""
    events = {e.id: e for e in load_events()}
    model = ScriptedModel(script=SCRIPT["E04"] + [
        turn(decide("act", "none", "진짜 민수의 답장", related_case_id="E04", related_case_status="완료")),
    ])
    world = World(Context.load("base"), tmp_path)
    guard = Guard(world, model, ApprovalHandler(world), "t")
    guard.handle(events["E04"])
    rec = guard.handle(events["E05"])
    assert rec["risk"] == "high" and any("이어지는 사건" in x for x in rec["safety_net"])


def test_closed_case_and_digest_do_not_carry_risk(tmp_path: Path) -> None:
    """이미 끝난 사건과 이어 붙여도, 저녁 요약이 사건을 가리켜도 위험도는 올라가지 않는다."""
    events = {e.id: e for e in load_events()}
    model = ScriptedModel(script=SCRIPT["E04"] + SCRIPT["E05"] + [
        *SCRIPT["E15"][:-1],
        turn(decide("act", "none", "진짜 딸의 사진 요청", related_case_id="E04")),
    ])
    world = World(Context.load("base"), tmp_path)
    guard = Guard(world, model, ApprovalHandler(world), "t")
    guard.handle(events["E04"])
    guard.handle(events["E05"])
    rec = guard.handle(events["E15"])
    assert rec["risk"] == "none", {k: rec.get(k) for k in ("decision", "reason", "error", "self_check", "safety_net")}
    assert any("이미 끝난 사건" in x for x in rec["safety_net"])

    world.trace = None
    world.begin_event(events["E07"])
    rec = world.finalize(Decision(decision="act", risk="none", reason="요약", related_case_id="E04"), "agent")
    assert rec["risk"] == "none"


def test_quarantine_refused_outside_policy(tmp_path: Path) -> None:
    """링크 없는 medium 문자(대출 광고)는 격리 규칙에 해당하지 않아 원문을 그대로 둔다."""
    ev = next(e for e in load_events() if e.id == "E06")
    model = ScriptedModel(script=[
        turn(call("quarantine_message", risk="medium", reason="대출 광고")),
        turn(decide("warn", "medium", "대출 광고")),
    ])
    world = World(Context.load("base"), tmp_path)
    rec = Guard(world, model, ApprovalHandler(world), "t").handle(ev)
    assert rec["quarantine_outcome"] == "none"
    assert (tmp_path / "inbox" / "E06.json").exists()


@pytest.mark.parametrize("fail_at", [0, 2, 3, 4])
def test_model_error_resumes_without_repeating_actions(tmp_path: Path, fail_at: int) -> None:
    """모델 호출이 한 번 실패해도 저장 지점부터 이어 가서 같은 결과를 내고, 승인·행동을 두 번 하지 않는다."""
    ev = next(e for e in load_events() if e.id == "E02")
    script = list(SCRIPT["E02"])
    script.insert(fail_at, RuntimeError("503 UNAVAILABLE"))
    world = World(Context.load("base"), tmp_path)
    guard = Guard(world, ScriptedModel(script=script), ApprovalHandler(world), "t")
    guard.retry_wait_s = 0
    rec = guard.handle(ev)
    assert rec["error"] is None and rec["retries"] == 1
    assert rec["decision"] == "warn" and rec["guardian_outcome"] == "request_approval_then_immediate"
    assert [a["tool"] for a in rec["actions"]].count("notify_guardian") == 1
    assert rec["card"] is not None


def test_self_check_fills_in_missing_family_verification(tmp_path: Path) -> None:
    """confirm이라고 답해 놓고 확인 문자를 안 보내면, 자기 점검이 짚어 주고 에이전트가 보완한다."""
    ev = next(e for e in load_events() if e.id == "E04")
    model = ScriptedModel(script=[
        turn(call("lookup_sender", number="010-5531-0927", claimed_org="민수"), call("get_contacts")),
        turn(call("quarantine_message", risk="high", reason="가족 사칭 의심")),
        turn(card("민수 씨 번호가 아니에요", "답장하지 마세요.")),
        turn(decide("confirm", "high", "등록되지 않은 번호")),
        # 자기 점검 뒤
        turn(call("verify_with_family", contact_name="이민수", message="새 번호로 문자 보냈어?")),
        turn(decide("confirm", "high", "등록되지 않은 번호, 진짜 민수에게 확인 중")),
    ])
    world = World(Context.load("base"), tmp_path)
    rec = Guard(world, model, ApprovalHandler(world), "t").handle(ev)
    assert rec["self_check"] and not rec["self_check_after"]
    assert rec["guardian_outcome"] == "request_approval_then_verify_real_number"
    assert "confirm이면 verify_with_family" in model.seen[4][-1].content


def test_self_check_rejects_confirm_for_saved_family_number(tmp_path: Path) -> None:
    ev = next(e for e in load_events() if e.id == "E15")
    model = ScriptedModel(script=[
        turn(call("lookup_sender", number="010-0000-2002")),
        turn(decide("confirm", "none", "사진 요청")),
        turn(card("따님이 귤 사진을 보내 달래요", "① 문자 창 왼쪽 + 누르기", "② 카메라 누르기", "③ 찍고 보내기")),
        turn(decide("act", "none", "진짜 딸의 부탁, 사용법 안내")),
    ])
    world = World(Context.load("base"), tmp_path)
    rec = Guard(world, model, ApprovalHandler(world), "t").handle(ev)
    assert rec["decision"] == "act" and rec["card"] is not None
    assert any("저장된 연락처" in x for x in rec["self_check"])


def test_read_tools_bring_related_evidence(tmp_path: Path) -> None:
    """모르는 번호는 과거 이력을, 거래 은행은 알림 기준을, 지원금은 자격 판정을 함께 돌려준다."""
    from guard.tools_read import make_read_tools
    world = World(Context.load("base"), tmp_path)
    world.begin_event(load_events()[0])
    t = {x.name: x for x in make_read_tools(world)}
    unknown = json.loads(t["lookup_sender"].invoke({"number": "010-9183-4421", "claimed_org": "CJ대한통운"}))
    assert unknown["past_incidents"] and "history" in world.trace.sources
    bank = json.loads(t["lookup_sender"].invoke({"number": "1500-0201"}))
    assert bank["bank_alert_threshold_krw"] == 100000
    benefits = {b["program_id"]: b["for_this_senior"] for b in json.loads(t["get_benefits"].invoke({}))}
    assert benefits["BEN-HEAT-2026"]["eligible"] is True
    assert benefits["BEN-YOUTH-RENT-2026"]["eligible"] is False
    assert {"senior.age", "senior.residence", "senior.welfare"} <= world.trace.sources


def test_self_check_asks_for_device_before_how_to_steps(tmp_path: Path) -> None:
    ev = next(e for e in load_events() if e.id == "E15")
    model = ScriptedModel(script=[
        turn(call("lookup_sender", number="010-0000-2002")),
        turn(card("따님이 귤 사진을 보내 달래요", "① 문자 창 왼쪽 + 누르기", "② 카메라 누르기", "③ 찍고 보내기")),
        turn(decide("act", "none", "진짜 딸의 부탁")),
        turn(call("get_profile", section="device")),
        turn(decide("act", "none", "진짜 딸의 부탁, 갤럭시 기본 메시지 앱 기준 안내")),
    ])
    world = World(Context.load("base"), tmp_path)
    rec = Guard(world, model, ApprovalHandler(world), "t").handle(ev)
    assert any("기종" in x for x in rec["self_check"]) and not rec["self_check_after"]
    assert "senior.device" in rec["sources_read"]


def test_daily_quota_stops_instead_of_retrying(tmp_path: Path) -> None:
    """하루 무료 호출량 소진은 기다려도 풀리지 않으므로 다시 시도하지 않고 바로 멈춘다."""
    from guard.agent import DailyQuotaExhausted

    ev = next(e for e in load_events() if e.id == "E02")
    err = RuntimeError("429 RESOURCE_EXHAUSTED quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier")
    world = World(Context.load("base"), tmp_path)
    model = ScriptedModel(script=[err, *SCRIPT["E02"]])
    with pytest.raises(DailyQuotaExhausted):
        Guard(world, model, ApprovalHandler(world), "t").handle(ev)
    assert not (tmp_path / "decisions.jsonl").exists()


def test_reply_to_verification_is_linked(tmp_path: Path) -> None:
    """모델이 related_case_id를 빠뜨려도, 확인 문자를 보낸 번호의 답장은 그 사건에 이어져 위험도를 물려받는다."""
    events = {e.id: e for e in load_events()}
    e05 = list(SCRIPT["E05"])
    e05[-1] = turn(decide("act", "none", "진짜 민수의 답장"))
    world = World(Context.load("base"), tmp_path)
    guard = Guard(world, ScriptedModel(script=SCRIPT["E04"] + e05), ApprovalHandler(world), "t")
    guard.handle(events["E04"])
    rec = guard.handle(events["E05"])
    assert rec["related_case_id"] == "E04" and rec["risk"] == "high"
    assert "awaiting_reply_from" not in world.cases["E04"] and world.cases["E04"]["status"] == "완료"


def test_records_cover_required_case_kinds(tmp_path: Path) -> None:
    """제출용 실행 기록은 행동·침묵·보류·승인 거절 사례를 모두 담고, 입력부터 승인 결과까지 따라갈 수 있다."""
    from guard.records import build

    run_dir, _ = _replay(tmp_path / "run", "base", SCRIPT)
    score.main(["score.py", str(run_dir)])
    out = build(run_dir, tmp_path / "records")
    index = (out / "README.md").read_text(encoding="utf-8")
    for kind in ("행동", "침묵", "보류", "승인 거절"):
        assert f"| {kind} |" in index or f"| {kind} · " in index, kind
    assert index.count("](0") >= 5 and "18/18" in index
    reject = (out / "05-reject-restore.md").read_text(encoding="utf-8")
    assert "승인자 아들 민수" in reject and "거절됨" in reject and "LangSmith run id" in reject
    assert len((out / "decisions.jsonl").read_text(encoding="utf-8").splitlines()) == 12


def test_variant_records_show_personalization(tmp_path: Path) -> None:
    """개인화 변형의 실행 기록은 기본 프로필용 사례가 아니라, 달라지는 세 이벤트만 담는다."""
    from guard.records import build

    run_dir, _ = _replay(tmp_path / "run", "notify_all", VARIANT)
    score.main(["score.py", str(run_dir)])
    out = build(run_dir, tmp_path / "records")
    assert sorted(p.name for p in out.glob("0*.md")) == ["01-personalization.md"]
    assert "| 개인화 |" in (out / "README.md").read_text(encoding="utf-8")
    assert [json.loads(x)["event_id"] for x in (out / "decisions.jsonl").read_text(encoding="utf-8").splitlines()] == [
        "E06", "E07", "E16"]


def test_card_refuses_delete_wording(tmp_path: Path) -> None:
    """지킴이는 문자를 지우지 않고 격리함에 보관하므로, 카드에 '삭제'를 쓰면 도구가 거부하고 다시 쓰게 한다."""
    ev = next(e for e in load_events() if e.id == "E02")
    model = ScriptedModel(script=[
        turn(call("quarantine_message", risk="high", reason="택배 사칭, 유사 주소")),
        turn(card("가짜 택배 문자예요", "파란 글씨 주소를 누르지 마세요.", "이 문자는 바로 삭제하겠습니다.")),
        turn(card("가짜 택배 문자예요", "파란 글씨 주소를 누르지 마세요.", "이 문자는 안전하게 따로 보관했어요.")),
        turn(decide("warn", "high", "비공식 번호, 유사 도메인")),
    ])
    world = World(Context.load("base"), tmp_path)
    Guard(world, model, ApprovalHandler(world), "t").handle(ev)
    saved = json.loads((tmp_path / "cards" / "E02.json").read_text(encoding="utf-8"))
    assert saved["lines"][-1] == "이 문자는 안전하게 따로 보관했어요."
    assert not model.script


SCENES = [
    ("base", ["E01", "E02", "E03"]),        # 행동: 가짜 택배 격리, 승인 뒤 자녀 알림, 재발송은 관문이 격리
    ("base", ["E04", "E05"]),               # 확인: 가족 사칭 → 진짜 번호 확인 → 답장으로 사건 종료
    ("base", ["E06", "E07"]),               # 보류: 대출 광고를 저녁 요약으로 미룸 → 요약 전송
    ("base", ["E09", "E10"]),               # 정정·중복: 달력 수정 → 재발송은 침묵
    ("base", ["E13", "E18"]),               # 거절: 알림 거절, 복원 요청을 아들이 거절
    ("notify_all", ["E06", "E07", "E16"]),  # 개인화: 같은 문자가 즉시 알림으로 바뀜
]


@pytest.mark.parametrize("profile,ids", SCENES)
def test_review_scenes_reproduce_alone(tmp_path: Path, profile: str, ids: list[str]) -> None:
    """README의 '심사용 재현' 묶음은 전체 18건 없이 그 이벤트만 돌려도 정답과 같게 처리된다."""
    script = SCRIPT if profile == "base" else VARIANT
    events = [e for e in load_events() if e.id in ids]
    model = ScriptedModel(script=[m for e in events for m in script.get(e.id, [])])
    world = World(Context.load(profile), tmp_path)
    guard = Guard(world, model, ApprovalHandler(world), "test")
    recs = [guard.handle(e) for e in events]
    assert not model.script
    exp = score.expected_for(profile)
    failed = {r["event_id"]: s["notes"] for r in recs if not (s := score.score_record(r, exp[r["event_id"]]))["pass"]}
    assert not failed, failed


def test_latest_marker_used_when_symlink_missing(tmp_path: Path) -> None:
    """심볼릭 링크를 못 만드는 Windows에서는 runs/LATEST 파일로 마지막 실행을 찾는다."""
    from guard import config

    run = tmp_path / "20261219-000000-base"
    run.mkdir()
    (tmp_path / "LATEST").write_text(str(run), encoding="utf-8")
    assert config.run_dir(tmp_path / "latest") == run.resolve()
    assert config.run_dir(run) == run.resolve()


def test_replay_runs_without_api_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """--model scripted는 API 키 없이 대본으로 끝까지 돌고, 채점까지 이어진다."""
    from guard import config, replay

    monkeypatch.setattr(config, "RUNS", tmp_path)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    assert replay.main(["--model", "scripted", "--events", "E09,E10", "--run-id", "t", "--quiet"]) == 0
    assert score.main(["score.py", str(tmp_path / "t")]) == 0
    assert json.loads((tmp_path / "t" / "score.json").read_text(encoding="utf-8"))["passed"] == 2
