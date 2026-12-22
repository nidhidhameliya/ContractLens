from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.jwt import get_current_user
from app.main import app


@pytest.fixture
def client():
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(org_id="org-123")
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_chat_returns_groq_reply_and_context(client, monkeypatch):
    llm = MagicMock()
    llm.invoke.return_value = SimpleNamespace(content="Two contracts have pending approvals.")
    monkeypatch.setattr("app.chat.ChatGroq", lambda **kwargs: llm)
    monkeypatch.setattr("app.chat.settings.groq_api_key", "test-key")
    monkeypatch.setattr(
        "app.chat._build_contract_context",
        lambda db, user: ({"contracts": [{"vendor": "Acme"}]}, ["contracts", "decisions"]),
    )

    response = client.post("/chat", json={"message": "Which approvals are pending?"})

    assert response.status_code == 200
    assert response.json() == {
        "reply": "Two contracts have pending approvals.",
        "context_used": ["contracts", "decisions"],
    }


def test_chat_reports_missing_groq_key(client, monkeypatch):
    monkeypatch.setattr("app.chat.settings.groq_api_key", "")

    response = client.post("/chat", json={"message": "Summarize my contracts"})

    assert response.status_code == 503
    assert response.json()["detail"] == "Groq API key is not configured"


def test_chat_rejects_blank_message(client):
    response = client.post("/chat", json={"message": "   "})

    assert response.status_code == 422
    assert response.json()["detail"] == "Message must not be blank"
