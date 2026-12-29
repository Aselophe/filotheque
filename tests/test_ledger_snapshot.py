"""Une bobine ajoutée pendant que l'accueil se calcule : les lectures restent d'accord entre elles (plus d'« Erreur 500 »)."""
import sqlite3
from contextlib import closing, suppress

import pytest
from conftest import make_filament

from app.db import connect
from app.services import ledger


@pytest.mark.parametrize("read, just_before", [(ledger.load_groups, "SELECT * FROM spools"), (ledger.spool_costs, "SELECT id, order_id")])
def test_spool_added_between_two_reads(client, read, just_before):
    f = make_filament(client)
    spool = {"filament_id": f["id"], "purchase_date": "2026-11-01", "price_cents": 2000}
    assert client.post("/api/spools", json=spool).status_code == 200
    supplier = client.post("/api/suppliers", json={"name": "3DJake"}).json()["id"]
    tried = []

    def meanwhile(statement):
        if statement.startswith(just_before) and not tried:
            tried.append("en cours")  # sqlite3 tait les erreurs d'ici : la fin est vérifiée plus bas
            with closing(sqlite3.connect(client.data_dir / "filaments.db", timeout=0)) as other:
                order = other.execute("INSERT INTO orders (supplier_id, order_date) VALUES (?, '2026-11-01')", (supplier,)).lastrowid
                other.execute("INSERT INTO spools (filament_id, order_id, purchase_date, price_cents, initial_net_g, location, created_at)"
                              " SELECT filament_id, ?, purchase_date, price_cents, initial_net_g, location, created_at FROM spools LIMIT 1", (order,))
                with suppress(sqlite3.OperationalError):  # attend que la lecture soit finie
                    other.commit()
                tried.append("fait")

    with closing(connect(client.data_dir)) as conn:
        conn.set_trace_callback(meanwhile)
        assert len(read(conn)) == 1
        assert tried[-1] == "fait" and not conn.in_transaction  # rien ne reste bloqué pour les autres
    assert client.post("/api/spools", json=spool).status_code == 200


def test_keeps_what_the_request_is_writing(client):
    f = make_filament(client)
    with closing(connect(client.data_dir)) as conn:
        conn.execute("UPDATE filaments SET color_name = 'Vert' WHERE id = ?", (f["id"],))
        ledger.load_groups(conn)
        assert conn.in_transaction
        conn.commit()
        assert conn.execute("SELECT color_name FROM filaments").fetchone()[0] == "Vert"
