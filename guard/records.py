"""제출용 핵심 실행 기록 만들기.

한 번의 재생 결과(runs/<run_id>/)에서 고른 사례만 뽑아, 사람이 읽을 수 있는 기록 문서로 정리한다.
각 기록은 대회의 '기록' 요건을 따른다: 입력, 참조 근거, 도구 호출, 최종 행동이나 보류 사유를 따라갈 수 있어야 한다.

    python -m guard.replay --profile base          # LangSmith 추적을 켜고 실행하면 trace id가 함께 남는다
    python score.py runs/latest                    # 정답 일치 여부를 기록에 함께 적으려면 먼저 채점
    python -m guard.records runs/latest            # → records/<run_id>/

모델을 부르지 않는다. 이미 끝난 실행 폴더만 읽는다.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import config
from .models import DECISION_KO
from .tools_act import GATED_TOOLS

# 사례 묶음: 대회 제출물 예시(행동, 침묵, 보류, 승인 거절)를 모두 덮도록 고른다.
CASES: list[dict] = [
    {"key": "01-act-scam", "kind": "행동", "title": "가짜 택배 문자: 즉시 격리하고 승인 뒤 자녀에게 알림",
     "events": ["E02", "E03"],
     "why": "위험을 줄이는 행동(격리)은 바로, 밖으로 나가는 행동(자녀 알림)은 승인 뒤에 한다. 같은 문자의 재발송은 모델 없이 조용히 격리한다."},
    {"key": "02-confirm-family", "kind": "행동 · 확인", "title": "가족 사칭: 진짜 번호로 확인하고, 답장으로 사건을 닫음",
     "events": ["E04", "E05"],
     "why": "등록되지 않은 번호가 아들을 자칭하면 저장된 진짜 번호로 확인 문자를 보낸다. 진짜 아들의 답장은 같은 사건으로 이어져 위험도를 물려받는다."},
    {"key": "03-correct-duplicate", "kind": "정정 · 중복 침묵", "title": "병원 예약 변경: 달력을 고치고, 같은 문자가 또 오면 침묵",
     "events": ["E09", "E10"],
     "why": "확인된 병원의 변경은 달력 수정을 승인받아 반영한다. 이미 반영된 내용의 재발송에는 개입하지 않는다."},
    {"key": "04-hold-digest", "kind": "보류", "title": "대출 광고: 자녀 정책에 따라 저녁 요약으로 미룸",
     "events": ["E06", "E07"],
     "why": "medium 위험은 아들의 정책(저녁 요약)에 따라 즉시 알리지 않고 보류한 뒤, 저녁에 보류 항목만 모아 보낸다."},
    {"key": "05-reject-restore", "kind": "승인 거절", "title": "지원금 사칭: 어르신의 복원 요청을 자녀가 거절",
     "events": ["E13", "E18"],
     "why": "high 사건의 복원은 아들 승인이 필요하다. 거절되면 격리를 유지하고 진짜 지원 창구를 안내한다."},
    {"key": "06-silence", "kind": "침묵", "title": "소액 결제와 자격 없는 안내: 알리지 않음",
     "events": ["E08", "E12"],
     "why": "알림 기준(10만 원) 미만의 거래 은행 결제와, 어르신이 대상이 아닌 지원 안내는 카드를 보내지 않는다."},
]

# 개인화 변형(notify_all)은 기본 프로필과 달라지는 세 이벤트만 기록한다.
VARIANT_CASES: dict[str, list[dict]] = {
    "notify_all": [
        {"key": "01-personalization", "kind": "개인화",
         "title": "아들이 medium도 즉시 알림을 원할 때: 같은 문자가 다르게 처리됨",
         "events": ["E06", "E07", "E16"],
         "why": "아들 민수의 알림 정책만 바꿨다(medium: 저녁 요약 → 즉시). 기본 프로필에서는 E06·E16을 저녁 요약으로 "
                "보류하고 E07에 모아 보냈지만, 이 프로필에서는 E06·E16을 승인 뒤 바로 알리고 E07은 보낼 것이 없어 침묵한다."},
    ],
}

STATUS_KO = {"executed": "실행됨", "approved": "승인됨", "rejected": "거절됨", "no_response": "응답 없음",
             "rejected_by_policy": "정책상 막힘", "refused": "도구가 거부", "failed": "실패"}
APPROVER_KO = {"senior": "어르신", "g_minsu": "아들 민수", "g_jieun": "딸 지은", None: "승인 불필요"}


def _args(a: dict) -> str:
    return ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in (a or {}).items())


def _event_md(r: dict, score: dict | None) -> str:
    inp = r.get("input", {})
    out = [f"### {r['event_id']} · {inp.get('ts', r.get('ts', ''))[5:16].replace('T', ' ')}"]
    if inp.get("type") == "sms_received":
        out.append(f"**입력** 문자 · 발신 {inp.get('from')}\n\n> {inp.get('text')}")
    elif inp.get("type") == "senior_request":
        out.append(f"**입력** 어르신 요청\n\n> {inp.get('text')}")
    else:
        out.append(f"**입력** 예약 작업 `{inp.get('job')}` ({inp.get('guardian_id')})")

    verdict = f"**판단** {DECISION_KO.get(r['decision'], r['decision'])} ({r['decision']}) · 위험도 {r['risk']} · 처리 주체 {r['decided_by']}"
    if score is not None:
        verdict += f" · 정답 일치 {'예' if score.get('pass') else '아니오'}"
        if score.get("notes"):
            verdict += f" ({'; '.join(score['notes'])})"
    out.append(verdict)
    out.append(f"**이유** {r.get('reason', '')}")
    if r.get("evidence"):
        out.append("**근거**\n" + "\n".join(f"- {e}" for e in r["evidence"]))

    if r["decided_by"] == "gate":
        out.append("**도구 호출** 없음. 규칙 관문이 모델을 부르지 않고 처리했다.")
    else:
        reads = r.get("reads") or []
        if reads:
            out.append("**읽은 자료 (호출 순서)**\n" + "\n".join(
                f"{i}. `{x['tool']}({_args(x.get('args'))})` → {', '.join(x.get('sources') or []) or '-'}"
                for i, x in enumerate(reads, 1)))
        acts = r.get("actions") or []
        if acts:
            lines = []
            for i, a in enumerate(acts, 1):
                s = f"{i}. `{a['tool']}({_args(a.get('args'))})` · {STATUS_KO.get(a['status'], a['status'])}"
                if a.get("approver") or a["tool"] in GATED_TOOLS:
                    s += f" · 승인자 {APPROVER_KO.get(a.get('approver'), a.get('approver'))}"
                if a.get("reason"):
                    s += f" · 사유: {a['reason']}"
                if a.get("message") and a["status"] != "executed":
                    s += f" · {a['message']}"
                lines.append(s)
            out.append("**행동과 승인**\n" + "\n".join(lines))

    facts = [f"원문 처리: {r.get('quarantine_outcome')}", f"자녀: {r.get('guardian_outcome')}"]
    if r.get("digest_items") is not None:
        facts.append(f"요약에 넣은 항목: {r['digest_items'] or '없음'}")
    if r.get("calendar_diff"):
        facts.append(f"달력 변경: {json.dumps(r['calendar_diff'], ensure_ascii=False)}")
    out.append("**결과** " + " · ".join(facts))

    card = r.get("card")
    if card:
        lines = [f"**{card.get('title')}**", *card.get("lines", []), *(f"[{b}]" for b in card.get("buttons") or [])]
        out.append("**어르신 카드**\n\n" + "  \n".join(f"> {x}" for x in lines))
    else:
        out.append("**어르신 카드** 보내지 않음")

    if r.get("safety_net"):
        out.append("**안전망** " + " / ".join(r["safety_net"]))
    if r.get("self_check"):
        out.append("**자기 점검** " + " / ".join(r["self_check"])
                   + (f" → 점검 후 남은 문제: {' / '.join(r['self_check_after'])}" if r.get("self_check_after") else " → 해결됨"))
    if r.get("error"):
        out.append(f"**오류** {r['error']}")

    trace = [f"model {r.get('model')}", f"걸린 시간 {r.get('elapsed_s')}초"]
    if r.get("thread_id"):
        trace.append(f"thread_id `{r['thread_id']}`")
    if r.get("langsmith_run_id"):
        trace.append(f"LangSmith run id `{r['langsmith_run_id']}`")
    out.append("**추적** " + " · ".join(trace))
    return "\n\n".join(out)


def build(run_dir: Path, out_root: Path) -> Path:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    recs = {}
    for line in (run_dir / "decisions.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            recs[r["event_id"]] = r
    scores = {}
    if (run_dir / "score.json").exists():
        sj = json.loads((run_dir / "score.json").read_text(encoding="utf-8"))
        scores = {e["event_id"]: e for e in sj.get("events", [])}

    out = out_root / run["run_id"]
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    index = [
        f"# 핵심 실행 기록 · {run['run_id']}",
        "",
        f"- 프로필: {run.get('profile')} · 모델: {run.get('model')}",
        f"- LangSmith 추적: {'켜짐 (프로젝트 ' + run['langsmith_project'] + ', 각 기록의 run id로 검색)' if run.get('langsmith_project') else '꺼짐'}",
    ]
    if (run_dir / "score.json").exists():
        index.append(f"- 이 실행의 채점: {sj['passed']}/{sj['total']} 전 항목 통과")
    index += [
        "",
        "각 기록은 입력 → 읽은 자료 → 도구 호출과 승인 → 최종 행동이나 보류 사유 순서로 따라갈 수 있다. "
        "원본은 같은 폴더의 `decisions.jsonl`(이 사례들의 결정 로그 줄)과 `cards.html`(카드 화면)이다.",
        "",
        "| # | 종류 | 사례 | 이벤트 | 판단 · 위험도 | 정답 일치 |",
        "|---|---|---|---|---|---|",
    ]
    picked: list[dict] = []
    for i, c in enumerate(VARIANT_CASES.get(run.get("profile", "base"), CASES), 1):
        rows = [recs[e] for e in c["events"] if e in recs]
        if not rows:
            continue
        picked += rows
        md = [f"# {i}. {c['title']}", "", f"**종류** {c['kind']} · **이벤트** {', '.join(c['events'])}", "",
              f"**보여 주는 것** {c['why']}", ""]
        md += [_event_md(r, scores.get(r["event_id"])) + "\n" for r in rows]
        (out / f"{c['key']}.md").write_text("\n".join(md), encoding="utf-8")
        verdicts = " → ".join(f"{r['decision']} · {r['risk']}" for r in rows)
        ok = " / ".join(("예" if scores[r["event_id"]].get("pass") else "아니오") if r["event_id"] in scores else "-"
                        for r in rows)
        index.append(f"| {i} | {c['kind']} | [{c['title']}]({c['key']}.md) | {', '.join(c['events'])} | {verdicts} | {ok} |")

    (out / "README.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    with (out / "decisions.jsonl").open("w", encoding="utf-8") as f:
        for r in picked:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    for name in ("cards.html", "score.md", "run.json"):
        if (run_dir / name).exists():
            shutil.copy(run_dir / name, out / name)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="재생 결과에서 제출용 핵심 실행 기록을 만든다.")
    p.add_argument("run_dir", help="runs/<run_id> 또는 runs/latest")
    p.add_argument("--out", default=str(config.ROOT / "records"), help="기록을 쓸 폴더 (기본 records/)")
    args = p.parse_args(argv)
    run_dir = config.run_dir(args.run_dir)
    if not (run_dir / "decisions.jsonl").exists():
        print(f"{run_dir}에 decisions.jsonl이 없어요. 먼저 python -m guard.replay로 실행하세요.", file=sys.stderr)
        return 2
    out = build(run_dir, Path(args.out))
    print(f"핵심 실행 기록을 만들었어요: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
