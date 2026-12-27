"""Sites : imprimantes et stock dans plusieurs pays, dans une seule installation."""
import io
import json
import sqlite3
import zipfile

import pytest
from conftest import make_filament

from app.db import SCHEMA_VERSION, connect

pytestmark = pytest.mark.skipif(SCHEMA_VERSION < 20, reason="sites : bêta seulement")


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def spool(client, f, location="STOCK", **more):
    return ok(client.post("/api/spools", json={"filament_id": f["id"], "purchase_date": "2026-01-01", "location": location, **more}))["id"]


def where(client, sid):
    return ok(client.get(f"/api/spools/{sid}"))["location"]


@pytest.fixture
def two(client):
    """Suisse (existant) et France, avec une imprimante sans AMS en France. { main, fr, stock, place, printer }"""
    fr = ok(client.post("/api/sites", json={"name": "France", "current_name": "Suisse"}))
    main = next(s for s in ok(client.get("/api/sites")) if s["main"])
    p = ok(client.post("/api/printers", json={"name": "X1C France", "site_id": fr["id"]}))
    place = next(l["code"] for l in ok(client.get("/api/locations")) if l.get("printer_id") == p["id"])
    return {"main": main["id"], "fr": fr["id"], "stock": fr["stock"], "place": place, "printer": p["id"]}


def test_nothing_changes_without_sites(client):
    assert ok(client.get("/api/sites")) == []
    assert all("site_id" not in l for l in ok(client.get("/api/locations")))
    assert client.post("/api/sites", json={"name": "France"}).status_code == 400  # nom du site actuel manquant
    assert client.post("/api/sites", json={"name": "France", "current_name": "france"}).status_code == 409
    assert ok(client.get("/api/sites")) == []


def test_create_assign_and_delete(client, two):
    names = [(s["name"], s["stock"], s["main"]) for s in ok(client.get("/api/sites"))]
    assert names == [("Suisse", "STOCK", True), ("France", two["stock"], False)]
    sites = {l["code"]: l["site_id"] for l in ok(client.get("/api/locations"))}
    assert (sites["STOCK"], sites["AMS1-1"], sites[two["stock"]], sites[two["place"]], sites["COMMANDE"]) == \
        (two["main"], two["main"], two["fr"], two["fr"], None)
    assert next(l["label"] for l in ok(client.get("/api/locations")) if l["code"] == two["stock"]) == "Stock France"
    # l'emplacement par défaut d'un site se renomme, sans changer de site ni disparaître
    loc = int(two["stock"][4:])
    ok(client.put(f"/api/storage-locations/{loc}", json={"name": "Garage Lyon"}))
    assert client.put(f"/api/storage-locations/{loc}", json={"name": "Garage Lyon", "site_id": two["main"]}).status_code == 409
    assert client.delete(f"/api/storage-locations/{loc}").status_code == 409
    cave = ok(client.post("/api/storage-locations", json={"name": "Cave", "site_id": two["fr"]}))
    assert cave["site_id"] == two["fr"]
    assert ok(client.put(f"/api/storage-locations/{cave['id']}", json={"name": "Cave"}))["site_id"] == two["fr"]  # absent : inchangé
    assert client.post("/api/storage-locations", json={"name": "Z", "site_id": 99}).status_code == 400
    assert client.post("/api/sites", json={"name": "france"}).status_code == 409
    assert client.delete(f"/api/sites/{two['main']}").status_code == 409
    # supprimer : rien d'autre ne disparaît, et le premier site, seul, s'efface aussi
    sid = spool(client, make_filament(client), two["place"])
    ok(client.delete(f"/api/sites/{two['fr']}"))
    assert ok(client.get("/api/sites")) == []
    assert where(client, sid) == two["place"]
    assert {"Garage Lyon", "Cave"} <= {l["label"] for l in ok(client.get("/api/locations"))}


def test_replaced_spool_stays_in_its_country(client, two):
    f = make_filament(client)
    old, new = spool(client, f, two["place"]), spool(client, f, two["stock"])
    ok(client.put(f"/api/spools/{new}/location", json={"location": two["place"]}))
    assert where(client, old) == two["stock"]
    a, b = spool(client, f, "AMS1-1"), spool(client, f)
    ok(client.put(f"/api/spools/{b}/location", json={"location": "AMS1-1"}))
    assert where(client, a) == "STOCK"
    assert ok(client.post(f"/api/spools/{new}/duplicate"))["location"] == two["stock"]


def test_finished_or_sold_by_mistake_comes_back_to_its_country(client, two):
    f = make_filament(client)
    sid = spool(client, f, two["place"])
    ok(client.post(f"/api/spools/{sid}/finish", json={}))
    assert where(client, sid) == "STOCK"
    assert [s["id"] for s in ok(client.get(f"/api/spools?status=terminee&site={two['fr']}"))] == [sid]
    assert ok(client.get(f"/api/spools?status=terminee&site={two['main']}")) == []
    assert ok(client.get("/api/spools?status=terminee"))[0]["site_id"] == two["fr"]
    assert ok(client.post(f"/api/spools/{sid}/duplicate"))["location"] == two["stock"]  # racheter la même : au même endroit
    ok(client.post(f"/api/spools/{sid}/remaining", json={"mode": "net", "value": 300, "at": "2099-01-01T00:00:00"}))
    assert where(client, sid) == two["stock"]
    ok(client.post(f"/api/spools/{sid}/exit", json={"type": "donnee", "at": "2099-01-02T00:00:00"}))
    ok(client.put(f"/api/spools/{sid}/exit", json={"type": "jetee", "at": "2099-01-02T00:00:00"}))  # corrigée : le site reste
    assert where(client, sid) == "STOCK"
    ok(client.delete(f"/api/spools/{sid}/exit"))
    assert where(client, sid) == two["stock"]


def test_spools_of_a_site(client, two):
    f = make_filament(client)
    ch, fr, printer, ordered = spool(client, f), spool(client, f, two["stock"]), spool(client, f, two["place"]), spool(client, f, "COMMANDE")
    ids = lambda q: [s["id"] for s in ok(client.get(f"/api/spools?{q}"))]
    assert ids("") == [ch, fr, printer, ordered]
    assert ids(f"site={two['fr']}") == [fr, printer, ordered]  # commandée : pas encore dans un site, montrée partout
    assert ids(f"site={two['main']}") == [ch, ordered]
    assert ids(f"site={two['fr']}&location=@printer") == [printer]
    assert ids("site=999") == ids("")  # site supprimé entre-temps


def test_dashboard_of_a_site(client, two):
    f = make_filament(client)
    spool(client, f, "AMS1-1", price_cents=1000)
    spool(client, f, "STOCK", price_cents=1000)
    spool(client, f, two["place"], price_cents=3000)
    whole, fr = ok(client.get("/api/dashboard")), ok(client.get(f"/api/dashboard?site={two['fr']}"))
    assert whole["stock_value_cents"] == 5000 and whole["stock_count_new"] == 3
    assert fr["stock_value_cents"] == 3000 and fr["stock_count_new"] == 1
    assert [s["location"] for g in fr["groups"] for s in g["slots"]] == [two["place"]]
    assert fr["stock_by_material"][0]["new_count"] == 1
    slots = {s["location"]: s["spool"] for g in whole["groups"] for s in g["slots"]}
    assert slots["AMS1-1"]["reserve"]["new"] == 1  # la réserve de Suisse seulement
    assert slots[two["place"]]["reserve"]["new"] == 0


def test_alert_per_site(client, two, monkeypatch):
    from app.services import notify
    f = make_filament(client)
    for _ in range(3):
        spool(client, f)
    a = ok(client.post("/api/stock-alerts", json={"filament_id": f["id"], "unit": "neuves", "threshold": 2}))
    assert (a["triggered"], a["site_ids"]) == (False, [])
    a = ok(client.put(f"/api/stock-alerts/{a['id']}", json={"filament_id": f["id"], "unit": "neuves", "threshold": 2,
                                                           "site_ids": [two["main"], two["fr"]]}))
    assert a["triggered"] and [(s["name"], s["current"], s["triggered"]) for s in a["sites"]] == [("Suisse", 3, False), ("France", 0, True)]
    assert len(ok(client.get("/api/dashboard"))["restock"]) == 1
    assert len(ok(client.get(f"/api/dashboard?site={two['fr']}"))["restock"]) == 1
    assert ok(client.get(f"/api/dashboard?site={two['main']}"))["restock"] == []
    assert client.post("/api/stock-alerts", json={"material_id": 1, "unit": "g", "threshold": 1, "site_ids": [99]}).status_code == 400

    sent = []
    monkeypatch.setattr(notify, "available", lambda: True)
    monkeypatch.setattr(notify, "send", lambda target, title, message, nid: sent.append(message))
    ok(client.put("/api/settings", json={"notify_target": "persistent"}))
    assert notify.notify_alerts(client.data_dir) == 1 and "(France)" in sent[-1]
    ok(client.put(f"/api/sites/{two['fr']}", json={"name": "Lyon"}))  # renommé : pas annoncé une deuxième fois
    assert notify.notify_alerts(client.data_dir) == 0
    for s in ok(client.get(f"/api/spools?site={two['main']}")):
        ok(client.post(f"/api/spools/{s['id']}/finish", json={}))
    assert notify.notify_alerts(client.data_dir) == 1 and "(Suisse)" in sent[-1]  # un autre pays : annoncé à son tour


def test_nozzle_of_each_printer(client, two):
    kinds = ok(client.get("/api/nozzle-types"))
    n4, n6 = (ok(client.post("/api/nozzles", json={"brand": "B", "type_id": kinds[0]["id"], "diameter_mm": d}))["id"] for d in (0.4, 0.6))
    ok(client.post(f"/api/nozzles/{n4}/mount"))
    f = make_filament(client)
    ok(client.put(f"/api/filaments/{f['id']}/settings/{n4}", json={"nozzle_temp_c": 220}))
    ok(client.put(f"/api/filaments/{f['id']}/settings/{n6}", json={"nozzle_temp_c": 240}))
    ch, fr = spool(client, f, "AMS1-1"), spool(client, f, two["place"])
    temps = lambda: {s["location"]: (s["nozzle"]["id"], s["spool"]["settings"]["nozzle_temp_c"])
                     for g in ok(client.get("/api/dashboard"))["groups"] for s in g["slots"] if s["spool"]}
    assert temps() == {"AMS1-1": (n4, 220), two["place"]: (n4, 220)}
    ok(client.put(f"/api/printers/{two['printer']}/nozzle", json={"nozzle_id": n6}))
    assert temps() == {"AMS1-1": (n4, 220), two["place"]: (n6, 240)}
    nozzles = {l["code"]: l.get("nozzle_id") for l in ok(client.get("/api/locations"))}
    assert (nozzles["AMS1-1"], nozzles[two["place"]], nozzles["STOCK"]) == (n4, n6, None)
    # réglages gardés avec l'impression et valeur K : ceux de la buse de cette imprimante
    pid = ok(client.post("/api/prints", json={"printer_id": two["printer"], "lines": [{"spool_id": fr, "grams": 10}]}))["id"]
    line = next(p for p in ok(client.get("/api/prints/history"))["prints"] if p["id"] == pid)["lines"][0]
    assert line["settings"]["noted"]["nozzle_temp_c"] == 240
    ok(client.post("/api/prints/k", json={"spool_id": fr, "k": 0.03}))
    k = {s["nozzle_id"]: s["k_factor"] for s in ok(client.get(f"/api/filaments/{f['id']}/settings"))}
    assert (k[n4], k[n6]) == (None, 0.03)
    assert client.put(f"/api/printers/{two['printer']}/nozzle", json={"nozzle_id": 99}).status_code == 404
    ok(client.delete(f"/api/nozzles/{n6}"))
    assert temps()[two["place"]] == (n4, 220)
    assert ch


def test_backup_keeps_sites_and_older_ones_open(client, two):
    f = make_filament(client)
    sid = spool(client, f, two["place"])
    archive = client.get("/api/backup").content
    ok(client.delete(f"/api/spools/{sid}"))
    ok(client.delete(f"/api/sites/{two['fr']}"))
    ok(client.post("/api/backup", files={"file": ("s.zip", archive)}))
    assert [s["name"] for s in ok(client.get("/api/sites"))] == ["Suisse", "France"]
    assert where(client, sid) == two["place"]
    # sauvegarde d'avant les sites
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        payload = json.loads(zf.read("backup.json"))
    for t in ("sites", "printer_sites", "storage_sites", "alert_sites", "left_sites", "printer_nozzles"):
        del payload["tables"][t]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr("backup.json", json.dumps(payload))
    ok(client.post("/api/backup", files={"file": ("s.zip", out.getvalue())}))
    assert ok(client.get("/api/sites")) == []


def test_migrates_v19_to_v20(tmp_path):
    from app.db import SCHEMA_FILE, V20_MARKER
    raw = sqlite3.connect(tmp_path / "filaments.db")
    raw.executescript(SCHEMA_FILE.read_text(encoding="utf-8").split(V20_MARKER)[0] + "PRAGMA user_version = 19;")
    raw.execute("INSERT INTO storage_locations(name) VALUES ('Cave')")
    raw.commit()
    raw.close()
    conn = connect(tmp_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 0
    assert conn.execute("SELECT name FROM storage_locations").fetchone()[0] == "Cave"
    conn.close()
