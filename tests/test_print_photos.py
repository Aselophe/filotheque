"""Photo de la caméra à la fin d'une impression."""
import json
import time

import pytest

from conftest import ADDON_DIR

if not (ADDON_DIR / "app" / "services" / "print_photos.py").is_file():
    pytest.skip("module sans photo de fin d'impression", allow_module_level=True)

from app.services import print_pictures, prints as watcher  # noqa: E402
from ha_sensors import OTHER, media, sensors  # noqa: E402
from test_prints import BLUE, CAMERA, RED, color_of, cover, drawing, follow, get, ha, history, opened, prints, settings, spool, watch  # noqa: E402,F401  (fixtures)

GREY = (90, 90, 90)


def shoot(ha, color=GREY, size=(1920, 1080)):
    ha.files[CAMERA] = drawing(size, color, "RGB")


def asked(ha):
    return [a[0] for a in ha.asked].count(CAMERA)


def end(follow, status="finish", progress=100, name="Casque", **of):
    follow(sensors("running", 60, 40, name=name) + media(**of))
    follow(sensors(status, progress, 40, name=name) + media(**of))


@pytest.mark.parametrize("status,progress", [("finish", 100), ("failed", 60)])
def test_photo_is_taken_once_when_the_print_ends(client, ha, follow, status, progress):
    shoot(ha)
    end(follow, status, progress)
    p, = prints(client)
    r = client.get("/" + p["photo"])
    assert opened(r).size == (960, 540) and r.headers["content-type"] == "image/jpeg" and "max-age" in r.headers["cache-control"]
    follow(sensors(status, progress, 40, name="Casque") + media())
    assert asked(ha) == 1
    assert client.post(f"/api/prints/{p['id']}/ignore").status_code == 200
    assert history(client)["prints"][0]["photo"] == p["photo"]


def test_model_picture_and_photo_stay_apart(client, ha, follow):
    follow(sensors("running", 60, 40, name="Casque") + cover(ha, RED))
    shoot(ha, BLUE)
    follow(sensors("finish", 100, 40, name="Casque") + media())
    p, = prints(client)
    assert color_of(client, p["picture"]) == RED
    r, g, b = color_of(client, p["photo"])
    assert b > 150 and r < 60


@pytest.mark.parametrize("first", [None, b"pas une image", drawing((640, 360), (2, 2, 2), "RGB")])
def test_photo_that_fails_is_tried_again(client, ha, follow, first):
    """Caméra muette, ou lumière éteinte : l'impression est enregistrée sans attendre, et la photo reprise au tour suivant."""
    if first:
        ha.files[CAMERA] = first
    end(follow)
    p, = prints(client)
    assert p["photo"] is None and client.get(f"/api/prints/{p['id']}/photo").status_code == 404
    shoot(ha)
    follow(sensors("finish", 100, 40, name="Casque") + media())
    assert prints(client)[0]["photo"]


def test_no_photo_long_after_the_end(client, ha, follow, monkeypatch):
    """La pièce a peut-être été retirée."""
    end(follow)
    now = watcher.time.time()
    monkeypatch.setattr(watcher.time, "time", lambda: now + 200)
    shoot(ha)
    follow(sensors("finish", 100, 40, name="Casque") + media())
    assert prints(client)[0]["photo"] is None and asked(ha) == 1


def test_no_photo_of_an_end_seen_after_a_gap(client, ha, follow, monkeypatch):
    shoot(ha)
    follow(sensors("running", 60, 40, name="Casque") + media())
    now = watcher.time.time()
    monkeypatch.setattr(watcher.time, "time", lambda: now + 200)
    follow(sensors("finish", 100, 40, name="Casque") + media())
    assert prints(client)[0]["photo"] is None and asked(ha) == 0


def test_next_print_is_not_taken_for_the_one_before(client, ha, follow):
    end(follow)
    shoot(ha)
    follow(sensors("running", 5, 40, name="Vase") + media())
    assert prints(client)[0]["photo"] is None and asked(ha) == 1


def test_printer_without_camera(client, ha, follow):
    end(follow, camera="unavailable")
    assert prints(client)[0]["photo"] is None and asked(ha) == 0


def test_photo_follows_the_rules_of_pictures(client, ha, follow, monkeypatch):
    follow(sensors("running", 60, 40, name="Casque") + cover(ha, RED))
    shoot(ha)
    follow(sensors("finish", 100, 40, name="Casque") + media())
    p, = prints(client)
    files = {f.name: f.stat().st_size for f in (client.data_dir / "prints").iterdir()}
    assert len(files) == 2
    images = get(client, "/api/prints/storage")["images"]
    assert images == {"count": 2, "bytes": sum(files.values()), "clearable": 0, "clearable_bytes": 0}  # à valider : gardées
    client.post(f"/api/prints/{p['id']}/ignore")
    assert client.delete("/api/prints/storage/pictures?confirmed=2").status_code == 200
    assert list((client.data_dir / "prints").iterdir()) == []
    assert history(client)["prints"][0]["photo"] is None


def test_photo_leaves_with_its_print(client, ha, follow, monkeypatch):
    shoot(ha)
    end(follow)
    client.post(f"/api/prints/{prints(client)[0]['id']}/ignore")
    print_pictures.restored(client.data_dir)  # les images sans impression ne sont alors pas supprimées
    later = print_pictures.date(2099, 1, 1)
    monkeypatch.setattr(print_pictures, "_today", lambda: later)
    assert client.put("/api/prints/storage", json={"history": "1", "confirmed": 10}).status_code == 200
    assert [f.name for f in (client.data_dir / "prints").iterdir()] == [print_pictures.RESTORED]


def test_trouble_with_the_photo_changes_nothing_else(client, ha, follow, monkeypatch):
    from app.services import print_photos
    monkeypatch.setattr(print_photos, "take", lambda *a: 1 / 0)
    shoot(ha)
    end(follow)
    follow(sensors("finish", 100, 40, name="Casque") + media())
    assert len(prints(client)) == 1


def test_question_about_a_print_already_removed_shows_both(client, ha, follow):
    if not (ADDON_DIR / "app" / "static" / "js" / "print-done.js").is_file():
        pytest.skip("module sans retrait automatique d'office")
    spool(client, "AMS1-2")
    settings(client, print_mode="auto")
    follow(sensors("running", 60, 40, {"AMS 1 Tray 2": 40}, name="Casque") + cover(ha, RED))
    shoot(ha)
    follow(sensors("finish", 100, 40, {"AMS 1 Tray 2": 40}, name="Casque") + media())
    home = get(client, "/api/prints")
    assert home["pending"] == []
    p, = home["recent"]
    assert color_of(client, p["picture"]) == RED and p["photo"]


def test_photo_is_not_given_to_the_print_before(client, ha, follow):
    """« Casque » finit, puis « Vase » démarre et s'arrête aussitôt, entre deux lectures : le plateau n'est plus celui de « Casque »."""
    shoot(ha)
    follow(sensors("running", 95, 40, name="Casque") + media())
    follow(sensors("failed", 0, 10, name="Vase") + media())
    assert [(p["name"], p["photo"]) for p in prints(client)] == [("Casque", None)]


def test_backup_restored_while_the_camera_answers(client, ha, follow, monkeypatch):
    """Un autre passé reprend le même numéro : pas de photo pour lui, et le suivi effacé ne revient pas."""
    from app.db import connect
    follow(sensors("running", 60, 40, name="Casque") + media())

    def slow(entity):
        conn = connect(client.data_dir)
        conn.execute("UPDATE prints SET name = 'Ancienne', ended_at = '2026-01-01T10:00:00'")
        conn.commit()
        conn.close()
        (client.data_dir / watcher.STATE_FILE).unlink()
        return drawing((960, 540), GREY, "RGB")
    monkeypatch.setattr(print_pictures, "camera_still", slow)
    follow(sensors("finish", 100, 40, name="Casque") + media())
    assert prints(client)[0]["photo"] is None
    assert not (client.data_dir / watcher.STATE_FILE).exists()


def test_limit_counts_prints_not_files(tmp_path, monkeypatch):
    monkeypatch.setattr(print_pictures, "MOST", 2)
    found = [print_pictures.Picture(tmp_path / f"{r}{k}", 1, r, False, "2026-01-01", {1}) for r in range(3) for k in "ab"]
    assert [p.rank for p in print_pictures.kept(found, {1}, [], "auto")] == [0, 0, 1, 1]


# ---------- La photo est prise tout de suite, avant que la pièce soit retirée ----------

quick = pytest.mark.skipif(not hasattr(watcher, "just_ended"), reason="module qui ne regarde l'imprimante que toutes les trente secondes")
STATE = "sensor.p1s_etat_de_l_impression"


def shows(ha, status):
    """Ce que Home Assistant répond pour le seul capteur d'état."""
    ha.files[f"/states/{STATE}"] = json.dumps({"entity_id": STATE, "state": status}).encode()


@quick
@pytest.mark.parametrize("status,ended", [("running", False), ("pause", False), ("unavailable", False), ("finish", True),
                                          ("failed", True), ("idle", True)])
def test_end_is_noticed_between_two_looks(client, ha, follow, status, ended):
    follow(sensors("running", 60, 40, name="Casque") + media())
    ha.asked.clear()
    shows(ha, status)
    assert watcher.just_ended(client.data_dir) is ended
    assert [a[0] for a in ha.asked] == [f"/states/{STATE}"]  # une seule question, légère


@quick
def test_nothing_is_asked_between_two_looks_without_a_print(client, ha, follow):
    assert watcher.just_ended(client.data_dir) is False
    shoot(ha)
    end(follow)
    ha.asked.clear()
    assert watcher.just_ended(client.data_dir) is False and ha.asked == []


@quick
def test_home_assistant_silent_between_two_looks(client, ha, follow):
    follow(sensors("running", 60, 40, name="Casque") + media())
    assert watcher.just_ended(client.data_dir) is False  # 404
    ha.files[f"/states/{STATE}"] = b"[]"
    assert watcher.just_ended(client.data_dir) is False


@quick
def test_missed_photo_is_tried_again_soon_and_not_for_long(client, ha, follow, monkeypatch):
    end(follow)
    assert watcher.just_ended(client.data_dir) is True
    now = watcher.time.time()
    monkeypatch.setattr(watcher.time, "time", lambda: now + 40)
    shoot(ha)
    assert watcher.just_ended(client.data_dir) is False
    follow(sensors("finish", 100, 40, name="Casque") + media())
    assert prints(client)[0]["photo"] is None and asked(ha) == 1


@quick
def test_photo_is_taken_within_seconds_of_the_end(tmp_path, ha, monkeypatch):
    """Le suivi entier, tel qu'il tourne dans le module : la fin est vue sans attendre le tour suivant."""
    from app import main
    from fastapi.testclient import TestClient
    monkeypatch.setattr(main, "PRINT_END_EVERY_S", 0.05)
    shoot(ha)
    shows(ha, "running")
    ha.rows = sensors("running", 60, 40, name="Casque") + media()
    with TestClient(main.create_app(tmp_path)) as c:
        watch(c)
    watcher.watch_prints(tmp_path)
    monkeypatch.setattr(main, "PRINTS_EVERY_S", 3600)
    with TestClient(main.create_app(tmp_path, schedule=True)) as c:
        time.sleep(0.3)
        assert asked(ha) == 0
        ha.rows = sensors("finish", 100, 40, name="Casque") + media()
        shows(ha, "finish")
        limit = time.monotonic() + 5
        while not (ended := prints(c)) or not ended[0]["photo"]:
            assert time.monotonic() < limit
            time.sleep(0.05)


def early(client):
    return watcher.watch_prints(client.data_dir, early=True)


def b_side(*parts, status="running", progress=50):
    return sensors(status, progress, 40, {"AMS 1 Tray 2": 40}, name="Vase", device=OTHER, printer="A1", parts=parts)


@quick
def test_look_at_the_end_leaves_other_printers_alone(client, ha, follow):
    """Une place vide quelques secondes sur l'autre imprimante, vue par un tour avancé, n'est pas un doute."""
    second = client.post("/api/printers", json={"name": "A1", "ams4": 1}).json()["id"]
    watch(client, OTHER, second)
    spool(client, "AMS3-2")
    a = sensors("running", 60, 40, name="Casque") + media()
    out = ("A1_1_AMS_1", {"slot": 2, "active": False, "empty": True})
    follow(a + b_side(out))
    before = json.loads((client.data_dir / watcher.STATE_FILE).read_text())[str(second)]
    ha.rows = sensors("finish", 100, 40, name="Casque") + media() + b_side(out)
    assert early(client) == 1
    after = json.loads((client.data_dir / watcher.STATE_FILE).read_text())[str(second)]
    assert after == before and before["doubts"]


@quick
def test_look_at_the_end_confirms_no_doubt_and_learns_no_chip(client, ha, follow):
    """« Vu deux fois de suite » : deux tours normaux, jamais un tour avancé cinq secondes après."""
    s = spool(client, "AMS1-1", "Noir", {"color_hex": "#1C1C1C"})
    chip = ("P1S_1_AMS_1", {"slot": 1, "active": False, "empty": False, "type": "PLA", "color": "#1C1C1CFF", "colors": 1,
                            "tag_uid": "2E1E33A300000100", "tray_uuid": "AB" * 16})
    out = ("P1S_1_AMS_1", {"slot": 2, "active": False, "empty": True})
    spool(client, "AMS1-2", "Blanc")
    rows = sensors("finish", 100, 40, name="Casque", parts=[chip, out]) + media()
    follow(sensors("running", 60, 40, name="Casque") + media())
    doubts = lambda: [d["kind"] for d in get(client, "/api/prints/live")[0]["doubts"]]
    known = lambda: get(client, f"/api/spools/{s['id']}")["chip"]
    ha.rows = rows
    early(client), early(client)
    follow(rows)
    early(client), early(client)
    assert doubts() == [] and not known()
    follow(rows)
    assert doubts() and known()


@quick
def test_next_print_already_started_gets_no_photo_of_the_one_before(client, ha, follow):
    end(follow)
    shoot(ha)
    ha.rows = sensors("running", 5, 40, name="Vase") + media()
    early(client)
    assert prints(client)[0]["photo"] is None and asked(ha) == 1


@quick
def test_slow_home_assistant_is_asked_once(client, ha, follow, monkeypatch):
    """Il ne répond pas : inutile d'attendre autant pour chaque imprimante."""
    watch(client, OTHER, client.post("/api/printers", json={"name": "A1", "ams4": 1}).json()["id"])
    follow(sensors("running", 60, 40, name="Casque") + b_side())
    tried = []

    def slow(entity):
        tried.append(entity)
        raise TimeoutError
    monkeypatch.setattr(watcher.ha_printers, "status", slow)
    assert watcher.just_ended(client.data_dir) is False and len(tried) == 1
