import pytest

API = "/api/v1"


def inv(**kw):
    base = {
        "agent_version": "0.5.0",
        "hostname": "TYC-LT-0042",
        "os": {"family": "windows", "name": "Microsoft Windows 11 Pro", "version": "10.0.22631"},
        "hardware": {
            "manufacturer": "LENOVO",
            "model": "21HD",
            "serial": "PF3ABCDE",
            "chassis": "laptop",
            "cpu": "Intel Core i7",
            "cores": 12,
            "memory_mb": 16384,
            "disks": [{"mount": "C:", "size_gb": 511, "free_gb": 200}],
        },
        "network": [{"name": "Wi-Fi", "mac": "aa:bb:cc:dd:ee:ff", "ipv4": ["10.0.0.5"]}],
        "last_user": "bea",
        "software": [
            {"name": "Microsoft 365 Apps for business", "version": "16.0", "publisher": "Microsoft Corporation"},
            {"name": "Adobe Acrobat (64-bit)", "version": "24.4", "publisher": "Adobe"},
            {"name": "Google Chrome", "version": "131.0", "publisher": "Google LLC"},
            {"name": "Google Chrome", "version": "131.0", "publisher": "Google LLC"},
        ],
    }
    base.update(kw)
    return base


@pytest.fixture
def token(admin):
    r = admin.post(f"{API}/agent-tokens", json={"name": "Makati laptops", "max_uses": 2})
    assert r.status_code == 201, r.text
    return r.json()


def _enrol(anon, token, **kw):
    return anon.post(f"{API}/agent/enrol", json={"token": token["token"], "inventory": inv(**kw)})


def test_enrol_creates_device_and_software(admin, anon, token):
    r = _enrol(anon, token)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["agent_key"].startswith("bka_") and body["report_every_seconds"] == 86400
    item = admin.get(f"{API}/items/{body['item_id']}").json()
    assert item["ci_type"] == "laptop" and item["serial"] == "PF3ABCDE" and item["hostname"] == "TYC-LT-0042"
    sw = admin.get(f"{API}/items/{body['item_id']}/software").json()
    assert [s["name"] for s in sw] == ["Adobe Acrobat (64-bit)", "Google Chrome", "Microsoft 365 Apps for business"]
    # the token is shown once and never listed again
    listed = admin.get(f"{API}/agent-tokens").json()[0]
    assert "token" not in listed and listed["uses"] == 1


def test_enrol_matches_existing_record_by_serial(admin, anon, token):
    existing = admin.post(f"{API}/items", json={"ci_type": "laptop", "tag": "TYC-LT-0042", "serial": "pf3abcde"}).json()
    body = _enrol(anon, token, hostname="BEA-LAPTOP").json()
    assert body["item_id"] == existing["id"]
    # junk firmware serials don't match anything
    junk = _enrol(
        anon, token, hostname="NEW-PC", hardware={"serial": "To be filled by O.E.M.", "chassis": "desktop"}
    ).json()
    assert junk["item_id"] != existing["id"]
    assert admin.get(f"{API}/items/{junk['item_id']}").json()["serial"] is None


def test_token_limits(anon, admin, token):
    assert _enrol(anon, token).status_code == 201
    assert _enrol(anon, token, hostname="B", hardware={"serial": "SERIAL-2"}).status_code == 201
    r = _enrol(anon, token, hostname="C", hardware={"serial": "SERIAL-3"})
    assert r.status_code == 401  # max uses reached
    t2 = admin.post(f"{API}/agent-tokens", json={"name": "Spare"}).json()
    admin.delete(f"{API}/agent-tokens/{t2['id']}")
    assert anon.post(f"{API}/agent/enrol", json={"token": t2["token"], "inventory": inv()}).status_code == 401


def test_report_updates_and_removes_software(admin, anon, token, db):
    body = _enrol(anon, token).json()
    hdr = {"authorization": f"Bearer {body['agent_key']}"}
    # reports closer than a minute apart are refused
    assert anon.post(f"{API}/agent/report", json=inv(), headers=hdr).status_code == 429
    from sqlalchemy import update

    from backroom.models import Agent
    from backroom.services import desk

    db.execute(update(Agent).values(last_report_at=desk.now().replace(year=2025)))
    db.commit()
    newer = inv(software=[{"name": "Google Chrome", "version": "132.0"}], last_user="paolo")
    r = anon.post(f"{API}/agent/report", json=newer, headers=hdr)
    assert r.status_code == 200, r.text
    sw = admin.get(f"{API}/items/{body['item_id']}/software").json()
    assert [(s["name"], s["version"]) for s in sw] == [("Google Chrome", "132.0")]
    item = admin.get(f"{API}/items/{body['item_id']}").json()
    assert item["facts"]["last_user"] == "paolo" and item["last_seen_at"]
    assert anon.post(f"{API}/agent/report", json=inv(), headers={"authorization": "Bearer bka_nope"}).status_code == 401
    agents = admin.get(f"{API}/agents").json()["items"]
    admin.delete(f"{API}/agents/{agents[0]['id']}")
    db.execute(update(Agent).values(last_report_at=desk.now().replace(year=2025)))
    db.commit()
    assert anon.post(f"{API}/agent/report", json=inv(), headers=hdr).status_code == 401


def test_bad_payloads(anon, token):
    r = anon.post(f"{API}/agent/enrol", json={"token": token["token"], "inventory": inv(os={"family": "beos"})})
    assert r.status_code == 422
    r = anon.post(f"{API}/agent/enrol", json={"token": token["token"], "inventory": inv(hostname="")})
    assert r.status_code == 422


def test_software_and_compliance(admin, anon, token):
    prod = admin.post(
        f"{API}/products", json={"publisher": "Adobe", "name": "Acrobat Pro", "match_pattern": "adobe acrobat"}
    ).json()
    admin.post(f"{API}/products", json={"publisher": "Google", "name": "Chrome", "match_pattern": "google chrome"})
    admin.post(
        f"{API}/licences",
        json={
            "product_id": prod["id"],
            "name": "Acrobat",
            "licence_type": "per_user",
            "billing": "annual",
            "seats_total": 1,
            "cost": "100",
        },
    )
    _enrol(anon, token)
    _enrol(anon, token, hostname="PC-2", hardware={"serial": "SERIAL-2"})
    rows = {r["product"]: r for r in admin.get(f"{API}/reports/compliance").json()}
    assert (
        rows["Acrobat Pro"]["installed_on"] == 2
        and rows["Acrobat Pro"]["state"] == "over"
        and rows["Acrobat Pro"]["gap"] == 1
    )
    assert rows["Chrome"]["state"] == "unlicensed"
    sw = admin.get(f"{API}/software", params={"q": "acrobat"}).json()
    assert sw["items"][0]["devices"] == 2 and sw["items"][0]["product"] == "Adobe Acrobat Pro"
    devs = admin.get(f"{API}/software/devices", params={"name": "adobe acrobat (64-bit)"}).json()
    assert len(devs) == 2
    s = admin.get(f"{API}/agents/summary").json()
    assert s["agents"] == 2 and s["by_os"] == {"windows": 2}


def test_checksums_download(anon, tmp_path, monkeypatch):
    from backroom.config import get_settings

    (tmp_path / "backroom-agent-SHA256SUMS").write_text("abc  backroom-agent-linux-amd64\n")
    (tmp_path / "secrets.txt").write_text("no")
    monkeypatch.setattr(get_settings(), "agent_dir", str(tmp_path))
    assert anon.get(f"{API}/agent/downloads/backroom-agent-SHA256SUMS").status_code == 200
    assert anon.get(f"{API}/agent/downloads/secrets.txt").status_code == 404
