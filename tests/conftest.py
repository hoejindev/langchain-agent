import pytest


@pytest.fixture(autouse=True)
def _no_retry_wait(monkeypatch):
    """테스트에서는 모델 오류 뒤 재시도 대기를 하지 않는다."""
    monkeypatch.setattr("guard.agent.RETRY_WAIT_S", 0)
