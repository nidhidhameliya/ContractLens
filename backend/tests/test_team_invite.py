import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import bcrypt
import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.jwt import get_current_user
from app.main import app
from app.users.user import UserRole


@pytest.fixture
def invite_client():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    db.refresh.side_effect = lambda user: setattr(user, "id", uuid.uuid4())
    admin = SimpleNamespace(
        role=UserRole.admin,
        org_id=uuid.uuid4(),
        email="admin@example.com",
    )
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: admin

    yield TestClient(app), db
    app.dependency_overrides.clear()


def test_invite_hashes_temporary_password_with_bcrypt(invite_client):
    client, db = invite_client
    response = client.post(
        "/team/invite",
        json={"email": "member@example.com", "role": "user"},
    )
    assert response.status_code == 200
    result = response.json()
    new_user = db.add.call_args.args[0]
    assert len(result["temp_password"].encode()) <= 72
    assert bcrypt.checkpw(result["temp_password"].encode(), new_user.password_hash.encode())
