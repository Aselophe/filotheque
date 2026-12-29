"""Images des impressions communes au module normal et à la bêta : chacun copie chez lui celles de l'autre.

L'image du module normal prime. La bêta reprend aussi ses notes, sans remplacer celles déjà écrites ; jamais l'inverse : le module normal
ne reçoit que des images qui lui manquent, s'il reste de la place, et sa base ne change pas. L'autre module est seulement lu, et rien d'autre n'est repris : ni
grammes, ni résultats, ni bobines.
Chacun a sa copie, avec sa propre durée de conservation (voir print_pictures) : effacer d'un côté ne retire rien de l'autre."""
import http.client
import io
import json
import logging
import threading
import urllib.error
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image

from ..db import connect
from . import normal_module, print_films, print_notes, print_pictures
from .auto_backup import data_lock

log = logging.getLogger(__name__)
_last: dict[Path, dict] = {}
_one_pass = threading.Lock()  # après une copie, le partage peut croiser celui de toutes les dix minutes

SETTLED = "communes.json"  # noms des images déjà reçues, ou que l'autre n'a pas : plus redemandées ; de même pour les notes
SAME_END_S = 120  # les deux modules regardent l'imprimante chacun de leur côté
WAIT = timedelta(minutes=5)  # d'abord la photo prise ici
LATE = timedelta(days=1)  # au-delà, l'autre n'aura plus d'image s'il n'en a pas
LATE_NOTES = timedelta(days=7)  # des notes s'écrivent parfois plus tard
TIMEOUT_S = 20
MAX_LIST, MAX_IMAGE = 20 * 1024 * 1024, 10 * 1024 * 1024
KINDS = {"picture": (print_pictures.print_file, "PNG"), "photo": (print_pictures.photo_file, "JPEG")}


def _read(url: str, limit: int) -> bytes:
    with normal_module.open_url(url, TIMEOUT_S) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("réponse trop longue")
    return data


def _load(data_dir: Path) -> set[str]:
    try:
        return set(json.loads((data_dir / "prints" / SETTLED).read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return set()


def _save(data_dir: Path, names: set[str]) -> None:
    path = data_dir / "prints" / SETTLED
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(names)), encoding="utf-8")
    tmp.replace(path)


def _ago(delay: timedelta) -> str:
    return (datetime.now() - delay).strftime("%Y-%m-%dT%H:%M:%S")


def _notes_name(p) -> str:
    return f"{print_pictures.print_file(Path(), p).stem}-notes"


def _without_notes(conn, settled: set[str]) -> list:
    """Impressions sans notes ici, à demander. Celles qui en ont sont réglées : effacées plus tard, elles restent effacées."""
    noted = print_notes.all_notes(conn)
    prints = conn.execute("SELECT * FROM prints WHERE manual = 0 AND ended_at < ?", (_ago(WAIT),)).fetchall()
    settled |= {_notes_name(p) for p in prints if p["id"] in noted}
    return [p for p in prints if _notes_name(p) not in settled]


def _keep_notes(conn, p, other: dict) -> bool:
    """Note ici le texte et l'évaluation de l'autre, si rien n'est écrit ; faux s'il n'en a pas."""
    note, score = other["note"], other["score"]
    note = note if note and len(note) <= print_notes.MAX_TEXT else None
    score = score if type(score) is int and 1 <= score <= 10 else None
    if note is None and score is None:
        return False
    with data_lock:
        conn.execute("INSERT OR IGNORE INTO print_notes(print_id, note, score) SELECT id, ?, ? FROM prints WHERE id = ? AND ended_at = ?",
                     (note, score, p["id"], p["ended_at"]))
        conn.commit()
    return True


def _wanted(conn, data_dir: Path, settled: set[str], first: bool) -> list[tuple]:
    """[(impression, sorte)] à demander : celles que la durée de conservation garderait. `first` : l'image de l'autre prime."""
    since = print_pictures.cleared_at(data_dir)
    asked = {}
    for p in conn.execute("SELECT * FROM prints WHERE manual = 0 AND ended_at < ? AND ended_at > ?", (_ago(WAIT), since)).fetchall():
        for kind, (file, _) in KINDS.items():
            path = file(data_dir, p)
            if path.name not in settled and (first or not path.is_file()):
                asked[path] = (p, kind)
    if not asked:
        return []
    good = print_pictures.would_keep(conn, data_dir, set(asked))
    settled |= {f.name for f in asked.keys() - set(good)}  # effacées ici, ou le seront : même si la règle change ensuite
    return [asked[f] for f in good]


def _text(value) -> str | None:
    """Sans les demi-caractères que la base refuserait."""
    return value.encode("utf-8", "ignore").decode("utf-8") if isinstance(value, str) else None


def _entry(p) -> dict | None:
    """Une impression de l'autre module ; None si elle est notée à la main ou illisible."""
    try:
        at = datetime.fromisoformat(p["ended_at"])
        if p["manual"] or at.tzinfo is not None:
            return None
        return {"id": int(p["id"]), "name": p["name"], "printer": p["printer"], "at": at, "note": _text(p.get("note")), "score": p.get("score"),
                **{k: bool(p.get(k)) for k in KINDS}}
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _listed(url: str, oldest: str) -> list[dict]:
    """Impressions de l'autre module, jusqu'à cette date."""
    oldest = (datetime.fromisoformat(oldest) - timedelta(seconds=SAME_END_S)).strftime("%Y-%m-%dT%H:%M:%S")
    home = json.loads(_read(f"{url}/api/prints", MAX_LIST))
    found, last = home["pending"] + home["recent"], None
    while True:
        page = json.loads(_read(f"{url}/api/prints/history?limit=100" + (f"&before={last}" if last else ""), MAX_LIST))
        found += page["prints"]
        if not page["more"] or page["prints"][-1]["ended_at"] < oldest:
            break
        end = int(page["prints"][-1]["id"])
        if last is not None and end >= last:
            raise ValueError("pages qui n'avancent pas")
        last = end
    return list({e["id"]: e for p in found if (e := _entry(p))}.values())


def _same(p, others: list[dict]) -> dict | None:
    """La même impression parmi `others` ; None si aucune, ou si plusieurs peuvent l'être."""
    at = datetime.fromisoformat(p["ended_at"])
    near = [o for o in others if (o["name"], o["printer"]) == (p["name"], p["printer"]) and abs((o["at"] - at).total_seconds()) <= SAME_END_S]
    exact = [o for o in near if o["at"] == at]
    found = exact or near
    return found[0] if len(found) == 1 else None


def _pairs(conn, others: list[dict]) -> dict[int, dict]:
    """{ impression d'ici : la même chez l'autre } ; une impression de l'autre ne va qu'à une seule d'ici."""
    pairs = {p["id"]: (p["ended_at"], o) for p in conn.execute("SELECT * FROM prints WHERE manual = 0").fetchall() if (o := _same(p, others))}
    claims: dict[int, list[int]] = {}
    for i, (_, o) in pairs.items():
        claims.setdefault(o["id"], []).append(i)
    out = {}
    for ids in claims.values():
        exact = [i for i in ids if datetime.fromisoformat(pairs[i][0]) == pairs[i][1]["at"]]
        if len(found := exact or ids) == 1:
            out[found[0]] = pairs[found[0]][1]
    return out


def _keep(conn, data_dir: Path, p, kind: str, data: bytes, first: bool) -> bool:
    """Range l'image reçue, si l'impression est toujours là et que les images n'ont pas été vidées entre-temps."""
    path = KINDS[kind][0](data_dir, p)
    with data_lock:
        if conn.execute("SELECT 1 FROM prints WHERE id = ? AND ended_at = ?", (p["id"], p["ended_at"])).fetchone() is None \
                or p["ended_at"] <= print_pictures.cleared_at(data_dir) or path.is_file() and not first:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.recue")
        try:
            tmp.write_bytes(data)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    return True


def _is_image(data: bytes, form: str) -> bool:
    try:
        with Image.open(io.BytesIO(data), formats=[form]) as img:
            img.load()
    except print_pictures.NOT_AN_IMAGE:
        return False
    return True


def share(data_dir: Path, url: str | None, first: bool) -> int:
    """Copie les images de l'autre module, à l'adresse `url` ; renvoie leur nombre. `first` (bêta) : les siennes priment, et ses notes
    sont reprises."""
    if url is None:
        return 0
    with _one_pass:
        problem = "erreur"
        try:
            count, problem = _share(data_dir, url, first)
            return count
        finally:
            _last[Path(data_dir)] = {"at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "problem": problem}


def last(data_dir: Path) -> dict | None:
    """Dernier passage depuis le démarrage : { at, problem }. `problem` : injoignable, erreur, ou None."""
    return _last.get(Path(data_dir))


def _share(data_dir: Path, url: str, first: bool) -> tuple[int, str | None]:
    """(nombre d'images reprises, ce qui a empêché de tout voir)."""
    data_dir, count, problem = Path(data_dir), 0, None
    before = _load(data_dir)
    settled = set(before)
    conn = connect(data_dir)
    try:
        wanted, bare = _wanted(conn, data_dir, settled, first), _without_notes(conn, settled) if first else []
        if not wanted and not bare:
            return 0, None
        try:
            others = _listed(url, min(p["ended_at"] for p in [*(p for p, _ in wanted), *bare]))
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, IndexError, AttributeError) as e:  # arrêté, absent, ou version sans historique
            log.info("Images de l'autre module : pas de réponse (%s)", e)
            return 0, "injoignable"
        pairs = _pairs(conn, others)
        for p in bare:
            other = pairs.get(p["id"])
            if other and _keep_notes(conn, p, other) or p["ended_at"] < _ago(LATE_NOTES):
                settled.add(_notes_name(p))
        for p, kind in wanted:
            file, form = KINDS[kind]
            other = pairs.get(p["id"])
            if other is None or not other[kind]:
                if p["ended_at"] < _ago(LATE):
                    settled.add(file(data_dir, p).name)
                continue
            try:
                data = _read(f"{url}/api/prints/{other['id']}/{kind}", MAX_IMAGE)
            except (urllib.error.HTTPError, ValueError):
                data = b""  # effacée entre-temps, ou trop grosse
            except (OSError, http.client.HTTPException):  # arrêté en route : la suite au prochain tour
                problem = "injoignable"
                break
            if not _is_image(data, form):
                if p["ended_at"] < _ago(LATE):
                    settled.add(file(data_dir, p).name)
                continue
            if not first and print_pictures.would_push_out(conn, data_dir, file(data_dir, p), len(data)):
                settled.add(file(data_dir, p).name)  # plus de place : le module normal garde d'abord ses propres images
                continue
            if _keep(conn, data_dir, p, kind, data, first):
                settled.add(file(data_dir, p).name)
                count += 1
        if count:
            with data_lock:
                print_pictures.clean(conn, data_dir)
        return count, problem
    finally:
        conn.close()
        if settled != before:
            _save(data_dir, settled)


# ---------- Images sans impression après une copie ----------

def _known(data_dir: Path) -> dict[str, dict]:
    """Impressions des copies de sécurité : { début du nom de leurs images : impression }."""
    out = {}
    for path in (data_dir / "backups").glob("avant-import-*.zip"):
        try:
            with zipfile.ZipFile(path) as zf:
                rows = json.loads(zf.read("backup.json"))["tables"].get("prints", [])
            for p in rows:
                if e := _entry(p):
                    stem = print_pictures.print_file(data_dir, p).stem
                    out[stem] = {**e, "id": stem}
        except Exception:  # copie abîmée, de quelque façon que ce soit : les autres suffisent
            log.warning("Copie de sécurité illisible : %s", path.name)
    return out


def adopt(conn, data_dir: Path) -> int:
    """La copie du module normal renumérote les impressions : les images et timelapses que cette base n'a plus sont rendus à la même impression,
    retrouvée par les copies de sécurité. Jamais à la place d'une image. `data_lock` déjà pris ; renvoie le nombre d'images."""
    _, lost = print_pictures.pictures(conn, data_dir)
    films = print_films.lost_stems(conn, data_dir)
    if not lost and not films:
        return 0
    stem = lambda f: f.name.removesuffix(".png").removesuffix("-fin.jpg")
    stems, count = {stem(f) for f in lost} | films, 0
    pairs = _pairs(conn, [e for name, e in _known(data_dir).items() if name in stems])
    for print_id, other in pairs.items():
        p = conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,)).fetchone()
        print_films.adopt(data_dir, other["id"], p)
        for file, _ in KINDS.values():
            old = next((f for f in lost if stem(f) == other["id"] and f.suffix == file(data_dir, p).suffix), None)
            if old and not file(data_dir, p).exists():
                try:
                    old.replace(file(data_dir, p))
                    count += 1
                except FileNotFoundError:  # nettoyée au même moment
                    pass
    return count


def adopt_lost(data_dir: Path) -> int:
    """Au démarrage : images laissées par une copie faite avec une version plus ancienne."""
    with data_lock:
        conn = connect(Path(data_dir))
        try:
            return adopt(conn, Path(data_dir))
        finally:
            conn.close()
