from fastapi.testclient import TestClient

from sandbox import __version__
from sandbox.api.app import create_app
from sandbox.settings import Settings, get_settings


def test_health_reports_ok_and_version():
    client = TestClient(create_app())

    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__


def test_health_never_returns_key_values(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-value")
    get_settings.cache_clear()
    try:
        response = TestClient(create_app()).get("/api/health")
    finally:
        get_settings.cache_clear()

    assert response.json()["openrouter_key_set"] is True
    assert "sk-test-value" not in response.text


def test_settings_defaults_need_no_env_file(monkeypatch):
    monkeypatch.delenv("JUDGE_MODEL", raising=False)
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    settings = Settings(_env_file=None)

    assert settings.judge_model == "google/gemini-3.1-flash-lite"
    assert settings.database_path.name == "sandbox.db"


def test_empty_env_values_count_as_not_set(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setenv("SIM_MODEL", "")
    settings = Settings(_env_file=None)

    assert settings.openrouter_api_key is None
    assert settings.sim_model is None
