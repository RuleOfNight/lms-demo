import httpx
import pytest


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """Most tests cover the fixed rules. test_agent.py turns the assistant on.

    A real key may sit in .env, so no test may reach the provider.
    """
    monkeypatch.setenv("AI_ANSWERS", "off")

    def blocked(*args, **kwargs):
        raise httpx.ConnectError("Tests must not use the network.")

    monkeypatch.setattr(httpx, "post", blocked)
