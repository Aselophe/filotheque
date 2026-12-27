"""Sites : un pays, une maison… chacun avec ses imprimantes et ses emplacements de stock (voir ../sites.py)."""
from fastapi import APIRouter

from .. import sites
from ..db import DB
from ..errors import Conflict, Invalid
from ..locations import all_locations
from ._common import require_row
from .catalog import NameBody

router = APIRouter(prefix="/sites", tags=["sites"])


class SiteBody(NameBody):
    current_name: str | None = None  # premier site créé : nom de ce qui existe déjà


def _out(conn, row) -> dict:
    return {"id": row["id"], "name": row["name"], "stock": sites.default_place(conn, row["id"]), "main": row["storage_id"] is None}


def _check_name(conn, name: str, own_id: int | None = None) -> None:
    for s in sites.rows(conn):
        if s["id"] != own_id and s["name"].casefold() == name.casefold():
            raise Conflict(f"Le site « {s['name']} » existe déjà")


@router.get("")
def list_sites(conn: DB):
    return [_out(conn, s) for s in sites.rows(conn)]


@router.post("")
def create_site(body: SiteBody, conn: DB):
    """Le nouveau site reçoit son emplacement par défaut, « Stock <nom> »."""
    if sites.main_id(conn) is None:
        current = (body.current_name or "").strip()
        if not current:
            raise Invalid("Donnez aussi un nom au site actuel")
        conn.execute("INSERT INTO sites(name) VALUES (?)", (current,))
    _check_name(conn, body.name)
    taken = {l["label"].casefold() for l in all_locations(conn)}
    base = f"Stock {body.name}"
    name = next(n for n in (base, *(f"{base} {i}" for i in range(2, len(taken) + 3))) if n.casefold() not in taken)
    storage_id = conn.execute("INSERT INTO storage_locations(name) VALUES (?)", (name,)).lastrowid
    site_id = conn.execute("INSERT INTO sites(name, storage_id) VALUES (?, ?)", (body.name, storage_id)).lastrowid
    sites.assign(conn, "storage_sites", "storage_id", storage_id, site_id)
    return _out(conn, require_row(conn, "sites", site_id, "Site"))


@router.put("/{site_id}")
def rename_site(site_id: int, body: NameBody, conn: DB):
    require_row(conn, "sites", site_id, "Site")
    _check_name(conn, body.name, own_id=site_id)
    conn.execute("UPDATE sites SET name = ? WHERE id = ?", (body.name, site_id))
    return _out(conn, require_row(conn, "sites", site_id, "Site"))


@router.delete("/{site_id}")
def delete_site(site_id: int, conn: DB):
    """Ses imprimantes et ses emplacements, avec leurs bobines, reviennent au premier site. Celui-ci, resté seul, s'efface."""
    if require_row(conn, "sites", site_id, "Site")["storage_id"] is None:
        raise Conflict("Le premier site ne peut pas être supprimé")
    conn.execute("DELETE FROM sites WHERE id = ?", (site_id,))
    if conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 1:
        conn.execute("DELETE FROM sites")
    return {"ok": True}
