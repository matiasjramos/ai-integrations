import pytest

from phone_store_assistant import config
from phone_store_assistant.config import load_settings

ENV_NAMES = [
    "CLAUDE_MODEL", "CLAUDE_EFFORT", "GOOGLE_SERVICE_ACCOUNT_FILE", "GOOGLE_SHEET_ID",
    "GOOGLE_SHEET_WORKSHEET", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "LEADS_DB_PATH",
    "CATALOG_JSON_PATH", "GOOGLE_SERVICE_ACCOUNT_JSON",
    "MAX_USER_MESSAGES", "PUBLIC_DEMO",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.setattr(config, "load_dotenv", lambda *a, **k: None)  # ignore any local .env
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_defaults():
    s = load_settings()
    assert s.anthropic_model == "claude-opus-5-5"
    assert s.effort == "medium"
    assert s.google_sheet_worksheet == "catalog"
    assert s.leads_db_path == "leads.db"
    assert s.telegram_bot_token is None
    assert s.catalog_json_path.name == "catalog.json"
    assert s.catalog_json_path.is_absolute()
    assert s.catalog_json_path.exists()


def test_catalog_path_independent_of_cwd(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert load_settings().catalog_json_path.exists()


def test_empty_strings_are_unset(monkeypatch):
    monkeypatch.setenv("CLAUDE_MODEL", "")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("CLAUDE_EFFORT", "")
    s = load_settings()
    assert s.anthropic_model == "claude-opus-5-5"
    assert s.telegram_bot_token is None
    assert s.effort == "medium"


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("CLAUDE_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("CLAUDE_EFFORT", "high")
    s = load_settings()
    assert s.anthropic_model == "claude-haiku-5-5"
    assert s.effort == "high"


def test_invalid_effort_raises(monkeypatch):
    monkeypatch.setenv("CLAUDE_EFFORT", "extreme")
    with pytest.raises(ValueError):
        load_settings()


def test_service_account_json_is_parsed(monkeypatch):
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", '{"client_email": "bot@example.com"}')
    assert load_settings().google_service_account_info == {"client_email": "bot@example.com"}
    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    assert load_settings().google_service_account_info is None


def test_service_account_info_is_not_in_repr(monkeypatch):
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", '{"private_key": "SECRET-KEY"}')
    assert "SECRET-KEY" not in repr(load_settings())


@pytest.mark.parametrize("raw", ["{not json SECRET-KEY", '["SECRET-KEY"]', '"SECRET-KEY"'])
def test_invalid_service_account_json_raises_without_secret(monkeypatch, raw):
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", raw)
    with pytest.raises(ValueError, match="GOOGLE_SERVICE_ACCOUNT_JSON is not valid JSON") as ei:
        load_settings()
    assert "SECRET" not in str(ei.value)
    assert ei.value.__suppress_context__


def test_demo_guards_default_off():
    s = load_settings()
    assert s.max_user_messages == 0
    assert s.public_demo is False


def test_max_user_messages_parsed(monkeypatch):
    monkeypatch.setenv("MAX_USER_MESSAGES", "5")
    assert load_settings().max_user_messages == 5


@pytest.mark.parametrize("raw", ["-1", "abc", "1.5"])
def test_invalid_max_user_messages_raises(monkeypatch, raw):
    monkeypatch.setenv("MAX_USER_MESSAGES", raw)
    with pytest.raises(ValueError, match="MAX_USER_MESSAGES"):
        load_settings()


@pytest.mark.parametrize("raw,expected", [("1", True), ("true", True), ("YES", True),
                                          ("True", True), ("0", False), ("no", False),
                                          ("off", False), ("", False)])
def test_public_demo_parsing(monkeypatch, raw, expected):
    monkeypatch.setenv("PUBLIC_DEMO", raw)
    assert load_settings().public_demo is expected
