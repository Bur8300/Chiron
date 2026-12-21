"""The CORS rules for the mobile applications (access and privacy design, section 5)."""

from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import add_cors

CONTRACT = yaml.safe_load(
    (Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
)
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}
METHODS = sorted({m for item in CONTRACT["paths"].values() for m in item if m in HTTP_METHODS})
ORIGIN = "https://localhost"


@pytest.mark.parametrize("method", METHODS)
def test_the_mobile_app_can_send_every_method_of_the_contract(monkeypatch, method: str) -> None:
    monkeypatch.setenv("CORS_ORIGINS", ORIGIN)
    api = FastAPI()
    add_cors(api)

    response = TestClient(api).options(
        "/api/v1/me",
        headers={"Origin": ORIGIN, "Access-Control-Request-Method": method.upper()},
    )

    assert response.status_code == 200, response.text
    assert response.headers["access-control-allow-origin"] == ORIGIN
