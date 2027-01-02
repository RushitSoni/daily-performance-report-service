import httpx
import pytest
from app import config
from app.llm import worksplit

@pytest.fixture(autouse=True)
def no_real_model(monkeypatch, tmp_path):
    """Tests must never call Ollama, even when it is running, or touch the saved labels."""
    def refuse(*a, **k): raise httpx.ConnectError("tests do not call the model")
    monkeypatch.setattr(httpx, "post", refuse)
    monkeypatch.setattr(config, "LABEL_DB", str(tmp_path / "labels.sqlite"))
    worksplit._cache.clear(); worksplit._meta.clear()
