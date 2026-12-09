"""The public pages Google's sign-in screen links to."""

import pytest
from fastapi.testclient import TestClient

from app.main import Services, create_app
from tests.conftest import FakeFamily, FakeMessenger
from tests.test_echo import whatsapp_only_settings


@pytest.fixture
def client() -> TestClient:
    services = Services(
        settings=whatsapp_only_settings(), messenger=FakeMessenger(), family=FakeFamily(None)
    )
    return TestClient(create_app(services))


@pytest.mark.parametrize(
    ("path", "heading"),
    [("/", "Family Vault"), ("/privacy", "Privacy policy"), ("/terms", "Terms of service")],
)
def test_public_pages(client: TestClient, path: str, heading: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert f"<h1>{heading}</h1>" in response.text


def test_privacy_names_the_only_google_scope(client: TestClient) -> None:
    assert "drive.file" in client.get("/privacy").text
