"""Gemini 연결 점검: 모델을 한 번만 불러서 키, 모델 이름, 응답 시간을 확인한다.

    python -m guard.check                                   # .env의 GUARD_MODEL로 점검
    python -m guard.check --model google_genai:gemini-2.5-flash
    python -m guard.check --list                            # 이 키로 쓸 수 있는 모델 목록
"""

from __future__ import annotations

import argparse
import os
import sys
import time

from . import config


def list_models() -> int:
    from google import genai

    client = genai.Client()
    names = []
    for m in client.models.list():
        actions = getattr(m, "supported_actions", None) or []
        if "generateContent" in actions and "gemini" in (m.name or ""):
            names.append(m.name.removeprefix("models/"))
    for n in sorted(names):
        print(f"google_genai:{n}")
    print(f"\n{len(names)}개. 이 중 하나를 .env의 GUARD_MODEL에 넣거나 --model로 점검해 보세요.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Gemini 연결 점검")
    p.add_argument("--model", default=None)
    p.add_argument("--list", action="store_true", help="쓸 수 있는 모델 목록")
    args = p.parse_args(argv)

    config.load_env()
    os.environ["LANGSMITH_TRACING"] = "false"
    name = args.model or config.model_name()
    if name.startswith("google_genai:") and not os.getenv("GOOGLE_API_KEY"):
        print("GOOGLE_API_KEY가 없어요. .env에 키를 넣어 주세요.")
        return 2
    if args.list:
        return list_models()
    from .agent import init_model

    model = init_model(name, config.temperature(), rpm=60, thinking=config.thinking_level(),
                       timeout_s=config.timeout_seconds(), max_retries=0)
    print(f"모델 {name} (생각 수준 {config.thinking_level() or '기본'}, 제한 {config.timeout_seconds():g}초) 호출 중…",
          flush=True)
    t0 = time.time()
    try:
        reply = model.invoke("한 단어로만 답해 주세요: 안녕")
    except Exception as exc:  # noqa: BLE001
        print(f"실패 ({time.time() - t0:.1f}초): {type(exc).__name__}: {str(exc)[:500]}")
        return 1
    text = reply.content if isinstance(reply.content, str) else str(reply.content)
    print(f"성공 ({time.time() - t0:.1f}초): {text.strip()[:100]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
