import pytest
from fastapi.testclient import TestClient

from app import web
from app.main import app


@pytest.mark.skipif(not web.DIRECTORY.is_dir(), reason="página ausente nesta imagem")
def test_page_is_public_and_sends_security_headers():
    client = TestClient(app)
    response = client.get("/app/")
    assert response.status_code == 200 and "Assistente de roteiros" in response.text
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert client.get("/app/app.js").status_code == 200
    assert client.get("/app/../app/config.py").status_code == 404
