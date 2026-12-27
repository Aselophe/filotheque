"""Bêta : données du module normal recopiées chaque nuit, ou demande de confirmation."""
import json
import sqlite3
import zipfile
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from conftest import ADDON_DIR, make_filament

if not (ADDON_DIR / "app" / "services" / "normal_copy.py").is_file():
    pytest.skip("module sans copie chaque nuit", allow_module_level=True)

from app.services import normal_copy, normal_module, print_sharing  # noqa: E402

URL = "api/backup/normal/auto"
NIGHT, NEXT, DAY = datetime(2026, 12, 27, 3), datetime(2026, 12, 28, 3), datetime(2026, 12, 27, 14)


@pytest.fixture
def two(tmp_path, monkeypatch):
    """(bêta, module normal) ; `normal.up` : il répond."""
    with TestClient(create_app(tmp_path / "beta")) as beta, TestClient(create_app(tmp_path / "normal")) as normal:
        beta.app.state.slug = "filament_manager_beta"
        beta.folder, normal.up = tmp_path / "beta", True

        def fetch(share_dir, target, max_bytes):
            target.write_bytes(normal.get("/api/backup").content)
        monkeypatch.setattr(normal_module, "running", lambda: normal.up)
        monkeypatch.setattr(normal_module, "fetch", fetch)
        yield beta, normal


def night(beta, now=NIGHT):
    return normal_copy.nightly(beta.folder, now)


def state(beta):
    return beta.get(URL).json()


def add(client, name):
    assert client.post("/api/brands", json={"name": name}).status_code == 200


def has(client, name):
    return name in {b["name"] for b in client.get("/api/brands").json()}


def copy(beta):
    assert beta.post("/api/backup/normal").status_code == 200


def spool(client, n=1):
    f = make_filament(client)
    for _ in range(n):
        r = client.post("/api/spools", json={"filament_id": f["id"], "purchase_date": "2026-12-01", "initial_g": 1000})
        assert r.status_code == 200, r.text


def test_first_copy_is_asked_never_done_alone(two):
    beta, normal = two
    add(normal, "Du normal")
    assert {k: state(beta)[k] for k in ("on", "copied_at", "ask")} == {"on": True, "copied_at": None, "ask": None}
    assert night(beta, DAY) is False and state(beta)["ask"] == "premiere"
    assert night(beta) is False and not has(beta, "Du normal")


def test_copied_every_night_when_nothing_was_entered(two):
    beta, normal = two
    copy(beta)
    assert state(beta)["ask"] is None and state(beta)["copied_at"]
    add(normal, "Lundi")
    assert night(beta, DAY) is False
    assert night(beta) is True and has(beta, "Lundi")
    add(normal, "Mardi")
    assert night(beta, NIGHT.replace(hour=4)) is False  # une fois par nuit
    assert night(beta, NEXT) is True and has(beta, "Mardi")
    assert {b["name"] for b in normal.get("/api/brands").json()} >= {"Lundi", "Mardi"}


def test_something_entered_in_the_beta_asks_first(two):
    beta, normal = two
    copy(beta)
    add(beta, "De la bêta")
    add(normal, "Du normal")
    assert night(beta) is False and state(beta)["ask"] == "saisies"
    assert has(beta, "De la bêta") and not has(beta, "Du normal")
    copy(beta)  # « Remplacer »
    assert state(beta)["ask"] is None and has(beta, "Du normal") and not has(beta, "De la bêta")
    assert night(beta, NEXT) is True


def test_keeping_the_beta_stops_the_questions(two):
    beta, _ = two
    copy(beta)
    add(beta, "De la bêta")
    night(beta)
    assert beta.put(URL, json={"on": False}).json() == {**state(beta), "on": False, "ask": None}
    assert night(beta, NEXT) is False and state(beta)["ask"] is None and has(beta, "De la bêta")


def test_reading_and_refused_requests_are_not_entries(two):
    beta, _ = two
    copy(beta)
    beta.get("/api/brands")
    assert beta.post("/api/brands", json={"name": ""}).status_code >= 400
    assert night(beta) is True


@pytest.mark.parametrize("choice,asked", [({"notify_target": "persistent", "references_view": "groupes"}, False), ({"currency": "EUR"}, True)])
def test_only_replaced_settings_count(two, choice, asked):
    beta, _ = two
    copy(beta)
    assert beta.put("/api/settings", json=choice).status_code == 200
    assert night(beta) is not asked
    assert {k: beta.get("/api/settings").json()[k] for k in choice} == choice


def test_choices_kept_after_the_night(two):
    beta, _ = two
    copy(beta)
    assert beta.put("/api/prints/storage", json={"history": "12", "pictures": "mois-6", "confirmed": 0}).status_code == 200
    assert night(beta) is True
    kept = beta.get("/api/prints/storage").json()
    assert (kept["history"], kept["pictures"]) == ("12", "mois-6")


def test_restoring_another_backup_counts_as_an_entry(two):
    beta, _ = two
    copy(beta)
    name = beta.get("/api/backup/safety-copies").json()[0]["name"]
    assert beta.post(f"/api/backup/safety-copies/{name}/restore").status_code == 200
    assert night(beta) is False and state(beta)["ask"] == "saisies"


def test_normal_module_almost_empty_asks_first(two):
    """Réinstallé, ou vidé par erreur : la bêta est peut-être la seule à avoir les bobines."""
    beta, normal = two
    spool(normal, 3)
    copy(beta)
    for s in normal.get("/api/spools").json()[:2]:
        assert normal.delete(f"/api/spools/{s['id']}").status_code == 200
    assert night(beta) is False and state(beta)["ask"] == "moins"
    assert len(beta.get("/api/spools").json()) == 3


def test_not_during_a_print(two):
    beta, _ = two
    copy(beta)
    path = beta.folder / "print_watch.json"
    running = {"1": {"device": "d", "at": 0, "now": {"status": "printing"}, "seen": {"job": "Casque"}, "doubts": []}}
    path.write_text(json.dumps(running))
    assert night(beta) is False and path.exists() and state(beta)["ask"] is None
    path.write_text(json.dumps({"1": {**running["1"], "seen": None}}))
    assert night(beta) is True


def test_normal_module_stopped_or_unreadable_changes_nothing(two, monkeypatch):
    beta, normal = two
    copy(beta)
    normal.up = False
    assert night(beta) is False
    normal.up = True
    monkeypatch.setattr(normal_module, "fetch", lambda share, target, n: target.write_bytes(b"abc"))
    before = beta.get("/api/backup/safety-copies").json()
    assert night(beta) is False and state(beta)["ask"] is None
    assert beta.get("/api/backup/safety-copies").json() == before


def test_nights_do_not_push_out_the_other_safety_copies(two):
    beta, _ = two
    for _ in range(5):
        copy(beta)
    before = [c["name"] for c in beta.get("/api/backup/safety-copies").json()]
    for day in range(1, 9):
        assert night(beta, NIGHT.replace(month=1, day=day, year=2027)) is True
    after = [c["name"] for c in beta.get("/api/backup/safety-copies").json()]
    assert len(after) == 5 and set(before[:4]) <= set(after)


def test_nights_do_not_protect_lost_pictures_forever(two):
    import os
    beta, _ = two
    copy(beta)
    mark = beta.folder / "prints" / "restauration"
    mark.parent.mkdir(exist_ok=True)
    mark.touch()
    os.utime(mark, (mark.stat().st_mtime - 86400,) * 2)
    before = mark.stat().st_mtime
    assert night(beta) is True and mark.stat().st_mtime == before


def printed(client, name="Casque", **ago):
    conn = sqlite3.connect(client.app.state.data_dir / "filaments.db")
    conn.execute("INSERT INTO prints(name, ended_at, completed) VALUES (?, ?, 1)",
                 (name, (datetime.now() - timedelta(**ago)).strftime("%Y-%m-%dT%H:%M:%S")))
    conn.commit()
    conn.close()


def copied_yesterday(beta):
    copy(beta)
    normal_copy._change(beta.folder, copied_at=(datetime.now() - timedelta(days=1)).isoformat(timespec="seconds"))


def test_print_followed_by_the_beta_alone_asks_first(two):
    beta, normal = two
    copied_yesterday(beta)
    printed(beta, hours=2)
    printed(normal, "Vase", hours=2)
    assert night(beta) is False and state(beta)["ask"] == "impressions"
    printed(normal, hours=1, minutes=50)  # fin vue plus tard : la même
    assert night(beta) is True


def test_print_that_just_ended_waits_without_asking(two):
    beta, _ = two
    copied_yesterday(beta)
    printed(beta, minutes=1)
    assert night(beta) is False and state(beta)["ask"] is None


@pytest.mark.parametrize("alone", [True, False])
def test_entry_made_during_the_copy_is_never_lost(two, monkeypatch, alone):
    from app.routers import backup
    beta, normal = two
    copy(beta)
    add(normal, "Du normal")
    real = backup._extract_photos

    def slow(*args):
        real(*args)
        monkeypatch.setattr(backup, "_extract_photos", real)
        add(beta, "Pendant la copie")
    monkeypatch.setattr(backup, "_extract_photos", slow)
    if alone:
        assert night(beta) is False and has(beta, "Pendant la copie") and not has(beta, "Du normal")
        assert night(beta) is False and state(beta)["ask"] == "saisies"
    else:  # confirmée par la personne ; la saisie compte quand même
        copy(beta)
        assert night(beta) is False and state(beta)["ask"] == "saisies"


def test_alerts_already_announced_are_not_entries(two):
    beta, _ = two
    copy(beta)
    conn = sqlite3.connect(beta.folder / "filaments.db")
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('alerts_notified', '[1]')")
    conn.commit()
    assert night(beta) is True
    assert conn.execute("SELECT value FROM settings WHERE key = 'alerts_notified'").fetchone()[0] == "[1]"
    conn.close()


def test_entry_is_saved_even_if_it_cannot_be_flagged(two, monkeypatch):
    beta, _ = two
    copy(beta)

    def full(*a, **k):
        raise OSError("disque plein")
    with monkeypatch.context() as m:
        m.setattr(normal_copy, "_change", full)
        add(beta, "De la bêta")
    assert night(beta) is False and has(beta, "De la bêta") and state(beta)["ask"] == "saisies"
    copy(beta)
    assert night(beta) is True


def test_never_from_an_old_shared_backup(two, monkeypatch):
    beta, _ = two
    copy(beta)
    asked = []
    monkeypatch.setattr(normal_module, "fetch", lambda share, target, n: asked.append(share) or target.write_bytes(b"abc"))
    night(beta)
    assert asked == [None]


def test_only_in_the_beta(two):
    _, normal = two
    normal.app.state.slug = "filament_manager"
    assert normal.get(URL).json() is None and normal.put(URL, json={"on": True}).status_code == 404
    add(normal, "Rien à noter")
    assert not (normal.app.state.data_dir / normal_copy.STATE).exists()


def followed(client, name, ended):
    """Impression suivie par ce module ; renvoie son numéro, et le début du nom de ses images."""
    data = client.app.state.data_dir
    conn = sqlite3.connect(data / "filaments.db")
    at = ended.strftime("%Y-%m-%dT%H:%M:%S")
    i = conn.execute("INSERT INTO prints(name, printer, ended_at, completed, status) VALUES (?, 'X2D', ?, 1, 'ignoree')", (name, at)).lastrowid
    conn.execute("INSERT INTO print_lines(print_id, grams, removed_g) VALUES (?, 10, 10)", (i,))
    conn.commit()
    conn.close()
    return i, f"{i}-{''.join(c for c in at if c.isdigit())}"


def put_picture(client, stem, content=b"image de la beta"):
    (client.app.state.data_dir / "prints").mkdir(exist_ok=True)
    for end in (".png", "-fin.jpg"):
        (client.app.state.data_dir / "prints" / f"{stem}{end}").write_bytes(content)


def shown(client):
    return {p["name"]: client.get("/" + p["picture"]).content if p["picture"] else None
            for p in client.get("/api/prints/history").json()["prints"]}


def moved(two):
    """La même impression, vue par la bêta dix secondes plus tard et sous un autre numéro ; seule la bêta a son image."""
    beta, normal = two
    end = datetime.now() - timedelta(days=2)
    followed(beta, "Bêta seule", end - timedelta(days=1))
    _, stem = followed(beta, "Casque", end + timedelta(seconds=10))
    put_picture(beta, stem)
    followed(normal, "Casque", end)
    return stem


needs_adopt = pytest.mark.skipif(not hasattr(print_sharing, "adopt"), reason="module sans images remises à leur place")


@needs_adopt
def test_pictures_only_the_beta_had_stay_with_their_print(two):
    beta, _ = two
    moved(two)
    copy(beta)
    p, = beta.get("/api/prints/history").json()["prints"]
    assert p["name"] == "Casque" and beta.get("/" + p["picture"]).content == beta.get("/" + p["photo"]).content == b"image de la beta"


@needs_adopt
def test_pictures_lost_by_an_older_version_are_found_again(two, monkeypatch):
    beta, _ = two
    moved(two)
    with monkeypatch.context() as m:
        m.setattr(print_sharing, "adopt", lambda *a: 0)
        copy(beta)
    assert shown(beta) == {"Casque": None}
    print_sharing.adopt_lost(beta.folder)
    assert shown(beta) == {"Casque": b"image de la beta"}


@needs_adopt
def test_lost_picture_never_goes_to_another_print_nor_replaces_one(two):
    beta, normal = two
    end = datetime.now() - timedelta(days=2)
    put_picture(beta, followed(beta, "Vase", end + timedelta(seconds=10))[1])
    followed(normal, "Casque", end)
    copy(beta)
    assert shown(beta) == {"Casque": None}
    _, stem = followed(beta, "Vase", end)
    put_picture(beta, stem, b"deja la")
    print_sharing.adopt_lost(beta.folder)
    assert shown(beta)["Vase"] == b"deja la"


@needs_adopt
def test_unreadable_safety_copy_does_not_stop_the_copy(two):
    beta, _ = two
    moved(two)
    (beta.folder / "backups").mkdir(exist_ok=True)
    (beta.folder / "backups" / "avant-import-20260101-000000.zip").write_bytes(b"abc")
    with zipfile.ZipFile(beta.folder / "backups" / "avant-import-20260102-000000.zip", "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("backup.json", "x" * 5000)
    damaged = beta.folder / "backups" / "avant-import-20260102-000000.zip"
    raw = bytearray(damaged.read_bytes())
    raw[42:50] = b"\xff" * 8  # le contenu compressé, pas la liste des fichiers
    damaged.write_bytes(raw)
    copy(beta)
    assert shown(beta) == {"Casque": b"image de la beta"}


@needs_adopt
def test_pictures_are_asked_right_after_the_copy(two, monkeypatch):
    beta, _ = two
    asked = []
    monkeypatch.setattr(print_sharing, "share", lambda data_dir, url, first: asked.append((data_dir, first)) or 4)
    copy(beta)
    assert beta.post("/api/backup/normal/pictures").json()["count"] == 4 and asked == [(beta.folder, True)]
    assert night(beta) is True and len(asked) == 2


@needs_adopt
def test_settings_say_how_the_last_pictures_went(two, monkeypatch):
    beta, normal = two
    assert state(beta)["pictures"] is None
    followed(beta, "Casque", datetime.now() - timedelta(hours=2))
    stem = followed(normal, "Casque", datetime.now() - timedelta(hours=2))[1]
    put_picture(normal, stem)
    monkeypatch.setattr(normal_module, "address", lambda: "http://normal")

    def stopped(url, limit):
        raise OSError("arrêté")
    monkeypatch.setattr(print_sharing, "_read", stopped)
    assert beta.post("/api/backup/normal/pictures").json() == {"count": 0, "problem": "injoignable"}
    assert state(beta)["pictures"]["problem"] == "injoignable"
    monkeypatch.setattr(print_sharing, "_read", lambda url, limit: normal.get(url.removeprefix("http://normal")).content)
    monkeypatch.setattr(print_sharing, "_is_image", lambda data, form: True)
    assert beta.post("/api/backup/normal/pictures").json() == {"count": 2, "problem": None}
    assert state(beta)["pictures"]["problem"] is None and shown(beta) == {"Casque": b"image de la beta"}

    def broken(*args):
        raise RuntimeError("bogue")
    monkeypatch.setattr(print_sharing, "_wanted", broken)
    assert beta.post("/api/backup/normal/pictures").json() == {"count": 0, "problem": "erreur"}


@needs_adopt
def test_normal_module_never_copies_pictures_of_itself(two):
    beta, _ = two
    beta.app.state.slug = "filament_manager"
    assert beta.post("/api/backup/normal/pictures").status_code == 404
