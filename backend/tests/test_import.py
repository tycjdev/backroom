# ruff: noqa: E501
SNIPE = """Asset Tag,Name,Serial,Model,Category,Manufacturer,Status,Location,Checked Out To,Purchase Date,Purchase Cost,Warranty,Supplier,Notes
TYC-0001,,PF1X2Y3Z,Latitude 7450,Laptops,Dell,Deployed,Makati HQ,bea@acme.test,2025-02-10,"₱72,500.00",36,PC Express,
TYC-0002,Spare laptop,PF9Q8R7,Latitude 7450,Laptops,Dell,Ready to Deploy,Makati HQ,,2025-02-10,72500,36,PC Express,Shelf B
SRV-0001,ERP-DB-01,J8K7L6,PowerEdge R760,Servers,Dell,Pending,Laguna Plant DC,,2024-11-01,980000,60,,
"""


def _upload(c, text, commit=False):
    return c.post(
        "/api/v1/imports/items",
        files={"file": ("snipe.csv", text.encode(), "text/csv")},
        data={"commit": "true" if commit else "false"},
    )


def test_snipeit_dry_run_then_commit(admin):
    admin.post("/api/v1/users", json={"email": "bea@acme.test", "name": "Bea"})
    r = _upload(admin, SNIPE).json()
    assert r["committed"] is False and r["errors"] == []
    assert r["create"] == 3 and r["update"] == 0
    assert set(r["new_lookups"]["models"]) == {"Dell Latitude 7450", "Dell PowerEdge R760"}
    assert admin.get("/api/v1/items").json()["total"] == 0  # dry run changed nothing
    assert admin.get("/api/v1/models").json() == []

    r = _upload(admin, SNIPE, commit=True)
    assert r.status_code == 200, r.text
    items = {i["tag"]: i for i in admin.get("/api/v1/items", params={"limit": 10}).json()["items"]}
    hal1 = items["TYC-0001"]
    assert (
        hal1["name"] == "Dell Latitude 7450"
        and hal1["status"] == "in_use"
        and hal1["owner"]["email"] == "bea@acme.test"
    )
    assert hal1["purchase_cost"] == "72500.00" and hal1["warranty_end"] == "2028-02-10"
    assert items["TYC-0002"]["status"] == "in_stock" and items["TYC-0002"]["description"] == "Shelf B"
    assert items["SRV-0001"]["ci_type"] == "server" and items["SRV-0001"]["location"]["name"] == "Laguna Plant DC"
    assert items["SRV-0001"]["refresh_due"] == "2029-11-01"  # servers default to 60 months

    # re-importing updates instead of duplicating
    r = _upload(admin, SNIPE.replace("Shelf B", "Shelf C")).json()
    assert r["update"] == 3 and r["create"] == 0


def test_bad_rows_block_the_commit(admin):
    bad = "tag,type,purchase date,purchase cost\nA-1,laptop,2025-13-45,100\nA-2,toaster,,\nA-1,laptop,,\n"
    r = _upload(admin, bad).json()
    msgs = [e["message"] for e in r["errors"]]
    assert len(msgs) == 3
    assert "isn't a date" in msgs[0] and "toaster" in msgs[1] and "twice" in msgs[2]
    r = _upload(admin, bad, commit=True)
    assert r.status_code == 422
    assert admin.get("/api/v1/items").json()["total"] == 0


def test_missing_key_columns(admin):
    r = _upload(admin, "colour,size\nred,big\n").json()
    assert r["errors"][0]["row"] == 1


def test_unknown_person_and_status_warn(admin):
    text = "tag,type,status,assigned to\nX-1,laptop,Shiny,Nobody Here\n"
    r = _upload(admin, text).json()
    assert r["errors"] == [] and len(r["warnings"]) == 2
