"""API tests for /set, /get, /delete, /stats."""


def test_set_key(client):
    resp = client.post("/set", json={"key": "user:1", "value": "Asif"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["key"] == "user:1"
    assert body["value"] == "Asif"


def test_get_existing_key(client):
    client.post("/set", json={"key": "user:1", "value": "Asif"})
    resp = client.get("/get/user:1")
    assert resp.status_code == 200
    assert resp.json() == {"key": "user:1", "value": "Asif"}


def test_get_missing_key_returns_404(client):
    resp = client.get("/get/does-not-exist")
    assert resp.status_code == 404


def test_get_expired_key_returns_404(client):
    client.post("/set", json={"key": "temp", "value": "x", "ttl_seconds": 0.1})
    import time

    time.sleep(0.2)
    resp = client.get("/get/temp")
    assert resp.status_code == 404


def test_delete_existing_key(client):
    client.post("/set", json={"key": "a", "value": "1"})
    resp = client.delete("/delete/a")
    assert resp.status_code == 200
    assert resp.json() == {"key": "a", "deleted": True}


def test_delete_missing_key(client):
    resp = client.delete("/delete/nope")
    assert resp.status_code == 200
    assert resp.json() == {"key": "nope", "deleted": False}


def test_stats(client):
    client.post("/set", json={"key": "a", "value": "1"})
    client.get("/get/a")  # hit
    client.get("/get/missing")  # miss

    resp = client.get("/stats")
    assert resp.status_code == 200
    body = resp.json()
    assert body["size"] == 1
    assert body["hits"] >= 1
    assert body["misses"] >= 1
    assert 0 <= body["hit_rate"] <= 1


def test_set_empty_key_is_rejected(client):
    resp = client.post("/set", json={"key": "", "value": "x"})
    assert resp.status_code in (400, 422)


def test_set_negative_ttl_is_rejected(client):
    resp = client.post("/set", json={"key": "a", "value": "x", "ttl_seconds": -5})
    assert resp.status_code in (400, 422)


def test_set_missing_required_field_is_rejected(client):
    resp = client.post("/set", json={"value": "no key"})
    assert resp.status_code == 422
