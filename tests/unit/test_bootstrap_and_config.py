"""Bootstrap, typed configuration, secret redaction, and CLI smoke tests (RF-002)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ragforge import PRODUCT_NAME, WORKSPACE_DIR_NAME, __version__
from ragforge.cli.app import app
from ragforge.config import REDACTED, RAGForgeConfig, load_config
from ragforge.errors import ConfigurationError

runner = CliRunner()


def test_package_metadata() -> None:
    assert PRODUCT_NAME == "RAGForge AI"
    assert WORKSPACE_DIR_NAME == ".ragforge"
    assert __version__ == "0.1.0"


def test_config_defaults_are_offline_and_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    for env_var in (
        "RAGFORGE_ENVIRONMENT",
        "RAGFORGE_WORKSPACE_DIR",
        "RAGFORGE_LOG_LEVEL",
        "RAGFORGE_LLM_PROVIDER",
        "RAGFORGE_LLM_MODEL",
        "RAGFORGE_OPENAI_API_KEY",
        "RAGFORGE_GOOGLE_API_KEY",
        "RAGFORGE_LANGSMITH_ENABLED",
        "RAGFORGE_LANGSMITH_API_KEY",
        "RAGFORGE_API_HOST",
        "RAGFORGE_API_PORT",
    ):
        monkeypatch.delenv(env_var, raising=False)

    cfg = load_config(_env_file=None)
    assert isinstance(cfg, RAGForgeConfig)
    assert cfg.environment == "development"
    assert cfg.workspace_dir == Path(".ragforge")
    assert cfg.llm_provider == "none"
    assert cfg.langsmith_enabled is False
    assert cfg.api_host == "127.0.0.1"
    assert cfg.api_port == 8000


def test_config_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAGFORGE_ENVIRONMENT", "test")
    monkeypatch.setenv("RAGFORGE_LLM_PROVIDER", "openai")
    monkeypatch.setenv("RAGFORGE_API_PORT", "8765")

    cfg = load_config(_env_file=None)
    assert cfg.environment == "test"
    assert cfg.llm_provider == "openai"
    assert cfg.api_port == 8765


def test_config_rejects_invalid_values() -> None:
    with pytest.raises(ConfigurationError):
        load_config(_env_file=None, api_port=99999)

    with pytest.raises(ConfigurationError):
        load_config(_env_file=None, workspace_dir=Path("../escape"))

    with pytest.raises(ConfigurationError):
        load_config(_env_file=None, langsmith_enabled=True, langsmith_api_key=None)

    with pytest.raises(ConfigurationError):
        load_config(_env_file=None, unknown_setting="boom")


@pytest.mark.security
def test_secrets_are_redacted_in_summary_repr_and_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    secret_openai = "sk-test-super-secret-openai-token-12345"
    secret_google = "AIza-test-super-secret-gemini-token-67890"
    monkeypatch.setenv("RAGFORGE_OPENAI_API_KEY", secret_openai)
    monkeypatch.setenv("RAGFORGE_GOOGLE_API_KEY", secret_google)

    cfg = load_config(_env_file=None)
    summary = cfg.safe_summary()

    assert summary["openai_api_key"] == REDACTED
    assert summary["google_api_key"] == REDACTED
    assert secret_openai not in json.dumps(summary)
    assert secret_google not in json.dumps(summary)
    assert secret_openai not in repr(cfg)
    assert secret_google not in repr(cfg)

    result = runner.invoke(app, ["config", "show", "--json"])
    assert result.exit_code == 0
    assert secret_openai not in result.stdout
    assert secret_google not in result.stdout
    parsed = json.loads(result.stdout)
    assert parsed["openai_api_key"] == REDACTED
    assert parsed["google_api_key"] == REDACTED


def test_cli_version_and_doctor_smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RAGFORGE_LANGSMITH_ENABLED", raising=False)
    monkeypatch.delenv("RAGFORGE_LANGSMITH_API_KEY", raising=False)

    ver = runner.invoke(app, ["version", "--json"])
    assert ver.exit_code == 0
    assert json.loads(ver.stdout) == {"product": PRODUCT_NAME, "version": __version__}

    doc = runner.invoke(app, ["doctor", "--workspace", str(tmp_path), "--json"])
    assert doc.exit_code == 0
    report = json.loads(doc.stdout)
    assert report["status"] == "ok"
    assert report["state_dir_exists"] is False
    assert Path(report["workspace_path"]) == tmp_path.resolve()
