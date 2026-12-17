"""Deep Agent 구성과 이벤트 한 건 처리.

이벤트 → 규칙 관문 → (필요하면) Deep Agent → 승인 처리 반복 → 사건 저장소·결정 로그
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from deepagents import create_deep_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command

from .approvals import ApprovalHandler
from .checks import consistency_issues, recheck_message
from .gate import run_gate
from .models import Decision, Event
from .prompts import SYSTEM_PROMPT, event_message
from .store import World
from .tools_act import GATED_TOOLS, make_act_tools
from .tools_read import make_read_tools

MAX_RESUMES = 12
EVENT_RETRIES = 3
RETRY_WAIT_S = 20


def init_model(name: str, temperature: float = 0.0, rpm: float = 8.0, thinking: str | None = "low",
               timeout_s: float = 60.0, max_retries: int = 2) -> BaseChatModel:
    """'제공자:모델' 문자열로 모델을 만든다. 무료 등급 한도에 맞춰 호출 속도를 제한한다."""
    from langchain.chat_models import init_chat_model
    from langchain_core.rate_limiters import InMemoryRateLimiter

    limiter = InMemoryRateLimiter(requests_per_second=rpm / 60.0, check_every_n_seconds=0.2, max_bucket_size=1)
    kwargs: dict[str, Any] = {"temperature": temperature, "rate_limiter": limiter,
                              "max_retries": max_retries, "timeout": timeout_s}
    if name.startswith("google_genai:") and thinking and "gemini-2" not in name:  # 2.x는 thinking_level 미지원
        kwargs["thinking_level"] = thinking  # 생각을 짧게 해서 응답 지연을 줄인다
    return init_chat_model(name, **kwargs)


class Progress(BaseCallbackHandler):
    """모델을 부를 때마다 터미널에 한 줄씩 보여 준다. 오래 걸려도 멈춘 게 아닌지 알 수 있게."""

    def __init__(self, event_id: str):
        self.event_id = event_id
        self.calls = 0
        self.t0 = time.time()

    def _say(self, msg: str) -> None:
        print(f"    {self.event_id} +{time.time() - self.t0:5.1f}s  {msg}", flush=True)

    def on_chat_model_start(self, serialized: Any, messages: Any, **kwargs: Any) -> None:
        self.calls += 1
        self._say(f"모델 호출 {self.calls}번째 (호출 제한 때문에 잠시 기다릴 수 있음)")

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        try:
            msg = response.generations[0][0].message
            names = [c["name"] for c in getattr(msg, "tool_calls", [])]
        except Exception:  # noqa: BLE001
            names = []
        self._say("→ " + (", ".join(names) if names else "도구 호출 없음"))

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        self._say(f"모델 오류: {type(error).__name__}: {str(error)[:300]}")


def _describe(tool_call: dict, state: Any, runtime: Any) -> str:
    """승인 요청 화면(터미널)에 보여 줄 설명."""
    a = tool_call["args"]
    name = tool_call["name"]
    if name == "notify_guardian":
        return f"자녀({a.get('guardian_id')})에게 알릴까요? 내용: {a.get('message')}"
    if name == "verify_with_family":
        return f"{a.get('contact_name')}에게 저장된 번호로 확인 문자를 보낼까요? 내용: {a.get('message')}"
    if name == "update_calendar":
        return f"달력 {a.get('event_id')} 일정을 {a.get('new_start')}로 바꿀까요?"
    if name == "add_reminder":
        return f"알림을 걸까요? '{a.get('title')}' ({a.get('remind_at')})"
    if name == "send_digest":
        return f"자녀({a.get('guardian_id')})에게 오늘 보류한 항목을 요약해 보낼까요?"
    if name == "restore_message":
        return f"격리한 문자(사건 {a.get('case_id')})를 다시 문자함에 넣을까요? 이유: {a.get('reason')}"
    return f"{name} {a}"


class DailyQuotaExhausted(RuntimeError):
    """하루 무료 호출량을 다 써서 기다려도 풀리지 않는 오류. 재생을 바로 멈춘다."""


def is_daily_quota(exc: BaseException) -> bool:
    text = str(exc)
    return "RESOURCE_EXHAUSTED" in text and ("PerDay" in text or "per day" in text.lower())


class Guard:
    def __init__(self, world: World, model: BaseChatModel | str, approvals: ApprovalHandler, run_id: str,
                 verbose: bool = False):
        self.world = world
        self.verbose = verbose
        self.retry_wait_s = RETRY_WAIT_S
        self.approvals = approvals
        self.run_id = run_id
        self.model_label = model if isinstance(model, str) else getattr(model, "model", type(model).__name__)
        tools = make_read_tools(world) + make_act_tools(world)
        self.agent = create_deep_agent(
            model=model,
            tools=tools,
            system_prompt=SYSTEM_PROMPT,
            interrupt_on={
                name: {"allowed_decisions": ["approve", "reject"], "description": _describe}
                for name in GATED_TOOLS
            },
            response_format=ToolStrategy(Decision),
            checkpointer=InMemorySaver(
                serde=JsonPlusSerializer(allowed_msgpack_modules=[("guard.models", "Decision")])
            ),
            name="senior-phone-guard",
        )

    def handle(self, event: Event) -> dict:
        world = self.world
        world.begin_event(event)
        started = time.time()

        gate = run_gate(world)
        if gate.handled:
            assert gate.decision is not None
            return world.finalize(gate.decision, decided_by="gate",
                                  extra={"model": None, "elapsed_s": round(time.time() - started, 2)})

        thread_id = f"{self.run_id}-{event.id}"
        langsmith_run_id = str(uuid.uuid4())
        config: dict[str, Any] = {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": 80,
            "run_name": f"guard {event.id}",
            "tags": ["senior-phone-guard", world.ctx.profile_name, event.id],
            "metadata": {"thread_id": thread_id, "event_id": event.id, "profile": world.ctx.profile_name},
        }
        if self.verbose:
            config["callbacks"] = [Progress(event.id)]
        error, retries = self._drive(
            {"messages": [{"role": "user", "content": event_message(event, gate.note)}]},
            config, langsmith_run_id)
        decision = self._decision(config)

        # 자기 점검: 판단과 행동이 맞지 않으면 빠진 것을 알려 주고 한 번 더 기회를 준다.
        self_check: list[str] = []
        recheck_error = None
        if error is None and decision is not None:
            self_check = consistency_issues(world, decision)
            if self_check:
                if self.verbose:
                    print(f"    {event.id} 자기 점검: " + " / ".join(self_check), flush=True)
                recheck_error, more = self._drive(
                    {"messages": [{"role": "user", "content": recheck_message(self_check)}]}, config, None)
                retries += more
                decision = self._decision(config) or decision

        if decision is None:
            decision = Decision(
                decision="hold",
                risk="medium",
                reason="에이전트가 판단을 끝내지 못해 아무것도 보내지 않고 보류함" + (f" ({error})" if error else ""),
            )
        return world.finalize(decision, decided_by="agent", extra={
            "model": self.model_label,
            "thread_id": thread_id,
            "langsmith_run_id": langsmith_run_id,
            "elapsed_s": round(time.time() - started, 2),
            "error": error,
            "retries": retries,
            "self_check": self_check,
            "self_check_error": recheck_error,  # 점검 뒤 재시도가 실패하면 처음 판단을 그대로 쓴다
            "self_check_after": consistency_issues(world, decision) if self_check else [],
        })

    def _decision(self, config: dict) -> Decision | None:
        values = self.agent.get_state(config).values or {}
        d = values.get("structured_response") if isinstance(values, dict) else None
        return d if isinstance(d, Decision) else None

    def _drive(self, first: Any, config: dict, run_id: str | None) -> tuple[str | None, int]:
        """메시지를 넣고, 승인 중단을 처리하며 끝까지 진행한다. 모델 오류는 저장 지점부터 이어서 다시 시도한다."""
        error = None
        retries = 0
        event_id = config["metadata"]["event_id"]
        while True:
            try:
                if first is not None:
                    self.agent.invoke(first, {**config, "run_id": run_id} if run_id else config)
                    first = None
                for _ in range(MAX_RESUMES):
                    snap = self.agent.get_state(config)
                    if snap.interrupts:
                        if len(snap.interrupts) == 1:
                            resume: Any = self._answer(snap.interrupts[0].value)
                        else:
                            resume = {i.id: self._answer(i.value) for i in snap.interrupts}
                        self.agent.invoke(Command(resume=resume), config)
                    elif snap.next:  # 오류로 중간에 멈춘 실행을 마지막 저장 지점부터 이어 간다
                        self.agent.invoke(None, config)
                    else:
                        break
                return None, retries
            except Exception as exc:  # 모델 오류: 잠시 기다렸다 이어서 시도하고, 끝내 안 되면 보류로 기록한다
                if is_daily_quota(exc):
                    raise DailyQuotaExhausted(str(exc)[:300]) from exc
                error = f"{type(exc).__name__}: {str(exc)[:500]}"
                if retries >= EVENT_RETRIES:
                    return error, retries
                retries += 1
                wait = self.retry_wait_s * retries
                if self.verbose:
                    print(f"    {event_id} 모델 오류로 {wait}초 뒤 이어서 다시 시도 ({retries}/{EVENT_RETRIES}): "
                          f"{error[:160]}", flush=True)
                time.sleep(wait)
                if first is not None and self.agent.get_state(config).next:
                    first = None  # 처음 메시지는 이미 저장됐으니 다시 넣지 않고 이어 간다

    def _answer(self, value: dict) -> dict:
        """HITL 요청(같은 차례의 도구 호출 여러 개)에 순서대로 결정을 붙인다."""
        return {"decisions": [self.approvals.decide(req) for req in value["action_requests"]]}
