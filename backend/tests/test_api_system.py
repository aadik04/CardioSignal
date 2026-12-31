import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app


def test_health_and_catalogue(client):
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    catalogue = client.get("/api/catalogue").json()
    identifiers = {item["id"] for item in catalogue["algorithms"]}
    assert identifiers >= {"identity", "butterworth", "iir", "fir", "notch", "wavelet", "lms",
                           "nlms", "rls"}
    assert {item["id"] for item in catalogue["noise_models"]} == {
        "baseline_wander", "powerline", "emg", "electrode_motion", "gaussian", "recorded"}
    for item in catalogue["algorithms"] + catalogue["noise_models"]:
        documentation = item["documentation"]
        assert all(documentation[key] for key in ("principle", "formula", "inputs",
                                                  "implementation"))


def test_project_revisions(client):
    first = client.get("/api/project").json()
    assert first["revision"] == 1
    text = {k: first[k] for k in ("name", "description", "research_question", "hypothesis",
                                  "notes")}
    assert client.put("/api/project", json=text).json()["revision"] == 1  # nothing changed
    changed = client.put("/api/project", json=text | {"hypothesis": "New"}).json()
    assert (changed["revision"], changed["hypothesis"]) == (2, "New")
    assert client.get("/api/project/history").json()[1]["hypothesis"] == first["hypothesis"]
    assert client.put("/api/project", json=text | {"research_question": ""}).status_code == 422


def test_documentation(client):
    assert client.get("/api/documentation").json() == [{"slug": "guide", "title": "The guide"}]
    assert client.get("/api/documentation/guide").json()["content"].startswith("# The guide")
    for slug in ("missing", "..%2f..%2fetc%2fpasswd", "guide.md"):
        assert client.get(f"/api/documentation/{slug}").status_code == 404


@pytest.mark.parametrize("origin", ["https://evil.example", "null"])
def test_other_sites_cannot_change_data(client, origin):
    response = client.post("/api/recordings/synthetic", json={}, headers={"origin": origin})
    assert response.status_code == 403
    assert client.get("/api/recordings").json() == []


def test_foreign_host_names_are_refused(client):
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400


def test_own_interface_is_accepted(client):
    response = client.post("/api/recordings/synthetic", json={"parameters": {"duration_s": 5}},
                           headers={"origin": "http://localhost:5183"})
    assert response.status_code == 201


def test_the_built_interface_is_served_next_to_the_api(settings):
    settings.interface.mkdir(parents=True)
    (settings.interface / "index.html").write_text("<title>CardioSignal</title>")
    (settings.interface / "app.js").write_text("1")
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        assert "CardioSignal" in client.get("/").text
        assert "CardioSignal" in client.get("/results/exp_1").text  # an address of the interface
        assert client.get("/app.js").text == "1"
        assert client.get("/missing.js").status_code == 404
        assert client.get("/api/unknown").status_code == 404
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/..%2f..%2fhome/experiments/cardiosignal.sqlite3").status_code == 404
