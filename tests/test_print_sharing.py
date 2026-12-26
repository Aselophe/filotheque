"""Images d'impression réunies : celles de l'autre module (normal ou bêta) sont copiées ici."""
import io
import sqlite3
import urllib.error
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from conftest import ADDON_DIR

if not (ADDON_DIR / "app" / "services" / "print_sharing.py").is_file():
    pytest.skip("module sans images communes", allow_module_level=True)

from app.services import normal_module, print_pictures, print_sharing  # noqa: E402

RED, BLUE = (200, 0, 0), (0, 0, 200)
URL = "http://autre"


def ago(**of):
    return (datetime.now() - timedelta(**of)).strftime("%Y-%m-%dT%H:%M:%S")


class Module:
    """Un module, sa base et ses images."""

    def __init__(self, client, folder):
        self.client, self.folder = client, folder

    def db(self, query, *values):
        conn = sqlite3.connect(self.folder / "filaments.db")
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute(query, values)
            conn.commit()
            return cur.lastrowid if query.startswith("INSERT") else cur.fetchall()
        finally:
            conn.close()

    def add(self, ended_at, name="Casque", printer="X2D", picture=None, photo=None, status="ignoree", manual=0):
        i = self.db("INSERT INTO prints(name, printer, ended_at, completed, status, manual) VALUES (?, ?, ?, 1, ?, ?)",
                    name, printer, ended_at, status, manual)
        self.db("INSERT INTO print_lines(print_id, grams, removed_g) VALUES (?, 10, 10)", i)
        p = self.db("SELECT * FROM prints WHERE id = ?", i)[0]
        for color, file, kind in ((picture, print_pictures.print_file, "PNG"), (photo, print_pictures.photo_file, "JPEG")):
            if color:
                path = file(self.folder, p)
                path.parent.mkdir(exist_ok=True)
                Image.new("RGB", (40, 30), color).save(path, kind)
        return i

    def color(self, print_id, what="picture"):
        r = self.client.get(f"/api/prints/{print_id}/{what}")
        if r.status_code == 404:
            return None
        r, _, b = Image.open(io.BytesIO(r.content)).convert("RGB").getpixel((5, 5))
        return RED if r > b else BLUE


@pytest.fixture
def two(tmp_path, monkeypatch):
    """(ici, l'autre) ; `asked` : adresses demandées à l'autre."""
    with TestClient(create_app(tmp_path / "ici")) as a, TestClient(create_app(tmp_path / "autre")) as b:
        here, other = Module(a, tmp_path / "ici"), Module(b, tmp_path / "autre")
        here.asked = []

        def read(url, limit):
            here.asked.append(url)
            r = b.get(url.removeprefix(URL))
            if r.status_code != 200:
                raise urllib.error.HTTPError(url, r.status_code, "", None, None)
            return r.content
        monkeypatch.setattr(print_sharing, "_read", read)
        yield here, other


def share(here, first=True):
    return print_sharing.share(here.folder, URL, first)


@pytest.mark.parametrize("status", ["ignoree", "retiree", "attente"])
def test_missing_pictures_come_from_the_other_module(two, status):
    here, other = two
    end = ago(hours=2)
    other.add(ago(hours=5), name="Autre pièce", picture=BLUE)  # les numéros ne se suivent pas
    i = here.add(end)
    other.add(ago(hours=2, seconds=-25), picture=RED, photo=BLUE, status=status)
    assert share(here) == 2
    assert here.color(i) == RED and here.color(i, "photo") == BLUE


def test_only_reads_the_other_module(two):
    here, other = two
    here.add(ago(hours=2))
    j = other.add(ago(hours=2), picture=RED)
    before = other.db("SELECT * FROM prints"), sorted(f.name for f in (other.folder / "prints").iterdir())
    share(here)
    assert [tuple(r) for r in other.db("SELECT * FROM prints")] == [tuple(r) for r in before[0]]
    assert sorted(f.name for f in (other.folder / "prints").iterdir()) == before[1] and other.color(j) == RED


def test_normal_module_wins_in_the_beta_only(two):
    here, other = two
    i = here.add(ago(hours=2), picture=BLUE)
    other.add(ago(hours=2), picture=RED)
    assert share(here, first=False) == 0 and here.color(i) == BLUE
    assert share(here, first=True) == 1 and here.color(i) == RED


def test_own_picture_stays_when_the_other_has_none(two):
    here, other = two
    i = here.add(ago(hours=2), picture=BLUE)
    other.add(ago(hours=2))
    assert share(here) == 0 and here.color(i) == BLUE


@pytest.mark.parametrize("different", [{"name": "Vase"}, {"printer": "P1S"}, {"ended_at": ago(hours=3)}, {"manual": 1}])
def test_another_print_gives_nothing(two, different):
    here, other = two
    i = here.add(ago(hours=2))
    other.add(**{"ended_at": ago(hours=2), "picture": RED, **different})
    assert share(here) == 0 and here.color(i) is None


def test_two_possible_prints_give_nothing_unless_one_ends_at_the_same_second(two):
    here, other = two
    end = ago(hours=2)
    i = here.add(end)
    other.add(ago(hours=2, seconds=50), picture=RED)
    other.add(ago(hours=2, seconds=-50), picture=BLUE)
    assert share(here) == 0 and here.color(i) is None
    other.add(end, picture=RED)
    assert share(here) == 1 and here.color(i) == RED


def test_one_picture_never_goes_to_two_prints(two):
    here, other = two
    a, b = here.add(ago(hours=2, seconds=50)), here.add(ago(hours=2, seconds=-50))
    other.add(ago(hours=2), picture=RED)
    assert share(here) == 0 and here.color(a) is here.color(b) is None


def test_waits_for_the_end_of_print_photo(two):
    here, other = two
    here.add(ago(minutes=1))
    other.add(ago(minutes=1), picture=RED)
    assert share(here) == 0 and here.asked == []


def test_cleared_pictures_do_not_come_back(two):
    here, other = two
    i = here.add(ago(hours=2))
    other.add(ago(hours=2), picture=RED)
    assert here.client.delete("/api/prints/storage/pictures?confirmed=9").status_code == 200
    assert share(here) == 0 and here.color(i) is None


def test_pictures_the_rule_erased_do_not_come_back(two):
    here, other = two
    i = here.add(ago(days=70))
    other.add(ago(days=70), picture=RED)
    here.db("INSERT INTO settings(key, value) VALUES ('print_pictures_keep', 'mois-1')")
    assert share(here) == 0 and here.color(i) is None and not [u for u in here.asked if "/picture" in u]


def test_received_once_then_never_asked_again(two):
    here, other = two
    i = here.add(ago(days=9))
    other.add(ago(days=9), picture=RED, photo=BLUE)
    share(here)
    for f in (here.folder / "prints").glob("*-*.*"):
        f.unlink()
    here.asked.clear()
    assert share(here) == 0 and here.color(i) is None and here.asked == []


def test_old_print_without_picture_is_asked_only_once(two):
    here, other = two
    here.add(ago(days=9))
    here.add(ago(hours=2))
    share(here)
    here.asked.clear()
    share(here)
    assert here.asked  # la récente peut encore arriver
    here.db("DELETE FROM prints WHERE ended_at > ?", ago(days=1))
    here.asked.clear()
    share(here)
    assert here.asked == []


def test_every_page_of_the_history_is_read(two):
    here, other = two
    i = here.add(ago(days=3))
    other.add(ago(days=3), picture=RED)
    for n in range(120):
        other.add(ago(days=2, seconds=n), name="Vase")
    assert share(here) == 1 and here.color(i) == RED


@pytest.mark.parametrize("answer", [OSError("arrêté"), b"pas du json", b"[]", b'{"pending": [{}], "recent": [], "prints": [{"id": "../x"}]}'])
def test_other_module_stopped_or_odd_changes_nothing(two, monkeypatch, answer):
    here, other = two
    i = here.add(ago(days=2), picture=BLUE)

    def read(url, limit):
        if isinstance(answer, OSError):
            raise answer
        return answer
    with monkeypatch.context() as m:
        m.setattr(print_sharing, "_read", read)
        assert share(here) == 0
    assert here.color(i) == BLUE
    other.add(ago(days=2), picture=RED)
    assert share(here) == 1  # redemandée quand il répond de nouveau


def test_damaged_picture_is_refused_and_asked_again(two, monkeypatch):
    here, other = two
    i = here.add(ago(hours=2), picture=BLUE)
    other.add(ago(hours=2), picture=RED)
    real = print_sharing._read
    with monkeypatch.context() as m:
        m.setattr(print_sharing, "_read", lambda url, limit: b"abc" if "/picture" in url else real(url, limit))
        assert share(here) == 0 and here.color(i) == BLUE
    assert share(here) == 1 and here.color(i) == RED


def test_print_deleted_during_the_download(two, monkeypatch):
    here, other = two
    here.add(ago(hours=2))
    other.add(ago(hours=2), picture=RED)
    real = print_sharing._read

    def read(url, limit):
        out = real(url, limit)
        if "/picture" in url:
            here.db("DELETE FROM prints")
        return out
    monkeypatch.setattr(print_sharing, "_read", read)
    assert share(here) == 0 and not list((here.folder / "prints").glob("*.png"))


def test_replaced_picture_has_a_new_address(two):
    """Le navigateur garde une image une semaine : à la même adresse, il montrerait encore l'ancienne."""
    here, other = two
    here.add(ago(hours=2), picture=BLUE)
    other.add(ago(hours=2), picture=RED)
    address = lambda: here.client.get("/api/prints/history").json()["prints"][0]["picture"]
    old = address()
    assert address() == old
    share(here)
    assert address() != old


def test_a_longer_rule_does_not_bring_erased_pictures_back(two):
    here, other = two
    i = here.add(ago(days=70))
    other.add(ago(days=70), picture=RED)
    here.db("INSERT INTO settings(key, value) VALUES ('print_pictures_keep', 'mois-1')")
    share(here)
    here.db("UPDATE settings SET value = 'mois-12' WHERE key = 'print_pictures_keep'")
    assert share(here) == 0 and here.color(i) is None


def test_full_storage_downloads_nothing(two, monkeypatch):
    here, other = two
    monkeypatch.setitem(print_pictures.RULES, "mo-10", ("mo", 0.05))
    here.db("INSERT INTO settings(key, value) VALUES ('print_pictures_keep', 'mo-10')")
    here.add(ago(hours=2))
    other.add(ago(hours=2), picture=RED)
    assert share(here) == 0 and not [u for u in here.asked if "/picture" in u]


@pytest.mark.parametrize("rule, limit", [("mo-10", ("mo", 0.05)), ("auto", None)])
def test_normal_module_never_loses_its_own_pictures_to_the_beta(two, monkeypatch, rule, limit):
    here, other = two
    if limit:  # il reste de la place pour une image à venir comptée 1 ko, pas pour sa vraie taille
        monkeypatch.setitem(print_pictures.RULES, rule, limit)
        monkeypatch.setattr(print_pictures, "COMING", 1024)
    else:
        monkeypatch.setattr(print_pictures, "MOST", 1)
    here.db("INSERT INTO settings(key, value) VALUES ('print_pictures_keep', ?)", rule)
    i, j = here.add(ago(hours=5), photo=BLUE), here.add(ago(hours=2))
    k = other.add(ago(hours=2), picture=RED)
    for module, name in ((here, f"{i}-*-fin.jpg"), (other, f"{k}-*.png")):
        file, = (module.folder / "prints").glob(name)
        file.write_bytes(file.read_bytes() + bytes(30_000))
    assert share(here, first=False) == 0
    assert here.color(i, "photo") == BLUE and here.color(j) is None
    here.asked.clear()
    share(here, first=False)
    assert not [u for u in here.asked if "/picture" in u]  # pas téléchargée de nouveau toutes les dix minutes


def test_picture_damaged_for_good_is_asked_once(two, monkeypatch):
    here, other = two
    here.add(ago(days=9))
    j = other.add(ago(days=9), picture=RED)
    file, = (other.folder / "prints").glob(f"{j}-*.png")
    file.write_bytes(b"abc")
    share(here)
    here.asked.clear()
    share(here)
    assert here.asked == []


def test_pages_that_never_end_are_given_up(two, monkeypatch):
    here, _ = two
    here.add(ago(days=2))
    page = b'{"pending": [], "recent": [], "more": true, "prints": [{"id": 5, "ended_at": "2099-01-01T00:00:00"}]}'
    monkeypatch.setattr(print_sharing, "_read", lambda url, limit: page)
    assert share(here) == 0


def test_one_odd_print_does_not_block_the_others(two, monkeypatch):
    here, other = two
    i = here.add(ago(hours=2))
    other.add(ago(hours=2), picture=RED)
    real = print_sharing._read

    def read(url, limit):
        out = real(url, limit)
        return out.replace(b'"prints":[', b'"prints":[{"id":1,"manual":false,"ended_at":"2026-12-01T10:00:00+01:00"},{},') if "history" in url else out
    monkeypatch.setattr(print_sharing, "_read", read)
    assert share(here) == 1 and here.color(i) == RED


def note(module, i, text, score):
    assert module.client.put(f"/api/prints/{i}/note", json={"note": text, "score": score}).status_code == 200


def notes(module, i):
    p, = [p for p in module.client.get("/api/prints/history").json()["prints"] if p["id"] == i]
    return p["note"], p["score"]


def test_notes_come_only_where_none_are_written(two):
    here, other = two
    empty, written = here.add(ago(hours=2)), here.add(ago(hours=5))
    a, b = other.add(ago(hours=2)), other.add(ago(hours=5))
    note(here, written, "La mienne", None)
    note(other, a, "Buse à nettoyer", 7)
    note(other, b, "Celle de l'autre", 3)
    share(here)
    assert notes(here, empty) == ("Buse à nettoyer", 7) and notes(here, written) == ("La mienne", None)
    assert notes(other, b) == ("Celle de l'autre", 3)


def test_normal_module_never_takes_notes_from_the_beta(two):
    here, other = two
    i, j = here.add(ago(hours=2)), other.add(ago(hours=2), picture=RED)
    other.db("INSERT INTO print_notes(print_id, note, score) VALUES (?, 'Essai dans la bêta', 3)", j)
    assert share(here, first=False) == 1 and here.color(i) == RED  # l'image qui manquait, rien d'autre
    assert notes(here, i) == (None, None)


def test_erased_notes_do_not_come_back(two):
    here, other = two
    received, written = here.add(ago(hours=2)), here.add(ago(hours=5))
    note(other, other.add(ago(hours=2)), "Reçue", 7)
    note(other, other.add(ago(hours=5)), "Autre", 3)
    note(here, written, "La mienne", None)
    share(here)
    note(here, received, None, None)
    note(here, written, None, None)
    share(here)
    assert notes(here, received) == notes(here, written) == (None, None)


def test_notes_erased_while_the_other_module_is_stopped_do_not_come_back(two, monkeypatch):
    here, other = two
    i = here.add(ago(hours=2))
    note(other, other.add(ago(hours=2)), "Autre", 3)
    note(here, i, "La mienne", None)

    def stopped(url, limit):
        raise OSError("arrêté")
    with monkeypatch.context() as m:
        m.setattr(print_sharing, "_read", stopped)
        share(here)
    note(here, i, None, None)
    share(here)
    assert notes(here, i) == (None, None)


def test_notes_written_days_later_still_come(two):
    here, other = two
    i, j = here.add(ago(days=3)), other.add(ago(days=3))
    share(here)
    note(other, j, "Vu plus tard", None)
    share(here)
    assert notes(here, i) == ("Vu plus tard", None)


def test_grams_and_results_are_never_shared(two):
    here, other = two
    i, j = here.add(ago(hours=2)), other.add(ago(hours=2), status="retiree", picture=RED)
    other.db("INSERT INTO print_results(print_id, result) VALUES (?, 'ratee')", j)
    share(here)
    assert here.db("SELECT status FROM prints WHERE id = ?", i)[0][0] == "ignoree" and here.db("SELECT * FROM print_results") == []


def test_no_address_outside_home_assistant(tmp_path):
    assert print_sharing.share(tmp_path, None, True) == 0


def test_address_of_the_other_module(monkeypatch):
    monkeypatch.delenv("NORMAL_URL", raising=False)
    assert normal_module.other_address("filament_manager_beta", "a1b2c3d4-filament-manager-beta") == "http://a1b2c3d4-filament-manager:8099"
    assert normal_module.other_address("filament_manager", "a1b2c3d4-filament-manager") == "http://a1b2c3d4-filament-manager-beta:8099"
    assert normal_module.other_address("filament_manager", "mon-pc") is None
    assert normal_module.other_address("filament_manager_beta", "mon-pc") is None
