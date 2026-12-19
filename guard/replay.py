"""시나리오 재생기.

    python -m guard.replay --profile base
    python -m guard.replay --profile notify_all          # 개인화 변형
    python -m guard.replay --events E01,E02,E03          # 일부만
    python -m guard.replay --interactive                 # 승인을 터미널에서 직접

결과는 runs/<시각>-<프로필>/ 에 남고, runs/latest가 마지막 실행을 가리킨다.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from . import config
from .models import DECISION_KO
from .store import Context, World, load_events, write_json


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="어르신 폰 지킴이 시나리오 재생")
    p.add_argument("--profile", default="base", help="base 또는 notify_all")
    p.add_argument("--events", default="", help="재생할 이벤트 ID (쉼표로 구분). 비우면 전체")
    p.add_argument("--interactive", action="store_true", help="승인을 터미널에서 직접 입력")
    p.add_argument("--model", default=None,
                   help="모델 (기본: .env의 GUARD_MODEL). scripted면 API 키 없이 미리 적은 대본으로 재생")
    p.add_argument("--run-id", default=None)
    p.add_argument("--quiet", action="store_true", help="모델 호출 진행 상황을 숨김")
    args = p.parse_args(argv)

    config.load_env()
    model_name = args.model or config.model_name()
    scripted = model_name == "scripted"
    if model_name.startswith("google_genai:") and not os.getenv("GOOGLE_API_KEY"):
        print("GOOGLE_API_KEY가 없어요. .env.example을 .env로 복사하고 키를 넣어 주세요.", file=sys.stderr)
        return 2

    if _tracing_on() and not (os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY")):
        print("LangSmith 키가 없어 추적을 끄고 진행해요. 켜려면 .env에 LANGSMITH_API_KEY를 넣어 주세요.")
        for var in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
            os.environ[var] = "false"

    from .agent import DailyQuotaExhausted, Guard, init_model
    from .approvals import ApprovalHandler
    from .render import render_html

    run_id = args.run_id or f"{datetime.now():%Y%m%d-%H%M%S}-{args.profile}"
    run_dir = config.RUNS / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    ctx = Context.load(args.profile)
    world = World(ctx, run_dir)
    wanted = {e.strip() for e in args.events.split(",") if e.strip()}
    events = [e for e in load_events() if not wanted or e.id in wanted]
    if scripted:
        from .scripted import SCRIPTS, ScriptedModel, script_for
        if args.profile not in SCRIPTS:
            print(f"대본이 있는 프로필은 {', '.join(SCRIPTS)}뿐이에요.", file=sys.stderr)
            return 2
        print("대본 재생: 모델 판단 대신 미리 적은 대본을 씁니다 (API 키 불필요). 실제 판단 결과는 records/를 보세요.")
        model = ScriptedModel(script=script_for(args.profile, [e.id for e in events]))
    else:
        model = init_model(model_name, config.temperature(), config.requests_per_minute(),
                           thinking=config.thinking_level(), timeout_s=config.timeout_seconds())
    guard = Guard(world, model, ApprovalHandler(world, "interactive" if args.interactive else "replay"), run_id,
                  verbose=not args.quiet)

    write_json(run_dir / "run.json", {
        "run_id": run_id, "profile": args.profile, "model": model_name,
        "events": [e.id for e in events], "started_at": datetime.now().isoformat(timespec="seconds"),
        "langsmith_project": os.getenv("LANGSMITH_PROJECT") if _tracing_on() else None,
    })

    print(f"재생 시작: {run_id} (모델 {model_name}, 이벤트 {len(events)}건, 분당 최대 {config.requests_per_minute():g}회 호출)", flush=True)
    for ev in events:
        if not args.quiet:
            print(f"  {ev.id} 처리 중…", flush=True)
        try:
            rec = guard.handle(ev)
        except DailyQuotaExhausted as exc:
            print(f"\n  {ev.id}에서 멈춤: 이 모델의 하루 무료 호출량을 다 썼어요. 기다려도 오늘은 풀리지 않아요.\n"
                  f"  - 한국 시간 오후 5시(미국 태평양 자정)쯤 초기화된 뒤 다시 돌리거나\n"
                  f"  - 다른 모델로 돌리세요: --model google_genai:gemini-2.5-flash-lite (모델마다 따로 셈)\n"
                  f"  - 이 실행({run_dir.name})은 {ev.id} 앞까지만 기록돼 채점에 쓰지 마세요.\n"
                  f"  원문: {exc}", flush=True)
            sys.exit(2)
        flag = " ⚠" if rec.get("error") else ""
        q = {"quarantine": " [격리]", "restore": " [복원]"}.get(rec["quarantine_outcome"], "")
        g = "" if rec["guardian_outcome"] == "none" else f" [자녀: {rec['guardian_outcome']}]"
        print(f"  {ev.id} {DECISION_KO[rec['decision']]:<5} 위험 {rec['risk']:<6} "
              f"({rec['decided_by']}, {rec['elapsed_s']}s){q}{g}{flag}")
        if rec.get("error"):
            print(f"      오류: {rec['error']}")

    html = render_html(run_dir)
    _point_latest(run_dir)
    print(f"\n결과: {run_dir}")
    print(f"카드 화면: {html}")
    print(f"채점: python score.py {run_dir}")
    return 0


def _tracing_on() -> bool:
    return any(os.getenv(v, "").lower() == "true"
               for v in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"))


def _point_latest(run_dir: Path) -> None:
    latest = config.RUNS / "latest"
    (config.RUNS / "LATEST").unlink(missing_ok=True)
    try:
        if latest.is_symlink() or latest.exists():
            latest.unlink()
        latest.symlink_to(run_dir.name)
    except OSError:  # 심볼릭 링크를 못 만드는 환경(일부 Windows)에서는 경로 파일로 남긴다
        (config.RUNS / "LATEST").write_text(str(run_dir), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
