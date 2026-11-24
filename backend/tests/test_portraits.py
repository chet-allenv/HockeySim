from conftest import player_payload


def test_portrait_upload_keeps_attribution_and_serves_local_asset(client):
    player = client.post("/api/v1/players", json=player_payload("Portrait Test")).json()
    # Valid 1x1 PNG fixture; no external artwork is downloaded.
    import base64
    content = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zl1sAAAAASUVORK5CYII=")
    response = client.post(f"/api/v1/players/{player['id']}/portrait?source=Original%20test%20fixture&license=Test%20permission", content=content, headers={"Content-Type": "image/png"})
    assert response.status_code == 200, response.text
    assert response.json()["portrait_license"] == "Test permission"
    assert client.get(response.json()["portrait_path"]).content == content


def test_portrait_rejects_markup_oversize_and_missing_attribution(client):
    player = client.post("/api/v1/players", json=player_payload("Invalid Portrait")).json()
    path = f"/api/v1/players/{player['id']}/portrait"
    assert client.post(path + "?source=Test&license=Test", content=b"<svg/>", headers={"Content-Type": "image/svg+xml"}).status_code == 415
    assert client.post(path + "?source=Test&license=Test", content=b"not a png", headers={"Content-Type": "image/png"}).status_code == 422
    assert client.post(path, content=b"not a png", headers={"Content-Type": "image/png"}).status_code == 422
    assert client.post(path + "?source=Test&license=Test", content=b"x" * (5 * 1024 * 1024 + 1), headers={"Content-Type": "image/png"}).status_code == 413
