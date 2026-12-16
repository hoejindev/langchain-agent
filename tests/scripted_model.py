"""테스트 전용 대본 모델. 실제 LLM 대신 정해 둔 도구 호출을 순서대로 내놓는다.

배관(도구, 승인 중단·재개, 저장소, 채점)이 맞게 이어지는지만 확인한다.
판단 품질은 실제 모델(Gemini)로 돌려야 알 수 있다.
"""

from __future__ import annotations

import itertools
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

_ids = itertools.count(1)


def call(name: str, **args: Any) -> dict:
    return {"name": name, "args": args, "id": f"call_{next(_ids)}", "type": "tool_call"}


def turn(*calls: dict) -> AIMessage:
    return AIMessage(content="", tool_calls=list(calls))


class ScriptedModel(BaseChatModel):
    script: list[Any]  # AIMessage, 또는 그 차례에 던질 예외
    seen: list[list[Any]] = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedModel":
        return self

    def _generate(self, messages: list, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        self.seen.append(messages)
        if not self.script:
            raise RuntimeError("대본이 끝났는데 모델이 또 불렸음")
        msg = self.script.pop(0)
        if isinstance(msg, BaseException):
            raise msg
        return ChatResult(generations=[ChatGeneration(message=msg)])
