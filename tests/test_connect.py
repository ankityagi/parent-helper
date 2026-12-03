from fastapi.testclient import TestClient

from app.google_auth import check_state, make_state
from tests.conftest import ADMIN_KEY, FakeFamily


def test_connect_needs_the_admin_key(client: TestClient) -> None:
    assert client.get("/connect", follow_redirects=False).status_code == 403
    assert client.get("/connect?key=wrong", follow_redirects=False).status_code == 403


def test_connect_redirects_to_google_with_signed_state(client: TestClient) -> None:
    response = client.get(f"/connect?key={ADMIN_KEY}", follow_redirects=False)
    assert response.status_code == 307
    state = response.headers["location"].split("state=")[1]
    assert check_state(ADMIN_KEY, state)


def test_callback_rejects_forged_state(client: TestClient, family: FakeFamily) -> None:
    response = client.get("/oauth/callback?code=abc&state=1.2.3")
    assert response.status_code == 400
    assert family.codes == []


def test_callback_links_the_vault(client: TestClient, family: FakeFamily) -> None:
    state = make_state(ADMIN_KEY)
    response = client.get(f"/oauth/callback?code=abc&state={state}")
    assert response.status_code == 200
    assert family.codes == ["abc"]
    assert "folder123" in response.text
    assert "sheet123" in response.text


def test_state_expires_after_ten_minutes() -> None:
    state = make_state(ADMIN_KEY, now=1000)
    assert check_state(ADMIN_KEY, state, now=1000 + 599)
    assert not check_state(ADMIN_KEY, state, now=1000 + 601)
    assert not check_state("other-key", state, now=1001)
