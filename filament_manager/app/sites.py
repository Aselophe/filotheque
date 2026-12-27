"""Sites : imprimantes et emplacements de stock regroupés par lieu (un pays, une maison), voir schema.sql, version 20.

Une bobine est dans le site de son emplacement. Sans site créé, tout est ensemble et rien ne change."""
import sqlite3

from .errors import Invalid

STOCK = "STOCK"


def rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Le premier site, puis les autres par nom ; vide si la personne n'en a pas créé."""
    return sorted(conn.execute("SELECT * FROM sites"), key=lambda s: (s["storage_id"] is not None, s["name"].casefold()))


def main_id(conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT id FROM sites WHERE storage_id IS NULL ORDER BY id").fetchone()
    return row and row["id"]


def default_place(conn: sqlite3.Connection, site_id: int | None) -> str:
    """Emplacement par défaut du site : « Stock » pour le premier."""
    row = conn.execute("SELECT storage_id FROM sites WHERE id = ?", (site_id,)).fetchone()
    return STOCK if row is None or row["storage_id"] is None else f"STO-{row['storage_id']}"


def require(conn: sqlite3.Connection, site_id: int) -> None:
    if conn.execute("SELECT 1 FROM sites WHERE id = ?", (site_id,)).fetchone() is None:
        raise Invalid("Site inconnu")


def assign(conn: sqlite3.Connection, table: str, column: str, row_id: int, site_id: int) -> None:
    """Rattache une imprimante (printer_sites) ou un emplacement (storage_sites) ; `table` et `column` : constantes du code."""
    require(conn, site_id)
    conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (row_id,))
    if site_id != main_id(conn):
        conn.execute(f"INSERT INTO {table}({column}, site_id) VALUES (?, ?)", (row_id, site_id))


def members(conn: sqlite3.Connection, table: str, column: str) -> dict[int, int]:
    """{ imprimante ou emplacement : site }, sans ceux du premier site."""
    return dict(conn.execute(f"SELECT {column}, site_id FROM {table}").fetchall())
