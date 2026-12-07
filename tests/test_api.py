from agentflow.api import create_app
from agentflow.config import Settings
from fastapi.testclient import TestClient


def test_local_health_invalid_repo_and_cross_origin_requests(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, devin_bin="missing-devin"))
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["sequential"] and not health["devin"]["available"]
        assert client.get("/api/runs").json() == []
        assert client.get("/api/runs/absent").status_code == 404
        result = client.post("/api/runs", json={"ticket": "TEST-1", "repo_path": "/nonexistent"})
        assert result.status_code == 400
        result = client.post("/api/runs", headers={"Origin": "https://unrelated.example"}, json={})
        assert result.status_code == 403
