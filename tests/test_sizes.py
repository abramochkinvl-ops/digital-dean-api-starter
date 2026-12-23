from fastapi.testclient import TestClient
from app.main import app
def test_validated_size():
    c=TestClient(app)
    path="/api/v1/lab/crypto/asymmetric-benchmark-results"
    assert len(c.get(path+"?payload_bytes=64").json()["results"])==4
    assert c.get(path+"?payload_bytes=65").status_code==422
