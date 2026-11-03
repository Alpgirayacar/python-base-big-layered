import pytest
from alembic import command
from alembic.config import Config

from tests.dbsupport import BACKEND_DIR
from tests.integration.conftest import Api

pytestmark = pytest.mark.integration


def test_schema_matches_the_models(database_url: str) -> None:
    command.check(Config(str(BACKEND_DIR / "alembic.ini")))


def test_dev_login_then_me(api: Api) -> None:
    me = api.client.get("/api/v1/auth/me", headers=api.headers_for())
    assert me.status_code == 200
    assert me.json()["role"] == "superadmin"


def test_anonymous_and_site_callers_are_kept_out(api: Api) -> None:
    assert api.client.get("/api/v1/articles").status_code == 401
    assert api.client.get("/api/v1/articles", headers=api.site).status_code == 200
    assert (
        api.client.post("/api/v1/articles", json={"title": "x"}, headers=api.site).status_code
        == 403
    )
    bad_key = {"X-Api-Key": "x" * 48}
    assert api.client.get("/api/v1/articles", headers=bad_key).status_code == 401


def test_roles_are_checked_by_the_backend(api: Api) -> None:
    editor = api.headers_for("editor")
    assert (
        api.client.post("/api/v1/tags", json={"name": "Faith"}, headers=editor).status_code == 201
    )
    assert api.client.get("/api/v1/users", headers=editor).status_code == 403
    assert api.client.get("/api/v1/contact-messages", headers=editor).status_code == 403
    admin = api.headers_for("admin")
    assert api.client.get("/api/v1/contact-messages", headers=admin).status_code == 200
    assert api.client.get("/api/v1/users", headers=admin).status_code == 403


def test_google_sign_in_needs_a_listed_active_user(api: Api) -> None:
    response = api.client.post(
        "/api/v1/auth/google", json={"id_token": "google:nobody@example.com"}
    )
    assert response.status_code == 403
    assert response.json()["code"] == "user_not_allowed"
    response = api.client.post("/api/v1/auth/google", json={"id_token": "garbage-token-123456789"})
    assert response.status_code == 401


def _pair(api: Api) -> dict[str, str]:
    response = api.client.post("/api/v1/auth/dev-login", json={})
    assert response.status_code == 200
    return dict(response.json())


def test_refresh_rotates_and_a_reused_token_ends_the_session(api: Api) -> None:
    first = _pair(api)
    second = api.client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert second.status_code == 200
    new = second.json()
    assert new["refresh_token"] != first["refresh_token"]

    reused = api.client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert reused.json()["code"] == "refresh_reused"
    # The whole session is over: the new refresh token and the access tokens stop working.
    again = api.client.post("/api/v1/auth/refresh", json={"refresh_token": new["refresh_token"]})
    assert again.status_code == 401
    me = api.client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {new['access_token']}"}
    )
    assert me.status_code == 401


def test_logout_ends_the_session(api: Api) -> None:
    pair = _pair(api)
    bearer = {"Authorization": f"Bearer {pair['access_token']}"}
    assert (
        api.client.post(
            "/api/v1/auth/logout", json={"refresh_token": pair["refresh_token"]}
        ).status_code
        == 204
    )
    assert api.client.get("/api/v1/auth/me", headers=bearer).status_code == 401


def test_deactivating_a_user_signs_them_out(api: Api) -> None:
    editor = api.headers_for("editor", "ed@example.com")
    superadmin = api.headers_for()
    users = api.client.get("/api/v1/users", headers=superadmin).json()
    editor_id = next(u["id"] for u in users if u["email"] == "ed@example.com")
    api.client.patch(f"/api/v1/users/{editor_id}", json={"is_active": False}, headers=superadmin)
    assert api.client.get("/api/v1/auth/me", headers=editor).status_code == 401


def test_the_last_superadmin_cannot_be_removed_or_demoted(api: Api) -> None:
    superadmin = api.headers_for()
    me = api.client.get("/api/v1/auth/me", headers=superadmin).json()
    response = api.client.patch(
        f"/api/v1/users/{me['id']}", json={"role": "editor"}, headers=superadmin
    )
    assert response.json()["code"] == "cannot_change_own_role"
    other = api.headers_for("superadmin", "boss@example.com")
    response = api.client.delete(f"/api/v1/users/{me['id']}", headers=other)
    assert response.status_code == 204
    users = api.client.get("/api/v1/users", headers=other).json()
    boss_id = users[0]["id"]
    # boss is now the only super admin: nobody can take that away (not even another session).
    response = api.client.patch(
        f"/api/v1/users/{boss_id}", json={"is_active": False}, headers=other
    )
    assert response.status_code == 422


def test_writes_of_panel_users_are_audited(api: Api) -> None:
    superadmin = api.headers_for()
    api.client.post("/api/v1/tags", json={"name": "Hope"}, headers=superadmin)
    log = api.client.get("/api/v1/audit-log", headers=superadmin).json()
    assert any(e["path"] == "/api/v1/tags" and e["status"] == 201 for e in log)
