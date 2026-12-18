"""HTTP layer. Needs fastapi + httpx (installed in CI; skipped where they are not)."""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from src import app as server  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(server.app) as c:
        yield c


def test_health(client):
    assert client.get("/api/health").json()["ok"] is True


def test_agents_doctor_config_projects(client):
    assert set(client.get("/api/agents").json()) == {"claude", "codex"}
    assert "tools" in client.get("/api/doctor").json()
    assert client.get("/api/config").json()["builders"] == 2
    assert isinstance(client.get("/api/projects").json(), list)


def test_create_requires_reference_and_valid_agent(client):
    assert client.post("/api/projects", data={"brief": "x"}).status_code == 400
    assert client.post("/api/projects", data={"url": "https://example.com/v", "agent": "gpt"}).status_code == 400


def test_unknown_project_404_and_path_traversal(client):
    assert client.get("/api/projects/nope").status_code == 404
    assert client.get("/files/..%2f..%2fetc/passwd").status_code == 404


def test_project_lifecycle_endpoints(client, monkeypatch):
    from src import jobs
    monkeypatch.setattr(jobs, "start", lambda i: _noop())   # no agents in the test
    r = client.post("/api/projects", data={"url": "https://example.com/v.mp4", "brief": "A short film", "quality": "fast"})
    assert r.status_code == 200
    pid = r.json()["id"]
    snap = client.get(f"/api/projects/{pid}").json()
    assert snap["job"]["id"] == pid and snap["quality"] == "fast"
    (jobs.dir_of(pid) / "x.txt").write_text("hello")
    assert client.get(f"/files/{pid}/x.txt").text == "hello"
    assert client.get(f"/files/{pid}/%2e%2e/%2e%2e/x.txt").status_code == 404   # encoded dots: not normalised away by the client
    assert client.get(f"/files/{pid}/..%2f..%2fjob.json").status_code == 404
    assert client.post(f"/api/projects/{pid}/quality", json={"quality": "zzz"}).status_code == 400
    assert client.post(f"/api/projects/{pid}/message", json={"text": ""}).status_code == 400
    assert client.post(f"/api/projects/{pid}/cancel").json()["ok"] is True


async def _noop():
    return None
