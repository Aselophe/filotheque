"""Timelapse : une photo par couche, la vidéo, et celles qu'on garde."""
import io
import threading
import time

import pytest

from conftest import ADDON_DIR

if not (ADDON_DIR / "app" / "services" / "print_films.py").is_file():
    pytest.skip("module sans timelapse", allow_module_level=True)

from app.db import connect  # noqa: E402
from app.services import film_shots, normal_copy, print_films, print_pictures, print_retention, print_sharing, prints as watcher  # noqa: E402
from ha_sensors import OTHER, media, progress_details, sensors  # noqa: E402
from test_prints import CAMERA, drawing, first_printer, follow, get, ha, history, prints, watch  # noqa: E402,F401  (fixtures)

GREY, URL = (90, 90, 90), "/api/prints/timelapse"


def running(layer, total=8, name="Casque", progress=50, **of):
    return sensors("running", progress, 40, name=name) + progress_details((layer, total)) + media(**of)


def over(status="finish", name="Casque", total=8):
    return sensors(status, 100 if status == "finish" else 50, 40, name=name) + progress_details((total, total)) + media()


def choose(client, **body):
    r = client.put(URL, json={"confirmed": 1000, **body})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def film(client, ha, follow, monkeypatch):
    """Timelapse allumé, caméra qui répond ; `film(couche)` = l'imprimante passe à cette couche."""
    ha.files[CAMERA] = drawing((1280, 720), GREY, "RGB")
    choose(client, on=True)
    film_shots.forget()

    def layer(n, **more):
        ha.rows = running(n, **more)
        return film_shots.tick(client.data_dir)
    return layer


def shots(client, pattern="en-cours-*"):
    return sorted(int(f.stem) for f in (client.data_dir / "timelapses").glob(f"{pattern}/*.jpg"))


def files(client):
    folder = client.data_dir / "timelapses"
    return sorted(f.name for f in folder.iterdir()) if folder.is_dir() else []


def printed(client, follow, film, layers=6, name="Casque"):
    follow(running(1, name=name))
    for n in range(1, layers + 1):
        film(n, name=name)
    follow(over(name=name))
    return prints(client)[0]


# ---------- Photos ----------

def test_off_at_first(client, ha, follow):
    s = get(client, URL)
    assert (s["on"], s["count"], s["mb"], s["films"], s["now"]) == (False, "10", "500", {"count": 0, "bytes": 0}, [])
    follow(running(1))
    ha.asked.clear()
    film_shots.tick(client.data_dir)
    assert ha.asked == [] and files(client) == []


def test_one_photo_per_layer(client, follow, film):
    follow(running(1))
    assert film(1) == film_shots.EVERY_S
    film(1)
    film(2)
    film(4)
    assert shots(client) == [1, 2, 4]
    assert get(client, URL)["now"] == [{"printer": get(client, "/api/printers")[0]["name"], "shots": 3, "trouble": None}]


def test_rests_when_nothing_prints(client, ha, follow, film):
    follow(over())
    ha.asked.clear()
    assert film(3) == film_shots.REST_S and ha.asked == []


@pytest.mark.parametrize("layer", [0, "unavailable", "unknown"])
def test_layer_not_known_takes_nothing(client, follow, film, layer):
    follow(running(1))
    film(layer)
    assert shots(client) == []


def test_layer_left_by_the_print_before(client, follow, film):
    """Au départ, l'imprimante montre parfois encore la dernière couche de l'impression d'avant."""
    follow(running(1))
    film(8)
    film(1)
    assert shots(client) == [8]  # un seul recul : peut-être un chiffre de passage
    film(1)
    film(2)
    assert shots(client) == [1, 2]


def test_dark_photo_is_not_kept_and_said(client, ha, follow, film):
    ha.files[CAMERA] = drawing((1280, 720), (3, 3, 3), "RGB")
    follow(running(1))
    film(1)
    assert shots(client) == [] and get(client, URL)["now"][0]["trouble"] == "noir"


def test_silent_camera_is_left_alone_for_a_while(client, ha, follow, film, monkeypatch):
    del ha.files[CAMERA]
    follow(running(1))
    film(1)
    film(1)
    assert [a[0] for a in ha.asked].count(CAMERA) == 1 and get(client, URL)["now"][0]["trouble"] == "camera"
    now = time.monotonic()
    monkeypatch.setattr(film_shots.time, "monotonic", lambda: now + 40)
    ha.files[CAMERA] = drawing((1280, 720), GREY, "RGB")
    film(2)
    assert shots(client) == [2] and get(client, URL)["now"][0]["trouble"] is None


def test_full_disk_stops_the_photos(client, follow, film, monkeypatch):
    monkeypatch.setattr(print_films, "FREE_BYTES", 1 << 60)
    follow(running(1))
    film(1)
    assert shots(client) == [] and get(client, URL)["now"][0]["trouble"] == "plein"


def test_very_tall_print_skips_layers(client, follow, film, monkeypatch):
    monkeypatch.setattr(film_shots, "MOST", 4)
    follow(running(1))
    for n in range(1, 9):
        film(n)
    assert shots(client) == [2, 4, 6, 8]


def test_dark_print_does_not_ask_the_camera_all_the_time(client, ha, follow, film):
    ha.files[CAMERA] = drawing((1280, 720), (3, 3, 3), "RGB")
    follow(running(1))
    for _ in range(3):
        film(1)
    assert [a[0] for a in ha.asked].count(CAMERA) == 1


def test_layer_that_falls_late_erases_nothing(client, follow, film):
    """Chiffre faux d'un capteur au milieu de l'impression."""
    follow(running(1))
    for n in (1, 2, 3, 4, 5, 6, 1, 1, 1, 7):
        film(n)
    assert shots(client) == [1, 2, 3, 4, 5, 6, 7]


def test_no_photo_once_the_print_is_over(client, ha, follow, film):
    """La pièce a pu être retirée ; le suivi, lui, ne l'a pas encore vue finir."""
    follow(running(7))
    film(7)
    ha.rows = over()
    film_shots.tick(client.data_dir)
    assert shots(client) == [7]


@pytest.mark.parametrize("rows,trouble", [(running(1, camera="unavailable"), "sans_camera"), (sensors("running", 50, 40) + media(), "sans_couche")])
def test_missing_camera_or_layer_is_said(client, follow, film, rows, trouble):
    follow(rows)
    assert film_shots.tick(client.data_dir) == film_shots.REST_S
    assert [(n["shots"], n["trouble"]) for n in get(client, URL)["now"]] == [(0, trouble)]


# ---------- À qui sont les photos ----------

def test_photos_go_to_their_print(client, follow, film):
    p = printed(client, follow, film)
    assert shots(client) == [] and shots(client, f"{p['id']}-*") == [1, 2, 3, 4, 5, 6]
    assert p["timelapse"] == {"url": None, "bytes": None}  # en préparation
    follow(running(1, name="Vase", progress=1))
    film(1, name="Vase", progress=1)
    assert shots(client) == [1]


def test_print_that_printed_nothing_leaves_no_photos(client, follow, film):
    follow(running(1, progress=0))
    film(1, progress=0)
    follow(sensors("failed", 0, 40, name="Casque") + progress_details((1, 8)) + media())
    assert files(client) == [] and history(client)["prints"] == []


def test_end_seen_while_the_camera_answers(client, ha, follow, film, monkeypatch):
    follow(running(1))
    film(1)
    still = print_pictures.camera_still(CAMERA.split("/")[-1])

    def slow(entity):
        follow(over())
        return still
    monkeypatch.setattr(print_pictures, "camera_still", slow)
    film(2)
    assert shots(client) == [] and shots(client, "[0-9]*") == [1]


# ---------- Vidéo ----------

def test_video_is_made_seen_and_downloaded(client, follow, film):
    av = pytest.importorskip("av")
    p = printed(client, follow, film)
    assert film_shots.make(client.data_dir) == 1 and len(files(client)) == 1
    t = prints(client)[0]["timelapse"]
    r = client.get("/" + t["url"])
    assert r.headers["content-type"] == "video/mp4" and len(r.content) == t["bytes"]
    with av.open(io.BytesIO(r.content)) as v:
        s = v.streams.video[0]
        frames = sum(1 for _ in v.decode(s))
        assert (s.codec_context.name, s.codec_context.pix_fmt, s.codec_context.width, s.codec_context.height) == ("h264", "yuv420p", 1280, 720)
        assert frames == 6 + 2 * s.average_rate
    part = client.get("/" + t["url"], headers={"Range": "bytes=0-99"})  # demandé par iPhone
    assert part.status_code == 206 and len(part.content) == 100
    name = client.get("/" + t["url"] + "&download=1").headers["content-disposition"]
    assert name.startswith("attachment") and "Casque" in name and ".mp4" in name
    assert get(client, URL)["films"] == {"count": 1, "bytes": t["bytes"]} and p["id"]


def test_photos_of_different_sizes(client, ha, follow, film):
    pytest.importorskip("av")
    follow(running(1))
    for n in range(1, 7):
        ha.files[CAMERA] = drawing((1280, 720) if n < 4 else (639, 481), GREY, "RGB")
        film(n)
    follow(over())
    assert film_shots.make(client.data_dir) == 1


def test_photo_cut_short_by_a_power_failure(client, follow, film):
    pytest.importorskip("av")
    printed(client, follow, film, layers=7)
    for name in ("000001.jpg", "000007.jpg"):
        next((client.data_dir / "timelapses").glob(f"*/{name}")).write_bytes(b"coupe")
    assert film_shots.make(client.data_dir) == 1


def test_video_is_still_made_when_photos_filled_the_disk(client, follow, film, monkeypatch):
    printed(client, follow, film)
    monkeypatch.setattr(film_shots, "_encode", lambda source, target: bool(target.write_bytes(b"video")))
    monkeypatch.setattr(print_films, "FREE_BYTES", 1 << 60)
    assert film_shots.make(client.data_dir) == 1


def test_too_few_photos_make_no_video(client, follow, film):
    printed(client, follow, film, layers=4)
    assert film_shots.make(client.data_dir) == 0 and files(client) == [] and prints(client)[0]["timelapse"] is None


def test_video_that_fails_is_given_up_after_three_tries(client, follow, film, monkeypatch):
    printed(client, follow, film)
    monkeypatch.setattr(film_shots, "_encode", lambda *a: False)
    for left in (1, 1, 0):
        assert film_shots.make(client.data_dir) == 0 and len(files(client)) == left


def test_data_replaced_while_the_video_is_made(client, follow, film, monkeypatch):
    """La copie du module normal renumérote les impressions pendant la fabrication."""
    printed(client, follow, film)
    folder = next((client.data_dir / "timelapses").iterdir())

    def slow(source, target):
        target.write_bytes(b"video")
        folder.rename(folder.with_name("77-20260101100000"))
        return True
    monkeypatch.setattr(film_shots, "_encode", slow)
    monkeypatch.setattr(print_pictures, "just_restored", lambda d: True)
    assert film_shots.make(client.data_dir) == 0 and files(client) == ["77-20260101100000"]


# ---------- Lesquelles garder ----------

def video(client, print_id, size):
    conn = connect(client.data_dir)
    p = conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,)).fetchone()
    conn.close()
    f = print_films.film_file(client.data_dir, p)
    f.parent.mkdir(exist_ok=True)
    f.write_bytes(b"x" * size)


def notes(client, n, size=1000):
    """`n` impressions avec leur vidéo, la plus ancienne d'abord."""
    from test_failed_prints import note
    from test_prints import spool
    s = spool(client)
    ids = [note(client, (s, 5), name=f"P{i}") for i in range(n)]
    for i in ids:
        video(client, i, size)
    return ids


def with_film(client):
    return [p["id"] for p in history(client)["prints"] if p["timelapse"]]


def test_number_kept(client):
    ids = notes(client, 7)
    s = get(client, URL)
    assert s["count_erases"]["5"] == {"count": 2, "bytes": 2000} and s["count_erases"]["10"]["count"] == 0
    r = client.put(URL, json={"count": "5", "confirmed": 0})
    assert r.status_code == 409 and len(with_film(client)) == 7
    assert choose(client, count="5")["films"] == {"count": 5, "bytes": 5000}
    assert with_film(client) == ids[:1:-1]


def test_space_kept(client, monkeypatch):
    monkeypatch.setattr(print_films, "MB", 10)
    ids = notes(client, 4, size=1500)
    assert get(client, URL)["mb_erases"]["200"] == {"count": 3, "bytes": 4500}
    choose(client, mb="200", count="toutes")
    assert with_film(client) == ids[-1:]


def test_all_erased_on_demand(client):
    notes(client, 2)
    assert client.delete(f"{URL}/videos?confirmed=1").status_code == 409
    assert client.delete(f"{URL}/videos?confirmed=2").json()["films"]["count"] == 0
    assert with_film(client) == [] and len(history(client)["prints"]) == 2


@pytest.mark.parametrize("body", [{"count": "3"}, {"mb": "1"}, {"autre": 1}])
def test_unknown_choice_refused(client, body):
    assert client.put(URL, json=body).status_code in (400, 422)


def test_erased_history_takes_its_videos(client, monkeypatch):
    notes(client, 1)
    monkeypatch.setattr(print_pictures, "_today", lambda: print_pictures.date(2099, 1, 1))
    assert client.put("/api/prints/storage", json={"history": "1", "confirmed": 10}).status_code == 200
    assert files(client) == []


def test_clearing_pictures_leaves_videos(client):
    notes(client, 1)
    assert client.delete("/api/prints/storage/pictures?confirmed=0").status_code == 200
    assert len(with_film(client)) == 1


# ---------- Copie, restauration, redémarrage ----------

def test_restored_backup_keeps_the_choices_and_the_videos(client):
    choose(client, on=True, count="20", mb="1000")
    archive = client.get("/api/backup").content
    choose(client, count="5", mb="200")
    notes(client, 1)
    r = client.post("/api/backup", files={"file": ("s.zip", archive, "application/zip")})
    assert r.status_code == 200, r.text
    s = get(client, URL)
    assert (s["on"], s["count"], s["mb"]) == (True, "5", "200")
    conn = connect(client.data_dir)
    print_films.clean(conn, client.data_dir)
    conn.close()
    assert len(files(client)) == 1  # sans impression pour l'instant : revenir en arrière la retrouve


def orphans(client, n):
    """Vidéos dont l'impression n'est plus là, après une restauration."""
    ids = notes(client, n)
    conn = connect(client.data_dir)
    conn.execute("DELETE FROM prints")
    conn.commit()
    conn.close()
    print_pictures.restored(client.data_dir)
    return ids


def test_videos_left_by_a_restore_are_counted_and_announced(client):
    orphans(client, 7)
    s = get(client, URL)
    assert s["films"]["count"] == 7 and s["count_erases"]["5"]["count"] == 2
    assert client.put(URL, json={"count": "5"}).status_code == 409
    assert client.delete(f"{URL}/videos?confirmed=0").status_code == 409


def test_videos_left_by_a_restore_go_away_in_the_end(client):
    orphans(client, 2)
    print_retention.apply(client.data_dir)
    assert len(files(client)) == 2
    (client.data_dir / "prints" / print_pictures.RESTORED).unlink()
    print_retention.apply(client.data_dir)
    assert files(client) == []


def test_videos_follow_their_print_when_numbers_change(client, follow, film):
    """« Copier les données » : la même impression a un autre numéro."""
    p = printed(client, follow, film)
    video(client, p["id"], 10)
    old = {f for f in files(client)}
    conn = connect(client.data_dir)
    from app.routers.backup import keep_safety_copy
    keep_safety_copy(conn, client.data_dir)
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("UPDATE prints SET id = 500 WHERE id = ?", (p["id"],))
    conn.commit()
    print_sharing.adopt(conn, client.data_dir)
    conn.close()
    assert len(old) == 2 and all(f.startswith("500-") for f in files(client)) and len(files(client)) == 2


def test_choices_are_not_entries_for_the_nightly_copy(client):
    before = normal_copy._settings(client.data_dir)
    choose(client, on=True, count="5")
    assert normal_copy._settings(client.data_dir) == before
    normal_copy.entered(client.data_dir, "PUT", URL)
    assert normal_copy._load(client.data_dir)["entries"] == 0


def test_photos_of_a_forgotten_print_are_erased(client, follow, film, monkeypatch):
    follow(running(1))
    film(1)
    (client.data_dir / watcher.STATE_FILE).unlink()  # sauvegarde restaurée
    film_shots.make(client.data_dir)
    assert len(files(client)) == 1  # peut-être une écriture en cours : attendre
    monkeypatch.setattr(film_shots, "LOST_S", -1)
    film_shots.make(client.data_dir)
    assert files(client) == []


def test_two_printers_each_have_their_photos(client, ha, follow, film):
    second = client.post("/api/printers", json={"name": "Autre", "external": 1, "ams4": 0, "ams1": 0}).json()
    watch(client, OTHER, second["id"])
    mine = running(1)
    theirs = [{**r, "device": OTHER, "entity": r["entity"].replace(".", ".b_")} for r in running(3)]
    ha.files[CAMERA.replace("camera.", "camera.b_")] = drawing((1280, 720), GREY, "RGB")
    follow(mine + theirs)
    film_shots.tick(client.data_dir)
    assert shots(client) == [1, 3] and len(files(client)) == 2


def test_slow_camera_does_not_hold_the_other_printer(client, ha, follow, film, monkeypatch):
    second = client.post("/api/printers", json={"name": "Autre", "external": 1, "ams4": 0, "ams1": 0}).json()
    watch(client, OTHER, second["id"])
    rows = lambda n: running(n) + [{**r, "device": OTHER, "entity": r["entity"].replace(".", ".b_")} for r in running(n)]
    free, photo = threading.Event(), drawing((640, 360), GREY, "RGB")
    monkeypatch.setattr(print_pictures, "camera_still", lambda e: photo if ".b_" in e or free.wait(10) else None)
    monkeypatch.setattr(film_shots, "EVERY_S", 0.3)
    follow(rows(1))
    begun = time.monotonic()
    for n in (1, 2, 3):
        ha.rows = rows(n)
        film_shots.tick(client.data_dir)
    assert shots(client) == [1, 2, 3] and time.monotonic() - begun < 5  # celles de l'autre
    free.set()
