from uuid import uuid4

from tests.conftest import credentials, signin


def test_dashboard_boundaries(client):
    get = client.get
    prefix = "/v1/dashboard/"
    assert get(prefix + "orders/1001").json()["available"] == "79.99"
    assert get(prefix + "orders/1011").status_code == 404
    assert get(prefix + "orders?search=Headphones").json()["total"] >= 1
    assert get(prefix + "analytics").status_code == 403
    assert get(prefix + "activity").status_code == 403
    assert len(get(prefix + "tools").json()["tools"]) == 20
    assert all(d["access"] == "public" for d in get(prefix + "library").json()["docs"])
    r = client.post("/chat", json={"message": "Where is order 1001?"}).json()
    path = prefix + "threads/" + r["session_id"]
    assert get(path).json()[-1]["steps"]
    assert get(prefix + "threads").json()[0]["id"] == r["session_id"]
    signin(client, "foreign")
    assert get(path).status_code == 404 and get(prefix + "threads").json() == []
    assert get(prefix + "orders/1001").status_code == 404
    signin(client, "support")
    assert get(prefix + "analytics").status_code == 403
    assert get(prefix + "tools").status_code == 403
    assert get(prefix + "inbox").status_code == 200
    signin(client, "manager")
    assert get(prefix + "analytics").json()["tickets"] > 0
    assert get(prefix + "activity").json()[0]["id"] == r["workflow_id"]
    assert "message" not in get(prefix + "activity").text
    signin(client, "administrator")
    for endpoint in ["activity", "analytics", "orders", "library", "inbox", "tools"]:
        assert get(prefix + endpoint).status_code == 403


def test_browser_csrf_and_rotation(client, monkeypatch):
    origin = "http://127.0.0.1:5173"
    monkeypatch.setenv("RESOLVE_BROWSER_ORIGIN", origin)
    slot = uuid4().hex
    headers = {"X-Resolve-Tab": slot, "Origin": origin}
    url = "/v1/browser/"
    assert (
        client.post(
            url + "login",
            headers={**headers, "Origin": "http://invalid.test"},
            json=credentials("customer"),
        ).status_code
        == 403
    )
    response = client.post(url + "login", headers=headers, json=credentials("customer"))
    assert response.status_code == 200 and "refresh_token" not in response.json()
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "samesite=strict" in cookie.lower()
    headers["Cookie"] = cookie.split(";")[0]
    assert (
        client.post(
            url + "refresh", headers={**headers, "Sec-Fetch-Site": "cross-site"}
        ).status_code
        == 403
    )
    assert (
        client.post(url + "refresh", headers={**headers, "X-Resolve-Tab": uuid4().hex}).status_code
        == 401
    )
    rotated = client.post(url + "refresh", headers=headers)
    assert rotated.status_code == 200 and rotated.headers["set-cookie"] != cookie
    assert client.post(url + "refresh", headers=headers).status_code == 401


def test_tenant_inference_visibility(client):
    url = "/v1/dashboard/inference"
    assert client.get(url).status_code == 403
    client.post("/chat", json={"message": "Track 1002"}).raise_for_status()
    signin(client, "foreign")
    client.post("/chat", json={"message": "Return policy"}).raise_for_status()
    signin(client, "manager")
    metrics = client.get(url).json()
    assert metrics["workflows"] == 1 and metrics["modes"] == {"offline": 1}
    assert metrics["tools"] == {"track": 1} and metrics["requests"] == 0
    assert metrics["tokens"] is metrics["usd"] is None
    data = client.get("/v1/dashboard/activity").json()
    assert len(data) == 1 and "1002" not in str(data[0]["inference"]["tools"])
    assert "Track 1002" not in str(data)
    signin(client, "administrator")
    assert client.get(url).status_code == 403
