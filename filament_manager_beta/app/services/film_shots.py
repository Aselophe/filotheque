"""Timelapse : une photo de la caméra à chaque nouvelle couche, puis la vidéo une fois l'impression finie (voir print_films).

Le suivi des impressions (prints) ne lit l'imprimante que toutes les trente secondes : ici, pendant une impression, on ne demande que la
couche, bien plus souvent. Rien n'est envoyé à l'imprimante."""
import io
import logging
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from ..db import connect
from . import notify, print_films, print_pictures, prints
from .auto_backup import data_lock
from .print_photos import DARK

log = logging.getLogger(__name__)

EVERY_S, REST_S = 3, 15  # pendant une impression, et le reste du temps
RETRY_S = 30  # caméra muette
MOST = 1500  # photos par impression ; au-delà, une couche sur deux, sur trois…
FEWEST = 5
TRIES = 3
ENCODE_S = 3600
LOST_S = 3600  # photos sans impression suivie : gardées ce temps, une écriture est peut-être en cours
LAYERS = "{{ layers | map('states') | list | to_json }}"

_trouble: dict[str, str | None] = {}  # { marque : « noir », « camera », « plein » } depuis la dernière photo
_wait: dict[str, float] = {}  # { marque : pas de nouvel essai avant }
_back: dict[str, int] = {}  # { marque : couche plus basse, vue une fois }
_failed: dict[str, int] = {}  # { dossier : essais ratés }


def forget() -> None:
    for memory in (_trouble, _wait, _back, _failed):
        memory.clear()


def _layer(entities: list[str]) -> tuple[int, int] | None:
    """(couche en cours, nombre de couches) ; None si l'imprimante ne le dit pas, ou n'a pas commencé."""
    try:
        found = notify.call("POST", "template", {"template": LAYERS, "variables": {"layers": entities}})
        current, total = sorted(int(n) for n in found)
    except (*notify.UNREACHABLE, TypeError):
        return None
    return (current, total) if current > 0 else None


def _dark(photo: bytes) -> bool:
    with Image.open(io.BytesIO(photo)) as img:
        return img.convert("L").getextrema()[1] < DARK


def _shoot(data_dir: Path, mark: str, entities: list[str], camera: str) -> None:
    """Prend la photo de la couche en cours, si elle est nouvelle."""
    found = _layer(entities)
    if found is None:
        return
    current, total = found
    folder = print_films.shots_dir(data_dir, mark)
    taken = sorted(folder.glob("*.jpg"))
    last = int(taken[-1].stem) if taken else 0
    if current < last:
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
        _trouble[mark] = "noir"
        return
    tmp = folder / "photo.tmp"
    try:
        tmp.write_bytes(photo)
        tmp.replace(folder / f"{current:06d}.jpg")
    except FileNotFoundError:  # finie entre-temps
        return
    _trouble[mark] = None


def _printing(conn, data_dir: Path) -> list[tuple]:
    """[(imprimante, marque, capteurs de couche, caméra)] des impressions à filmer."""
    return [(p, s["seen"]["film"], s["now"]["layer_from"], s["now"]["camera"]) for p, s in prints.printing(conn, data_dir)
            if s["seen"].get("film") and s["now"].get("layer_from") and s["now"].get("camera")]


def tick(data_dir: Path) -> float:
    """Un coup d'œil à chaque impression en cours ; renvoie le temps à attendre avant le prochain."""
    conn = connect(Path(data_dir))
    try:
        on = print_films.choices(conn)[print_films.ON_KEY] == "oui" and notify.available()
        found = _printing(conn, data_dir) if on else []
    finally:
        conn.close()
    if not found:
        return REST_S
    with ThreadPoolExecutor(len(found)) as pool:  # une caméra lente ne retarde pas l'autre imprimante
        for work in [pool.submit(_shoot, data_dir, *of) for _, *of in found]:
            try:
                work.result()
            except Exception:  # une photo en moins n'empêche pas la suivante
                log.exception("Timelapse : photo non gardée")
    return EVERY_S


def now(conn, data_dir: Path) -> list[dict]:
    """Impressions filmées en ce moment : { printer, shots, trouble }."""
    return [{"printer": p["name"], "shots": len(list(print_films.shots_dir(data_dir, mark).glob("*.jpg"))), "trouble": _trouble.get(mark)}
            for p, mark, *_ in _printing(conn, data_dir)]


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
        if not print_films.room(data_dir):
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
