from tests.legacy05 import app
from fastapi.testclient import TestClient
from app.security.passwords import make_password_record
from app.practice06.tokens import issue_access_token, read_access_token, BadToken
from app.practice06.config import SecuritySettings
import secrets, pytest


def test_real_report_filters():
    client = TestClient(app)
    url = "/api/v1/lab/crypto/asymmetric-benchmark-results"
    for n, count in [(64, 4), (1024, 6), (65536, 6), (1048576, 6)]:
        result = client.get(url, params={"payload_bytes": n}).json()
        assert len(result["results"]) == count and all(
            x["payload_bytes"] == n for x in result["results"]
        )
        assert len(result["checks"]) == 22 and all(
            x["passed"] for x in result["checks"]
        )
    assert client.get(url + "?payload_bytes=65").status_code == 422
    assert client.get("/api/v1/lab/crypto/hash-benchmark-results").status_code == 200


def test_distinct_salts():
    value = secrets.token_hex(20)
    a, s = make_password_record(value)
    b, t = make_password_record(value)
    assert a != b and s != t


def test_key_isolation():
    token = issue_access_token(1, SecuritySettings(secrets.token_bytes(32)))
    with pytest.raises(BadToken):
        read_access_token(token, SecuritySettings(secrets.token_bytes(32)))
