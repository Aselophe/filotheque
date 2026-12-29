"""Timelapse : une photo de la caméra à chaque nouvelle couche, puis la vidéo une fois l'impression finie (voir print_films).

Le suivi des impressions (prints) ne lit l'imprimante que toutes les trente secondes : ici, pendant une impression, on ne demande que la
couche, bien plus souvent. Rien n'est envoyé à l'imprimante."""
import io
import logging
import subprocess
import sys
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from pathlib import Path

from PIL import Image

from ..db import connect
from . import notify, print_films, print_pictures, prints
from .auto_backup import data_lock
from .ha_printers import ACTIVE, STATUS
from .print_photos import DARK

log = logging.getLogger(__name__)

EVERY_S, REST_S = 3, 15  # pendant une impression, et le reste du temps
RETRY_S = 30  # caméra muette, ou lumière éteinte
MOST = 1500  # photos par impression ; au-delà, une couche sur deux, sur trois…
FEWEST = 5
FEW = 3  # photos qu'un recul de la couche peut effacer : au-delà, l'impression est bien partie, et c'est le chiffre qui est faux
TRIES = 3
ENCODE_S = 3600
LOST_S = 3600  # photos sans impression suivie : gardées ce temps, une écriture est peut-être en cours
LAYERS = "{{ layers | map('states') | list | to_json }}"

_trouble: dict[str, str | None] = {}  # { marque : « noir », « camera », « plein » } depuis la dernière photo
_wait: dict[str, float] = {}  # { marque : pas de nouvel essai avant }
_back: dict[str, int] = {}  # { marque : couche plus basse, vue une fois }
_failed: dict[str, int] = {}  # { dossier : essais ratés }
_busy: dict[str, Future] = {}  # { marque : photo en route }
_pool = ThreadPoolExecutor(8, thread_name_prefix="timelapse")


def forget() -> None:
    for memory in (_trouble, _wait, _back, _failed, _busy):
        memory.clear()


def _layer(entities: list[str], status: str) -> tuple[int, int] | None:
    """(couche en cours, nombre de couches) ; None si l'imprimante ne le dit pas, n'a pas commencé, ou vient de finir."""
    try:
        found = notify.call("POST", "template", {"template": LAYERS, "variables": {"layers": [*entities, status]}})
        current, total = sorted(int(n) for n in found[:2])
        if STATUS.get(str(found[2]).lower()) not in ACTIVE:  # la pièce a pu être retirée
            return None
    except (*notify.UNREACHABLE, TypeError, KeyError, IndexError):
        return None
    return (current, total) if current > 0 else None


def _dark(photo: bytes) -> bool:
    with Image.open(io.BytesIO(photo)) as img:
        return img.convert("L").getextrema()[1] < DARK


def _shoot(data_dir: Path, mark: str, entities: list[str], status: str, camera: str) -> None:
    """Prend la photo de la couche en cours, si elle est nouvelle."""
    found = _layer(entities, status)
    if found is None:
        return
    current, total = found
    folder = print_films.shots_dir(data_dir, mark)
    taken = sorted(folder.glob("*.jpg"))
    last = int(taken[-1].stem) if taken else 0
    if current < last:
        if len(taken) > FEW:
            return
        if _back.get(mark) is None or current < _back[mark]:
            _back[mark] = current
            return
        for f in taken:  # couche restée de l'impression d'avant
            if int(f.stem) > current:
                f.unlink(missing_ok=True)
    _back.pop(mark, None)
    if (folder / f"{current:06d}.jpg").exists() or current % (total // (MOST + 1) + 1) or time.monotonic() < _wait.get(mark, 0):
        return
    if not print_films.room(data_dir):
        _trouble[mark] = "plein"
        return
    folder.mkdir(parents=True, exist_ok=True)  # avant la photo : si l'impression finit pendant ce temps, le dossier part avec elle
    photo = print_pictures.camera_still(camera)
    if photo is None:
        _trouble[mark], _wait[mark] = "camera", time.monotonic() + RETRY_S
        return
    if _dark(photo):
        _trouble[mark], _wait[mark] = "noir", time.monotonic() + RETRY_S
        return
    tmp = folder / "photo.tmp"
    try:
        tmp.write_bytes(photo)
        tmp.replace(folder / f"{current:06d}.jpg")
    except FileNotFoundError:  # finie entre-temps
        return
    _trouble[mark] = None


def _printing(conn, data_dir: Path) -> list[tuple]:
    """[(imprimante, marque, capteurs de couche, capteur d'état, caméra)] des impressions en cours ; vides si elle ne les donne pas."""
    return [(p, s["seen"]["film"], s["now"].get("layer_from"), s["now"]["sensors"]["state"], s["now"].get("camera"))
            for p, s in prints.printing(conn, data_dir) if s["seen"].get("film")]


def tick(data_dir: Path) -> float:
    """Un coup d'œil à chaque impression en cours ; renvoie le temps à attendre avant le prochain."""
    conn = connect(Path(data_dir))
    try:
        on = print_films.choices(conn)[print_films.ON_KEY] == "oui" and notify.available()
        found = [f for f in _printing(conn, data_dir) if f[2] and f[4]] if on else []
    finally:
        conn.close()
    if not found:
        return REST_S
    for _, mark, *of in found:
        if mark not in _busy:
            _busy[mark] = _pool.submit(_shoot, data_dir, mark, *of)
    wait(_busy.values(), timeout=EVERY_S)  # une caméra lente ne retarde pas l'autre imprimante
    for mark in [m for m, work in _busy.items() if work.done()]:
        if error := _busy.pop(mark).exception():  # une photo en moins n'empêche pas la suivante
            log.error("Timelapse : photo non gardée", exc_info=error)
    return EVERY_S


def now(conn, data_dir: Path) -> list[dict]:
    """Impressions en cours : { printer, shots, trouble }. `trouble` : ce qui empêche de prendre des photos (voir _trouble), ou
    « sans_camera », « sans_couche » si Home Assistant ne les donne pas."""
    return [{"printer": p["name"], "shots": len(list(print_films.shots_dir(data_dir, mark).glob("*.jpg"))),
             "trouble": "sans_camera" if not camera else "sans_couche" if not layers else _trouble.get(mark)}
            for p, mark, layers, _, camera in _printing(conn, data_dir)]


# ---------- Vidéo ----------

def _encode(source: Path, target: Path) -> bool:
    try:
        done = subprocess.run([sys.executable, "-m", "app.services.film_maker", str(source.resolve()), str(target.resolve())],
                              cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=ENCODE_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("Timelapse : vidéo non faite (%s)", type(e).__name__)
        return False
    if done.returncode:
        log.warning("Timelapse : vidéo non faite\n%s", done.stderr[-2000:])
    return done.returncode == 0


def make(data_dir: Path) -> int:
    """Fait les vidéos qui attendent ; renvoie leur nombre."""
    count = 0
    _forgotten(data_dir)
    for source in print_films.folders(data_dir):
        if len(list(source.glob("*.jpg"))) < FEWEST:
            print_films.erase(source)
            continue
        if not print_films.room_for_film(data_dir):
            break
        tmp = source.with_name("video.tmp")
        try:
            done = _encode(source, tmp)
            with data_lock:
                if not source.is_dir():  # données remplacées entre-temps : l'impression a un autre numéro, on recommence
                    continue
                if done:
                    tmp.replace(source.with_name(f"{source.name}.mp4"))
                    count += 1
                else:
                    _failed[source.name] = _failed.get(source.name, 0) + 1
                if done or _failed[source.name] >= TRIES:
                    print_films.erase(source)
                    _failed.pop(source.name, None)
        finally:
            tmp.unlink(missing_ok=True)
    if count:
        print_films.clean_now(data_dir)
    return count


def _forgotten(data_dir: Path) -> None:
    """Photos en cours d'une impression qui n'est plus suivie."""
    marks = prints.films(data_dir)
    for folder in print_films.shots_dir(data_dir, "x").parent.glob("en-cours-*"):
        try:
            old = time.time() - folder.stat().st_mtime > LOST_S
        except FileNotFoundError:  # finie à l'instant
            continue
        if old and folder.name.removeprefix("en-cours-") not in marks:
            print_films.erase(folder)
