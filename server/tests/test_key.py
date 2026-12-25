"""The command that asks for the DeepSeek key."""

from pathlib import Path

import httpx
import pytest

from argus import key as command
from argus.config import Settings, read_environment, readable_by_others

from .support import replying

KEY = "sk-0123456789abcdef"
MODELS = httpx.Response(200, json={"data": [{"id": "deepseek-v4-pro"}, {"id": "deepseek-flash"}]})
BALANCE = httpx.Response(200, json={"balance_infos": [{"currency": "USD", "total_balance": "4.20"}]})


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    for name in ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr(command, "getpass", lambda _: f" {KEY}\n")
    return Settings(data_dir=tmp_path / "data", env_file=tmp_path / ".env", web_dist=tmp_path / "dist")


def test_a_working_key_is_saved_for_this_user_only(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    settings.env_file.with_name(".env.example").write_text("# A comment\nDEEPSEEK_API_KEY=\n# ARGUS_PORT=8765\n")
    transport, seen = replying(MODELS, BALANCE)
    command.ask_for_key(settings, transport)
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert read_environment(settings.env_file) == {"DEEPSEEK_API_KEY": KEY}
    assert not readable_by_others(settings.env_file)
    assert settings.env_file.read_text().startswith("# A comment\n")
    assert settings.env_file.read_text().endswith("# ARGUS_PORT=8765\n")
    shown = capsys.readouterr().out
    assert "deepseek-flash, deepseek-v4-pro" in shown
    assert "4.20 USD" in shown
    assert KEY not in shown


def test_a_new_key_replaces_the_old_one_and_nothing_else(settings: Settings) -> None:
    settings.env_file.write_text("ARGUS_PORT=9000\nDEEPSEEK_API_KEY=sk-old-old-old\nOLLAMA_CONTEXT=4096")
    settings.env_file.chmod(0o644)
    transport, _ = replying(MODELS, BALANCE)
    command.ask_for_key(settings, transport)
    assert read_environment(settings.env_file) == {
        "ARGUS_PORT": "9000",
        "DEEPSEEK_API_KEY": KEY,
        "OLLAMA_CONTEXT": "4096",
    }
    assert "sk-old" not in settings.env_file.read_text()
    assert not readable_by_others(settings.env_file)


def test_a_refused_key_changes_nothing(settings: Settings) -> None:
    settings.env_file.write_text("DEEPSEEK_API_KEY=sk-old-old-old\n")
    transport, _ = replying(httpx.Response(401, json={"error": {"message": "wrong"}}))
    with pytest.raises(SystemExit, match="does not accept"):
        command.ask_for_key(settings, transport)
    assert settings.env_file.read_text() == "DEEPSEEK_API_KEY=sk-old-old-old\n"


def test_without_a_connection_the_key_is_kept_unchecked(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    transport, _ = replying(httpx.ConnectError("no network"))
    command.ask_for_key(settings, transport)
    assert read_environment(settings.env_file) == {"DEEPSEEK_API_KEY": KEY}
    assert "could not be checked now (unreachable)" in capsys.readouterr().out


@pytest.mark.parametrize("typed", ["", "   ", KeyboardInterrupt(), EOFError()])
def test_giving_up_changes_nothing(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, typed: str | BaseException
) -> None:
    def answer(_: str) -> str:
        if isinstance(typed, BaseException):
            raise typed
        return typed

    monkeypatch.setattr(command, "getpass", answer)
    with pytest.raises(SystemExit, match="Nothing has changed"):
        command.ask_for_key(settings)
    assert not settings.env_file.exists()


def test_the_key_is_only_taken_from_a_terminal(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    with pytest.raises(SystemExit, match="in a terminal"):
        command.ask_for_key(settings)
    assert not settings.env_file.exists()
