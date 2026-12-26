"""Bêta : données du module normal recopiées chaque nuit, pour que les deux restent pareils. Le module normal est seulement lu.

La copie se fait seule quand rien n'a été saisi dans la bêta depuis la précédente ; sinon l'accueil demande (`ask`) :
- premiere : jamais copiées ; saisies : la bêta a des saisies que la copie remplacerait ;
- moins : le module normal a beaucoup moins de bobines, il a peut-être été vidé par erreur.
L'état est dans un fichier, hors de la base : la copie ne le remplace pas."""
import json
import logging
import tempfile
import threading
import zipfile
from datetime import datetime
from pathlib import Path

from ..db import connect
from ..errors import Conflict, Invalid, NotFound
from . import normal_module, prints
from .print_retention import HISTORY_KEY

log = logging.getLogger(__name__)

STATE = "copie-normal.json"
HOURS = range(2, 6)
EMPTY = {"on": True, "copied_at": None, "ask": None, "entered": False, "settings": None, "night": None, "safety": None}
# demandes qui ne saisissent rien que la copie remplacerait ; les paramètres sont comparés à part
NOT_ENTRIES = ("/api/backup/normal", "/api/settings", "/api/notifications", "/api/prints/live", "/api/prints/storage")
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
        if any(state[k] != v for k, v in values.items()):
            state.update(values)
            path = Path(data_dir) / STATE
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state), encoding="utf-8")
            tmp.replace(path)
        return state


def public(data_dir: Path) -> dict:
    return {k: v for k, v in _load(data_dir).items() if k in ("on", "copied_at", "ask")}


def switch(data_dir: Path, on: bool) -> dict:
    _change(data_dir, on=on, ask=None)
    return public(data_dir)


def entered(data_dir: Path, method: str, path: str) -> None:
    """Une demande acceptée : la personne a peut-être saisi quelque chose dans la bêta."""
    if method in ("POST", "PUT", "PATCH", "DELETE") and path.startswith("/api/") and not path.startswith(NOT_ENTRIES) \
            and not path.endswith("/seen"):
        _change(data_dir, entered=True)


def _settings(data_dir: Path) -> dict[str, str]:
    """Paramètres que la copie remplace."""
    from ..routers.backup import KEPT_FROM_BETA  # import tardif : le routeur importe ce paquet
    from .print_pictures import RULE_KEY

    conn = connect(data_dir)
    try:
        return {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings")
                if r["key"] not in (*KEPT_FROM_BETA, HISTORY_KEY, RULE_KEY)}
    finally:
        conn.close()


def _spools(data_dir: Path) -> int:
    conn = connect(data_dir)
    try:
        return conn.execute("SELECT COUNT(*) FROM spools").fetchone()[0]
    finally:
        conn.close()


def _incoming(archive: Path) -> int:
    """Bobines de l'archive ; elle est vérifiée en entier au moment de la restaurer."""
    try:
        with zipfile.ZipFile(archive) as zf:
            return len(json.loads(zf.read("backup.json"))["tables"]["spools"])
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile):
        raise Invalid("Archive non reconnue") from None


def copy(data_dir: Path, share_dir: Path | None, night: str | None = None) -> dict | None:
    """Remplace les données de la bêta par celles du module normal. `night` : date de la copie faite toute seule ; None si,
    dans ce cas, elle attend finalement une confirmation."""
    from ..routers.backup import KEPT_FROM_BETA, MAX_UPLOAD_BYTES, restore_archive

    data_dir = Path(data_dir)
    with tempfile.NamedTemporaryFile(prefix="import-", suffix=".zip", dir=data_dir) as tmp:
        normal_module.fetch(share_dir, Path(tmp.name), MAX_UPLOAD_BYTES)
        if night is None:
            out = restore_archive(data_dir, Path(tmp.name), keep=KEPT_FROM_BETA)
            _change(data_dir, entered=False, ask=None, settings=_settings(data_dir), copied_at=_now(), safety=None)
            return out
        if _incoming(Path(tmp.name)) * 2 < _spools(data_dir):
            _change(data_dir, ask="moins")
            return None
        if _load(data_dir)["entered"]:  # saisi pendant le téléchargement
            _change(data_dir, ask="saisies")
            return None
        out = restore_archive(data_dir, Path(tmp.name), keep=(*KEPT_FROM_BETA, HISTORY_KEY), replaces=_load(data_dir)["safety"])
        _change(data_dir, ask=None, settings=_settings(data_dir), copied_at=_now(), night=night, safety=Path(out["safety_copy"]).name)
        return out


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def nightly(data_dir: Path, share_dir: Path | None, now: datetime) -> bool:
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
    if state["entered"] or state["settings"] != _settings(data_dir):
        _change(data_dir, ask="saisies")
        return False
    try:
        return copy(data_dir, share_dir, night) is not None
    except (Invalid, NotFound, Conflict) as e:  # rien n'a été remplacé ; nouvel essai à l'heure suivante
        log.warning("Copie du module normal : %s", e)
        return False
