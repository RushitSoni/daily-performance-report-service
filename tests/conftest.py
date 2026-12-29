import httpx
import pytest

@pytest.fixture(autouse=True)
def no_real_model(monkeypatch):
    """Tests must never call Ollama, even when it is running."""
    def refuse(*a, **k): raise httpx.ConnectError("tests do not call the model")
    monkeypatch.setattr(httpx, "post", refuse)
