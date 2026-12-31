import json

import numpy as np
import pytest
import wfdb

from research_engine.data import load_wfdb


def upload(client, content, name="ecg.csv", **data):
    return client.post("/api/recordings/csv", files={"file": (name, content)}, data=data)


def test_synthetic_recording(client, recording):
    assert recording["origin"] == "synthetic"
    assert recording["fs"] == 360
    assert recording["annotations"]["beats"] > 15
    again = client.post("/api/recordings/synthetic", json={"parameters": {"duration_s": 20}}).json()
    assert again["already_existed"]
    assert again["id"] == recording["id"]
    assert len(client.get("/api/recordings").json()) == 1


def test_csv_import_needs_a_sampling_frequency(client):
    content = b"lead II (mV)\n" + b"\n".join(b"%d" % (i % 7) for i in range(1000))
    refused = upload(client, content)
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "sampling_error"
    accepted = upload(client, content, fs="250")
    assert accepted.status_code == 201
    body = accepted.json()
    assert (body["fs"], body["duration_s"]) == (250, 4)
    assert body["channels"][0]["unit"] == "mV"
    assert body["origin"] == "measured"


def test_original_upload_is_kept_unchanged_and_read_only(client, settings):
    content = b"a\n" + b"\n".join(b"%d" % i for i in range(100))
    body = upload(client, content, fs="100").json()
    path = settings.home / body["sources"][0]["path"]
    assert path.read_bytes() == content
    assert path.stat().st_mode & 0o222 == 0


@pytest.mark.parametrize(
    "name", ["../../evil.csv", "..\\..\\evil.csv", "/etc/evil.csv", "a b;.csv"]
)
def test_upload_names_cannot_escape(client, settings, name):
    body = upload(client, b"a\n1\n2\n3\n", name=name, fs="100").json()
    path = (settings.home / body["sources"][0]["path"]).resolve()
    assert path.parent == (settings.raw / body["id"]).resolve()


def test_malformed_csv(client):
    response = upload(client, b"a\n1\nx\n3\n", fs="100")
    assert response.status_code == 422
    assert "not a number" in response.json()["error"]["message"]


def test_upload_limit(client, settings):
    object.__setattr__(settings, "max_upload_bytes", 10)
    assert "exceeds" in upload(client, b"1\n" * 100, fs="100").json()["error"]["message"]


def test_wfdb_upload(client, wfdb_files):
    files = [("files", (p.name, p.read_bytes())) for p in sorted(wfdb_files.iterdir())]
    response = client.post("/api/recordings/wfdb", files=files)
    assert response.status_code == 201
    [body] = response.json()
    assert body["name"] == "100"
    assert body["annotations"]["beats"] > 15
    assert len(body["sources"]) == 3


def test_wfdb_upload_without_signal_file(client, wfdb_files):
    header = wfdb_files / "100.hea"
    response = client.post("/api/recordings/wfdb", files=[("files", ("100.hea",
                                                                     header.read_bytes()))])
    assert response.status_code == 422
    assert "100.dat" in response.json()["error"]["message"]


def test_wfdb_folder(client, wfdb_files):
    before = {p.name: p.read_bytes() for p in wfdb_files.iterdir()}
    listing = client.post("/api/recordings/wfdb/browse", json={"directory": str(wfdb_files)})
    assert listing.json()["records"] == ["100"]
    body = client.post("/api/recordings/wfdb/import-path", json={
        "directory": str(wfdb_files), "record": "100", "dataset": "mitdb 1.0.0"}).json()
    assert body["dataset"] == "mitdb 1.0.0"
    assert all(len(source["sha256"]) == 64 for source in body["sources"])
    assert {p.name: p.read_bytes() for p in wfdb_files.iterdir()} == before


@pytest.mark.parametrize("directory", ["relative/path", "/does/not/exist"])
def test_bad_folder(client, directory):
    assert client.post("/api/recordings/wfdb/browse",
                       json={"directory": directory}).status_code == 422


def test_signal_view(client, recording):
    url = f"/api/recordings/{recording['id']}/signal"
    overview = client.get(url, params={"max_points": 500}).json()
    assert overview["decimated"]
    assert len(overview["t"]) <= 500
    assert max(overview["y"]) == pytest.approx(recording["channels"][0]["maximum"], rel=1e-6)
    detail = client.get(url, params={"start_s": 2, "end_s": 3}).json()
    assert not detail["decimated"]
    assert len(detail["t"]) == 360
    assert detail["t"][0] == 2
    assert client.get(url, params={"start_s": 5, "end_s": 99}).status_code == 422
    assert client.get(url, params={"channel": 4}).status_code == 422


def test_exported_segment_can_be_imported_again(client, recording):
    exported = client.get(f"/api/recordings/{recording['id']}/export",
                          params={"start_s": 2, "end_s": 6})
    assert "attachment" in exported.headers["content-disposition"]
    again = upload(client, exported.content).json()
    assert again["fs"] == 360
    assert again["n_samples"] == 4 * 360
    assert again["origin"] == "synthetic"
    assert again["channels"][0]["unit"] == "mV"
    first = client.get(f"/api/recordings/{recording['id']}/signal",
                       params={"start_s": 2, "end_s": 6}).json()
    second = client.get(f"/api/recordings/{again['id']}/signal").json()
    assert second["y"] == first["y"]


def test_missing_samples_survive_the_round_trip(client):
    body = upload(client, b"a\n1\n\"\"\n3\n4\n" + b"5\n" * 300, fs="100").json()
    assert body["channels"][0]["missing_samples"] == 1
    signal = client.get(f"/api/recordings/{body['id']}/signal").json()
    assert signal["y"][1] is None


def test_tampered_data_are_detected(client, recording, settings):
    from backend.app.errors import ConflictError

    path = settings.processed / f"{recording['id']}.npz"
    with np.load(path) as data:
        content = dict(data)
    content["signals"] = content["signals"] * 1.0001
    np.savez_compressed(path, **content)
    service = client.app.state.services.recordings
    service._cache.clear()
    with pytest.raises(ConflictError, match="checksum"):
        service.get(recording["id"])


def test_metadata_file(client, recording, settings):
    stored = json.loads((settings.metadata / f"{recording['id']}.json").read_text())
    assert stored["digest"] == recording["digest"]


def test_deletion(client, recording, run):
    other = client.post("/api/recordings/synthetic",
                        json={"parameters": {"duration_s": 10}}).json()
    assert client.delete(f"/api/recordings/{other['id']}").status_code == 204
    assert client.get(f"/api/recordings/{other['id']}").status_code == 404
    run(recording["id"], seeds=[1])
    refused = client.delete(f"/api/recordings/{recording['id']}")
    assert refused.status_code == 409
    assert "reproducible" in refused.json()["error"]["message"]


def test_a_corrected_import_does_not_return_the_wrong_recording(client):
    """Equal samples with another unit, channel name or sampling remark are another recording."""
    rows = b"\n".join(b"%d" % (i % 7) for i in range(1000))
    first = upload(client, b"II (V)\n" + rows, fs="250").json()
    corrected = upload(client, b"II (mV)\n" + rows, fs="250").json()
    assert not corrected["already_existed"]
    assert corrected["channels"][0]["unit"] == "mV"
    renamed = upload(client, b"V5 (mV)\n" + rows, fs="250").json()
    assert renamed["channels"][0]["name"] == "V5"
    assert len({item["id"] for item in (first, corrected, renamed)}) == 3
    again = upload(client, b"II (mV)\n" + rows, fs="250").json()
    assert again["already_existed"]
    assert again["id"] == corrected["id"]


def test_changed_annotations_make_another_recording(client, wfdb_files):
    def send():
        files = [("files", (path.name, path.read_bytes())) for path in wfdb_files.iterdir()]
        return client.post("/api/recordings/wfdb", files=files).json()[0]

    first = send()
    assert send()["id"] == first["id"]
    beats = load_wfdb(wfdb_files, "100").beat_samples()
    wfdb.wrann("100", "atr", beats + 1, symbol=["N"] * beats.size, write_dir=str(wfdb_files))
    assert send()["id"] != first["id"]
