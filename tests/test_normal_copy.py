"""Bêta : données du module normal recopiées chaque nuit, ou demande de confirmation."""
import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from conftest import ADDON_DIR, make_filament

if not (ADDON_DIR / "app" / "services" / "normal_copy.py").is_file():
    pytest.skip("module sans copie chaque nuit", allow_module_level=True)

from app.services import normal_copy, normal_module  # noqa: E402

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
    return normal_copy.nightly(beta.folder, None, now)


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
    assert state(beta) == {"on": True, "copied_at": None, "ask": None}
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
    assert not has(normal, "De la bêta")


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


def test_only_in_the_beta(two):
    _, normal = two
    normal.app.state.slug = "filament_manager"
    assert normal.get(URL).json() is None and normal.put(URL, json={"on": True}).status_code == 404
    add(normal, "Rien à noter")
    assert not (normal.app.state.data_dir / normal_copy.STATE).exists()
