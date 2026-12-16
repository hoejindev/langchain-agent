"""실행 결과를 HTML 한 장으로 그린다: 왼쪽은 들어온 문자, 가운데는 어머님 화면의 카드, 오른쪽은 처리 기록."""

from __future__ import annotations

import json
from datetime import datetime
from html import escape
from pathlib import Path

from .models import DECISION_KO
from .store import defang

ACTION_KO = {
    "write_card": "카드 작성",
    "quarantine_message": "격리",
    "hold_for_digest": "저녁 요약으로 보류",
    "restore_message": "격리 문자 복원",
    "notify_guardian": "자녀에게 알림",
    "verify_with_family": "진짜 가족 번호로 확인",
    "update_calendar": "달력 변경",
    "add_reminder": "알림 걸기",
    "send_digest": "저녁 요약 발송",
}
STATUS_KO = {
    "executed": "실행",
    "approved": "승인",
    "rejected": "거절",
    "rejected_by_policy": "정책상 거절",
    "no_response": "응답 없음 → 보류",
    "refused": "실행 안 함",
}
GUARDIAN_KO = {
    "none": "",
    "request_approval_then_immediate": "자녀에게 즉시 알림 (어머님 승인)",
    "held_for_digest": "자녀 알림을 저녁 요약으로 보류",
    "send_digest_after_approval": "자녀에게 저녁 요약 발송",
    "request_approval_then_verify_real_number": "진짜 가족 번호로 확인",
    "approval_rejected": "자녀 알림 거절됨 (알리지 않음)",
    "restore_rejected": "자녀가 복원을 거절함",
}
WEEK = "월화수목금토일"

CSS = """
*{box-sizing:border-box}body{margin:0;font-family:'Noto Sans KR','Apple SD Gothic Neo','Malgun Gothic',sans-serif;
background:#f4f1ec;color:#222}header{padding:28px 32px 8px}h1{margin:0;font-size:26px}
.sub{color:#666;margin-top:6px;font-size:14px}.summary{display:flex;gap:10px;flex-wrap:wrap;padding:8px 32px 16px}
.pill{background:#fff;border-radius:999px;padding:6px 14px;font-size:14px;border:1px solid #e2ddd5}
.row{display:grid;grid-template-columns:300px 380px 1fr;gap:22px;padding:18px 32px;border-top:1px solid #e2ddd5;align-items:start}
.time{font-weight:700;font-size:15px}.etype{font-size:12px;color:#777;margin-left:6px}
.sms{margin-top:8px;background:#fff;border-radius:14px;padding:12px 14px;font-size:14px;line-height:1.5;border:1px solid #e5e5e5;word-break:break-all}
.sms .from{font-size:12px;color:#888;margin-bottom:4px}.sms.q{background:#fdeceb;border-color:#f1b5b0}
.badge{display:inline-block;font-size:12px;font-weight:700;border-radius:6px;padding:2px 8px;margin-right:4px}
.b-q{background:#c62828;color:#fff}.b-r{background:#2e7d32;color:#fff}
.phone{background:#1d1d1f;border-radius:30px;padding:14px}.screen{background:#fff;border-radius:20px;min-height:150px;padding:20px 20px 18px}
.card-title{font-size:23px;font-weight:800;line-height:1.35;margin-bottom:10px}
.card-line{font-size:20px;line-height:1.55}.btns{display:flex;gap:10px;margin-top:14px}
.btn{flex:1;text-align:center;font-size:20px;font-weight:700;border-radius:12px;padding:10px;background:#1565c0;color:#fff}
.btn+.btn{background:#e0e0e0;color:#333}
.k-warn .card-title{color:#c62828}.k-confirm .card-title{color:#e65100}.k-correct .card-title{color:#1565c0}.k-act .card-title{color:#2e7d32}
.silent{color:#999;font-size:16px;text-align:center;padding-top:44px}
.dec{font-size:18px;font-weight:800}.risk{font-size:13px;margin-left:8px;color:#555}
.r-high{color:#c62828}.r-medium{color:#e65100}
.reason{margin:8px 0;font-size:14px;line-height:1.55}.meta{font-size:12px;color:#777}
ul{margin:6px 0 0;padding-left:18px;font-size:13px;line-height:1.6}.guard{font-size:13px;font-weight:700;color:#6a1b9a;margin-top:6px}
.reads{font-size:12px;color:#888;margin-top:6px}
"""


def _when(ts: str) -> str:
    dt = datetime.fromisoformat(ts)
    return f"{dt.month}/{dt.day}({WEEK[dt.weekday()]}) {dt:%H:%M}"


def _left(rec: dict) -> str:
    inp = rec["input"]
    kind = {"sms_received": "문자 도착", "scheduled": "예약 시각", "senior_request": "어머님 요청"}[rec["type"]]
    html = f'<div><span class="time">{escape(_when(rec["ts"]))}</span><span class="etype">{rec["event_id"]} · {kind}</span></div>'
    if rec["type"] == "scheduled":
        return html + f'<div class="sms">저녁 요약 시각 ({escape(inp.get("guardian_id", ""))})</div>'
    q = rec["quarantine_outcome"] == "quarantine"
    text = defang(inp.get("text", "")) if q else inp.get("text", "")
    badge = ""
    if q:
        by = {"gate": "관문", "safety_net": "안전망", "agent": "에이전트"}.get(rec.get("quarantined_by") or "", "")
        badge = f'<div style="margin-top:8px"><span class="badge b-q">격리함으로 이동</span><span class="meta">{by}</span></div>'
    elif rec["quarantine_outcome"] == "restore":
        badge = '<div style="margin-top:8px"><span class="badge b-r">격리 문자 복원</span></div>'
    frm = f'<div class="from">{escape(inp.get("from", ""))}</div>' if inp.get("from") else '<div class="from">어머님 말씀</div>'
    return html + f'<div class="sms{" q" if q else ""}">{frm}{escape(text)}</div>{badge}'


def _card(rec: dict) -> str:
    card = rec.get("card")
    if not card:
        msg = "조용히 넘어감" if rec["decision"] == "silence" else "카드 없음"
        return f'<div class="phone"><div class="screen"><div class="silent">{msg}</div></div></div>'
    lines = "".join(f'<div class="card-line">{escape(x)}</div>' for x in card["lines"])
    btns = "".join(f'<div class="btn">{escape(b)}</div>' for b in card.get("buttons") or [])
    btns = f'<div class="btns">{btns}</div>' if btns else ""
    return (f'<div class="phone"><div class="screen k-{rec["decision"]}">'
            f'<div class="card-title">{escape(card["title"])}</div>{lines}{btns}</div></div>')


def _right(rec: dict) -> str:
    acts = []
    for a in rec["actions"]:
        if a["tool"] == "write_card":
            continue
        who = a.get("approver")
        who = "" if not who else (" · 어머님" if who == "senior" else f" · {who}")
        why = f" — {escape(a['reason'])}" if a.get("reason") else ""
        acts.append(f"<li>{ACTION_KO.get(a['tool'], a['tool'])}: <b>{STATUS_KO.get(a['status'], a['status'])}</b>{who}{why}</li>")
    guard = GUARDIAN_KO.get(rec["guardian_outcome"], "")
    reads = ", ".join(sorted({r["tool"].replace("gate:", "관문:") for r in rec["reads"]}))
    safety = "".join(f"<li>안전망: {escape(s)}</li>" for s in rec.get("safety_net") or [])
    safety += "".join(f"<li>자기 점검: {escape(s)}</li>" for s in rec.get("self_check") or [])
    return (
        f'<div><span class="dec">{DECISION_KO[rec["decision"]]}</span>'
        f'<span class="risk r-{rec["risk"]}">위험 {rec["risk"]}</span>'
        f'<span class="meta" style="margin-left:8px">{"규칙 관문" if rec["decided_by"] == "gate" else "Deep Agent"}</span></div>'
        f'<div class="reason">{escape(rec["reason"])}</div>'
        + (f'<div class="guard">{guard}</div>' if guard else "")
        + (f"<ul>{''.join(acts)}{safety}</ul>" if acts or safety else "")
        + (f'<div class="reads">읽은 자료: {escape(reads)}</div>' if reads else "")
        + (f'<div class="reads" style="color:#c62828">오류: {escape(rec["error"])}</div>' if rec.get("error") else "")
    )


def render_html(run_dir: Path) -> Path:
    recs = [json.loads(x) for x in (run_dir / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8")) if (run_dir / "run.json").exists() else {}
    counts: dict[str, int] = {}
    for r in recs:
        counts[DECISION_KO[r["decision"]]] = counts.get(DECISION_KO[r["decision"]], 0) + 1
    pills = "".join(f'<span class="pill">{k} {v}</span>' for k, v in counts.items())
    nq = sum(r["quarantine_outcome"] == "quarantine" for r in recs)
    pills += f'<span class="pill">격리 {nq}</span>'
    rows = "".join(f'<div class="row"><div>{_left(r)}</div><div>{_card(r)}</div><div>{_right(r)}</div></div>' for r in recs)
    page = (
        f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><title>어르신 폰 지킴이 · {escape(run.get("run_id", run_dir.name))}</title>'
        f"<style>{CSS}</style></head><body><header><h1>어르신 폰 지킴이 실행 기록</h1>"
        f'<div class="sub">{escape(run.get("run_id", run_dir.name))} · 프로필 {escape(run.get("profile", ""))} · 모델 {escape(str(run.get("model", "")))}'
        f" · 들어온 것 / 어머님 화면 / 처리 기록</div></header>"
        f'<div class="summary">{pills}</div>{rows}</body></html>'
    )
    out = run_dir / "cards.html"
    out.write_text(page, encoding="utf-8")
    return out
