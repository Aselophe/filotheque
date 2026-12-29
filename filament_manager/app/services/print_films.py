"""Timelapses des impressions : où ils sont, lesquels garder, et les choix de Paramètres > Timelapse.

Fichiers de DATA_DIR/timelapses : `en-cours-<marque>/<couche>.jpg` pendant l'impression, `<impression>-<date de fin>/` en attendant la
vidéo, puis `<impression>-<date de fin>.mp4`. Les photos sont prises et la vidéo faite par film_shots."""
import re
import shutil
from pathlib import Path

from ..db import connect
from ..errors import Conflict
from . import print_pictures
from .auto_backup import data_lock

ON_KEY, COUNT_KEY, MB_KEY = KEYS = ("timelapse", "timelapse_count", "timelapse_mb")
COUNTS = {"5": 5, "10": 10, "20": 20, "50": 50, "toutes": None}  # vidéos gardées
SPACES = {"200": 200, "500": 500, "1000": 1000, "2000": 2000, "5000": 5000}  # Mo
DEFAULTS = {ON_KEY: "non", COUNT_KEY: "10", MB_KEY: "500"}
MB = 1024 * 1024
FREE_BYTES = 500 * MB  # pour prendre une photo, laissés libres sur le disque
FREE_FOR_FILM = 50 * MB  # pour faire la vidéo : elle est bien plus petite que les photos, qui partent ensuite
CHANGED = "Il y a maintenant plus à effacer que ce qui était annoncé : vérifiez, puis recommencez"


def _dir(data_dir: Path) -> Path:
    return Path(data_dir) / "timelapses"


def _stem(p) -> str:
    return print_pictures.print_file(Path(), p).stem


def shots_dir(data_dir: Path, mark: str) -> Path:
    """Photos de l'impression en cours ; `mark` : sa marque (voir prints._look)."""
    return _dir(data_dir) / f"en-cours-{mark}"


def waiting_dir(data_dir: Path, p) -> Path:
    """Photos d'une impression finie, dont la vidéo n'est pas encore faite."""
    return _dir(data_dir) / _stem(p)


def film_file(data_dir: Path, p) -> Path:
    return _dir(data_dir) / f"{_stem(p)}.mp4"


def out(data_dir: Path, p) -> dict | None:
    """{ url, bytes } ; vides tant que la vidéo se prépare ; None s'il n'y en a pas."""
    try:
        stat = film_file(data_dir, p).stat()
    except FileNotFoundError:
        return {"url": None, "bytes": None} if waiting_dir(data_dir, p).is_dir() else None
    return {"url": f"api/prints/{p['id']}/timelapse?v={_stem(p)}-{stat.st_mtime_ns}", "bytes": stat.st_size}


def ended(conn, data_dir: Path, mark: str, print_id: int | None) -> None:
    """L'impression de cette marque est finie : ses photos vont à l'impression enregistrée, ou sont effacées s'il n'y en a pas."""
    shots = shots_dir(data_dir, mark)
    if not shots.is_dir():
        return
    p = print_id and conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,)).fetchone()
    if p:
        shots.rename(waiting_dir(data_dir, p))
    else:
        shutil.rmtree(shots, ignore_errors=True)


def folders(data_dir: Path) -> list[Path]:
    """Photos qui attendent leur vidéo."""
    return sorted(f for f in _dir(data_dir).glob("[0-9]*-*") if f.is_dir())


def room(data_dir: Path) -> bool:
    return shutil.disk_usage(data_dir).free > FREE_BYTES


def room_for_film(data_dir: Path) -> bool:
    return shutil.disk_usage(data_dir).free > FREE_FOR_FILM


# ---------- Choix, et lesquelles garder ----------

def choices(conn) -> dict[str, str]:
    """Choix enregistrés ; ceux de départ s'ils ne l'ont jamais été, ou s'ils sont inconnus de cette version."""
    known = {ON_KEY: ("oui", "non"), COUNT_KEY: COUNTS, MB_KEY: SPACES}
    found = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings WHERE key IN (?, ?, ?)", KEYS)}
    return {k: found[k] if found.get(k) in known[k] else DEFAULTS[k] for k in KEYS}


def _films(conn, data_dir: Path) -> tuple[list[tuple[Path, int]], list[Path]]:
    """[(vidéo, taille)], la plus récente d'abord, et ce qui n'est plus à aucune impression, vidéos ou photos. Après une restauration,
    les vidéos sans impression comptent aussi, en dernier : revenir en arrière les retrouverait."""
    files = {f.name: f for f in _dir(data_dir).glob("[0-9]*-*") if f.is_dir() or re.fullmatch(r"\d+-\d+\.mp4", f.name)}
    found = []
    for p in conn.execute("SELECT * FROM prints ORDER BY id DESC").fetchall():
        files.pop(_stem(p), None)
        if f := files.pop(f"{_stem(p)}.mp4", None):
            found.append((f, print_pictures.size(f)))
    lost = sorted(files.values())
    if print_pictures.just_restored(data_dir):
        found += [(f, print_pictures.size(f)) for f in lost if f.suffix]
        lost = []
    return found, lost


def _gone(films: list[tuple[Path, int]], count: str, mb: str) -> list[tuple[Path, int]]:
    """Celles que ces choix ne gardent pas : les plus anciennes."""
    room, kept = SPACES[mb] * MB, 0
    for i, (_, size) in enumerate(films):
        room -= size
        if room < 0 or i == COUNTS[count]:
            break
        kept += 1
    return films[kept:]


def _weight(films: list[tuple[Path, int]]) -> dict:
    return {"count": len(films), "bytes": sum(size for _, size in films)}


def clean(conn, data_dir: Path) -> None:
    """Efface ce que les choix ne gardent pas. `data_lock` déjà pris."""
    now = choices(conn)
    films, lost = _films(conn, data_dir)
    for f, _ in _gone(films, now[COUNT_KEY], now[MB_KEY]):
        f.unlink(missing_ok=True)
    for f in lost:
        erase(f)


def erase(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)


def forget(data_dir: Path, p) -> None:
    """Cette impression est effacée de l'historique."""
    erase(film_file(data_dir, p))
    erase(waiting_dir(data_dir, p))


def state(conn, data_dir: Path) -> dict:
    """Choix, place prise, et ce que chaque choix effacerait maintenant."""
    now, (films, _) = choices(conn), _films(conn, data_dir)
    return {"on": now[ON_KEY] == "oui", "count": now[COUNT_KEY], "mb": now[MB_KEY], "films": _weight(films),
            "count_erases": {c: _weight(_gone(films, c, now[MB_KEY])) for c in COUNTS},
            "mb_erases": {m: _weight(_gone(films, now[COUNT_KEY], m)) for m in SPACES}}


def choose(conn, data_dir: Path, on: bool | None, count: str | None, mb: str | None, confirmed: int) -> None:
    """Enregistre les choix donnés et les applique tout de suite. `confirmed` : nombre de vidéos que la personne a accepté d'effacer."""
    with data_lock:
        now = choices(conn)
        values = {ON_KEY: None if on is None else "oui" if on else "non", COUNT_KEY: count, MB_KEY: mb}
        if (count or mb) and len(_gone(_films(conn, data_dir)[0], count or now[COUNT_KEY], mb or now[MB_KEY])) > confirmed:
            raise Conflict(CHANGED)
        for key, value in values.items():
            if value is not None:
                conn.execute("INSERT INTO settings(key, value) VALUES (?, ?)"
                             " ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
        conn.commit()
        clean(conn, data_dir)


def clear(conn, data_dir: Path, confirmed: int) -> None:
    """Efface toutes les vidéos ; pas les photos de l'impression en cours, ni celles dont la vidéo se prépare."""
    with data_lock:
        films, lost = _films(conn, data_dir)
        if len(films) > confirmed:
            raise Conflict(CHANGED)
        for f in [f for f, _ in films] + [f for f in lost if f.suffix]:
            f.unlink(missing_ok=True)


# ---------- Après une copie du module normal ----------

def lost_stems(conn, data_dir: Path) -> set[str]:
    known = {_stem(p) for p in conn.execute("SELECT * FROM prints").fetchall()}
    return {f.name.removesuffix(".mp4") for f in _dir(data_dir).glob("[0-9]*-*")} - known


def adopt(data_dir: Path, old_stem: str, p) -> None:
    """Rend à cette impression ce qu'elle avait sous un autre numéro. `data_lock` déjà pris."""
    for old, new in ((_dir(data_dir) / f"{old_stem}.mp4", film_file(data_dir, p)), (_dir(data_dir) / old_stem, waiting_dir(data_dir, p))):
        if old.exists() and not new.exists():
            old.rename(new)


def clean_now(data_dir: Path) -> None:
    with data_lock:
        conn = connect(Path(data_dir))
        try:
            clean(conn, data_dir)
        finally:
            conn.close()
