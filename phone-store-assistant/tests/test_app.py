from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from phone_store_assistant import chat, config
from phone_store_assistant.chat import ChatError


APP = Path(__file__).resolve().parent.parent / "app.py"


class FakeSession:
    def __init__(self, reply="Hello from the fake assistant", error=None):
        self.reply, self.error = reply, error
        self.usage = {"input_tokens": 7, "output_tokens": 3}

    def send(self, text):
        if self.error:
            raise self.error
        return self.reply


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    import streamlit as st

    monkeypatch.setattr(config, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("LEADS_DB_PATH", str(tmp_path / "leads.db"))
    for name in ("GOOGLE_SERVICE_ACCOUNT_FILE", "GOOGLE_SHEET_ID", "TELEGRAM_BOT_TOKEN",
                 "TELEGRAM_CHAT_ID", "MAX_USER_MESSAGES", "PUBLIC_DEMO"):
        monkeypatch.delenv(name, raising=False)
    st.cache_resource.clear()  # resources are cached per process; isolate tests
    yield
    st.cache_resource.clear()


def _run(monkeypatch, session):
    # app.py looks the factory up on the chat module, so patch it there.
    monkeypatch.setattr(chat, "create_chat_session", lambda *a, **k: session)
    return AppTest.from_file(str(APP), default_timeout=30).run()


def test_renders_without_exception(monkeypatch):
    at = _run(monkeypatch, FakeSession())
    assert not at.exception
    assert not at.error


def test_message_shows_reply(monkeypatch):
    at = _run(monkeypatch, FakeSession())
    at.chat_input[0].set_value("Do you have iPhones?").run()
    assert not at.exception
    texts = [m.markdown[0].value for m in at.chat_message]
    assert "Do you have iPhones?" in texts
    assert "Hello from the fake assistant" in texts


def test_chat_error_shows_error(monkeypatch):
    at = _run(monkeypatch, FakeSession(error=ChatError("Service unavailable, try again.")))
    at.chat_input[0].set_value("hi").run()
    assert not at.exception
    assert [e.value for e in at.error] == ["Service unavailable, try again."]


def test_chat_error_drops_orphan_user_message(monkeypatch):
    # The session rolls the failed turn back, so the UI must not keep it either.
    at = _run(monkeypatch, FakeSession(error=ChatError("Service unavailable, try again.")))
    at.chat_input[0].set_value("hi").run()
    assert len(at.chat_message) == 0
    assert at.session_state["messages"] == []
    at.run()  # a later rerun keeps showing a clean history
    assert len(at.chat_message) == 0


def test_leads_query_failure_shows_warning_not_crash(monkeypatch):
    from phone_store_assistant.leads import SqliteLeadRepository

    def boom(self, *a, **k):
        raise RuntimeError("db locked")

    monkeypatch.setattr(SqliteLeadRepository, "list_recent", boom)
    at = _run(monkeypatch, FakeSession())
    assert not at.exception
    assert any("recent leads" in w.value for w in at.warning)
    assert len(at.chat_input) == 1


def test_session_construction_failure_shows_error(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("secret-ish detail")

    monkeypatch.setattr(chat, "create_chat_session", boom)
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    assert not at.exception
    assert [e.value for e in at.error] == [
        "Could not start the assistant. Check your provider configuration and restart."]
    assert len(at.chat_input) == 0


def test_missing_key_shows_setup(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    at = _run(monkeypatch, FakeSession())
    assert not at.exception
    assert any("Setup needed" in w.value for w in at.warning)
    assert len(at.chat_input) == 0


def test_httpx_request_logs_are_silenced():
    # The Telegram request URL contains the bot token; INFO request logs would leak it.
    import logging

    AppTest.from_file(str(APP)).run()
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


class LeadCreatingSession(FakeSession):
    """Mimics a turn that saves a lead and is answered by the fallback model."""

    def __init__(self, db_path):
        super().__init__()
        self.db_path, self.last_model = db_path, "primary-model"

    def send(self, text):
        from phone_store_assistant.leads import SqliteLeadRepository
        from phone_store_assistant.models import Lead

        SqliteLeadRepository(self.db_path).save(Lead("Juan", "3511234567", "SAM-A55-256", "buy"))
        self.usage = {"input_tokens": 100, "output_tokens": 20}
        self.last_model = "fallback-model"
        return self.reply


def test_sidebar_reflects_the_turn_just_sent(monkeypatch, tmp_path):
    at = _run(monkeypatch, LeadCreatingSession(str(tmp_path / "leads.db")))
    at.chat_input[0].set_value("Quiero el A55").run()
    assert not at.exception
    sidebar_text = " ".join(m.value for m in at.sidebar.markdown)
    assert "SAM-A55-256" in sidebar_text
    assert "fallback-model" in sidebar_text
    assert at.sidebar.json[0].value.find("100") != -1
    assert "Hello from the fake assistant" in [m.markdown[0].value for m in at.chat_message]


def test_message_cap_hides_input_and_shows_info(monkeypatch):
    monkeypatch.setenv("MAX_USER_MESSAGES", "2")
    at = _run(monkeypatch, FakeSession())
    at.chat_input[0].set_value("one").run()
    assert len(at.chat_input) == 1 and not at.info
    at.chat_input[0].set_value("two").run()
    assert not at.exception
    assert len(at.chat_input) == 0
    assert any("limit" in i.value for i in at.info)


def test_message_cap_survives_new_conversation(monkeypatch):
    monkeypatch.setenv("MAX_USER_MESSAGES", "1")
    at = _run(monkeypatch, FakeSession())
    at.chat_input[0].set_value("one").run()
    at.sidebar.button[0].click().run()  # "New conversation"
    assert at.session_state["messages"] == []
    assert len(at.chat_input) == 0
    assert any("limit" in i.value for i in at.info)


def test_failed_turn_does_not_count_toward_cap(monkeypatch):
    monkeypatch.setenv("MAX_USER_MESSAGES", "1")
    at = _run(monkeypatch, FakeSession(error=ChatError("Service unavailable, try again.")))
    at.chat_input[0].set_value("hi").run()
    assert len(at.chat_input) == 1
    assert not at.info


def test_no_cap_by_default(monkeypatch):
    at = _run(monkeypatch, FakeSession())
    for text in ("a", "b", "c"):
        at.chat_input[0].set_value(text).run()
    assert len(at.chat_input) == 1
    assert not at.info


def test_leads_expander_visible_by_default(monkeypatch):
    at = _run(monkeypatch, FakeSession())
    assert [e.label for e in at.sidebar.expander] == ["Recent leads (seller view)"]


def test_public_demo_hides_leads_and_skips_query(monkeypatch):
    from phone_store_assistant.leads import SqliteLeadRepository

    def boom(self, *a, **k):
        raise AssertionError("leads must not be queried in public demo mode")

    monkeypatch.setattr(SqliteLeadRepository, "list_recent", boom)
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    at = _run(monkeypatch, FakeSession())
    assert not at.exception
    assert len(at.sidebar.expander) == 0
    assert any("private channel" in c.value for c in at.sidebar.caption)
    assert len(at.chat_input) == 1


def test_sidebar_shows_json_source_when_sheets_not_configured(monkeypatch):
    at = _run(monkeypatch, FakeSession())
    assert "Catalog source: `json`" in " ".join(m.value for m in at.sidebar.markdown)


def test_cooldown_store_is_shared_across_browser_sessions(monkeypatch):
    seen = []
    monkeypatch.setattr(chat, "create_chat_session",
                        lambda *a, **k: seen.append(k["cooldowns"]) or FakeSession())
    AppTest.from_file(str(APP), default_timeout=30).run()
    AppTest.from_file(str(APP), default_timeout=30).run()  # a second browser session
    assert len(seen) == 2 and seen[0] is seen[1]
