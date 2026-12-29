"""Bêta : données du module normal recopiées chaque nuit, pour que les deux restent pareils. Le module normal est seulement lu.

La copie se fait seule quand rien n'a été saisi dans la bêta depuis la précédente ; sinon l'accueil demande (`ask`) :
- premiere : jamais copiées ; saisies : la bêta a des saisies que la copie remplacerait ;
- impressions : la bêta a suivi des impressions que le module normal n'a pas ;
- moins : le module normal a beaucoup moins de bobines, il a peut-être été vidé par erreur.
L'état est dans un fichier, hors de la base : la copie ne le remplace pas."""
import json
import logging
import tempfile
import threading
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from ..db import connect
from ..errors import Conflict, Invalid, NotFound
from . import normal_module, print_sharing, prints
from .print_retention import HISTORY_KEY

log = logging.getLogger(__name__)

STATE = "copie-normal.json"
HOURS = range(2, 6)
# entries : saisies faites en tout ; copied : celles que la dernière copie a remplacées
EMPTY = {"on": True, "copied_at": None, "ask": None, "entries": 0, "copied": 0, "settings": None, "night": None, "safety": None}
# demandes qui ne saisissent rien que la copie remplacerait ; les paramètres sont comparés à part
NOT_ENTRIES = ("/api/backup/normal", "/api/settings", "/api/notifications", "/api/prints/live", "/api/prints/storage", "/api/prints/timelapse", "/api/prints/doubts")
# écrit par l'application elle-même, et gardé la nuit
OWN_SETTINGS = (HISTORY_KEY, "alerts_notified")
SETTLED = timedelta(minutes=10)  # le temps que le module normal voie aussi la fin d'une impression
LATE_END = timedelta(hours=1)
_unsaved: set[Path] = set()  # saisies que le fichier n'a pas pu noter
_lock = threading.Lock()


def _load(data_dir: Path) -> dict:
    try:
        found = json.loads((Path(data_dir) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        found = None
    return {**EMPTY, **{k: v for k, v in found.items() if k in EMPTY}} if isinstance(found, dict) else dict(EMPTY)


def _change(data_dir: Path, **values) -> dict:
    with _lock:
        state = _load(data_dir)
        values = {k: v(state[k]) if callable(v) else v for k, v in values.items()}
        if any(state[k] != v for k, v in values.items()):
            state.update(values)
            path = Path(data_dir) / STATE
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state), encoding="utf-8")
            tmp.replace(path)
        return state


def public(data_dir: Path) -> dict:
    return {**{k: v for k, v in _load(data_dir).items() if k in ("on", "copied_at", "ask")}, "pictures": print_sharing.last(data_dir)}


def switch(data_dir: Path, on: bool) -> dict:
    _change(data_dir, on=on, ask=None)
    return public(data_dir)


def entered(data_dir: Path, method: str, path: str) -> None:
    """Une demande acceptée : la personne a peut-être saisi quelque chose dans la bêta."""
    if method in ("POST", "PUT", "PATCH", "DELETE") and path.startswith("/api/") and not path.startswith(NOT_ENTRIES) \
            and not path.endswith("/seen"):
        try:
            _change(data_dir, entries=lambda n: n + 1)
        except OSError:  # la saisie, elle, est enregistrée
            _unsaved.add(Path(data_dir))
            log.exception("Copie du module normal : saisie non notée")


def _settings(data_dir: Path) -> dict[str, str]:
    """Paramètres que la copie remplace."""
    from ..routers.backup import KEPT_FROM_BETA  # import tardif : le routeur importe ce paquet
    from .print_films import KEYS
    from .print_pictures import RULE_KEY

    conn = connect(data_dir)
    try:
        return {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings")
                if r["key"] not in (*KEPT_FROM_BETA, *OWN_SETTINGS, RULE_KEY, *KEYS)}
    finally:
        conn.close()


def _has_entries(data_dir: Path, state: dict) -> bool:
    return state["entries"] != state["copied"] or Path(data_dir) in _unsaved or state["settings"] != _settings(data_dir)


def _spools(data_dir: Path) -> int:
    conn = connect(data_dir)
    try:
        return conn.execute("SELECT COUNT(*) FROM spools").fetchone()[0]
    finally:
        conn.close()


def _incoming(archive: Path) -> dict:
    """Tables de l'archive ; elle est vérifiée en entier au moment de la restaurer."""
    try:
        with zipfile.ZipFile(archive) as zf:
            tables = json.loads(zf.read("backup.json"))["tables"]
        return {k: list(tables.get(k, [])) for k in ("spools", "prints")}
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile):
        raise Invalid("Archive non reconnue") from None


def _lone_prints(data_dir: Path, since: str, others: list[dict]) -> str | None:
    """Impressions suivies depuis la dernière copie que le module normal n'a pas : « attendre » si l'une vient de finir,
    « demander » sinon ; None s'il les a toutes. Leurs grammes ne sont retirés que dans la bêta."""
    conn = connect(data_dir)
    try:
        mine = conn.execute("SELECT name, ended_at FROM prints WHERE manual = 0 AND ended_at > ?", (since,)).fetchall()
    finally:
        conn.close()
    at = datetime.fromisoformat
    if any(at(p["ended_at"]) > datetime.now() - SETTLED for p in mine):
        return "attendre"
    # il a pu voir la fin plus tard, s'il redémarrait
    known = lambda p: any(o.get("name") == p["name"] and not o.get("manual") and o.get("ended_at", "") >= (at(p["ended_at"]) - LATE_END).isoformat() for o in others)
    return None if all(known(p) for p in mine) else "demander"


def copy(data_dir: Path, share_dir: Path | None, night: str | None = None) -> dict | None:
    """Remplace les données de la bêta par celles du module normal. `night` : date de la copie faite toute seule ; None si,
    dans ce cas, elle attend finalement une confirmation."""
    from ..routers.backup import KEPT_FROM_BETA, MAX_UPLOAD_BYTES, restore_archive

    data_dir = Path(data_dir)
    with tempfile.NamedTemporaryFile(prefix="import-", suffix=".zip", dir=data_dir) as tmp:
        normal_module.fetch(share_dir, Path(tmp.name), MAX_UPLOAD_BYTES)
        state = _load(data_dir)
        if night is None:
            out = restore_archive(data_dir, Path(tmp.name), keep=KEPT_FROM_BETA)
            _unsaved.discard(data_dir)
            _change(data_dir, copied=state["entries"], ask=None, settings=_settings(data_dir), copied_at=_now(), safety=None)
            return out
        tables = _incoming(Path(tmp.name))
        lone = _lone_prints(data_dir, state["copied_at"], tables["prints"])
        if prints.busy(data_dir) or lone == "attendre":
            return None
        if lone:
            _change(data_dir, ask="impressions")
            return None
        if len(tables["spools"]) * 2 < _spools(data_dir):
            _change(data_dir, ask="moins")
            return None
        if _has_entries(data_dir, state):  # saisi pendant le téléchargement
            _change(data_dir, ask="saisies")
            return None
        try:
            out = restore_archive(data_dir, Path(tmp.name), keep=(*KEPT_FROM_BETA, *OWN_SETTINGS), replaces=state["safety"])
        except (Invalid, Conflict):  # rien n'a été remplacé
            raise
        except Exception:  # panne en route : pas de nouvel essai, ni de copie de sécurité, à chaque heure
            _change(data_dir, night=night)
            raise
        _change(data_dir, ask=None, settings=_settings(data_dir), copied_at=_now(), night=night, safety=Path(out["safety_copy"]).name)
        return out


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def pictures(data_dir: Path) -> dict:
    """Images du module normal, tout de suite après une copie : { count, problem }."""
    count = 0
    try:
        count = print_sharing.share(data_dir, normal_module.address(), True)
    except Exception:  # nouvel essai dans dix minutes
        log.exception("Images du module normal : échec après la copie")
    return {"count": count, "problem": (print_sharing.last(data_dir) or {"problem": "injoignable"})["problem"]}


def nightly(data_dir: Path, now: datetime) -> bool:
    """À appeler toutes les heures ; vrai si les données viennent d'être recopiées."""
    state = _load(data_dir)
    if not state["on"] or not normal_module.running():
        return False
    if state["copied_at"] is None:
        _change(data_dir, ask="premiere")
        return False
    night = now.date().isoformat()
    if now.hour not in HOURS or state["night"] == night or prints.busy(data_dir):
        return False
    if _has_entries(data_dir, state):
        _change(data_dir, ask="saisies")
        return False
    try:
        done = copy(data_dir, None, night) is not None  # sans le dossier partagé : sa sauvegarde peut être ancienne
    except (Invalid, NotFound, Conflict) as e:  # rien n'a été remplacé ; nouvel essai à l'heure suivante
        log.warning("Copie du module normal : %s", e)
        return False
    if done:
        pictures(data_dir)
    return done
