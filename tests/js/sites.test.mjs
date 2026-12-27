import test from "node:test";
import assert from "node:assert/strict";
import { previewSites, restockLines } from "../../filament_manager_beta/app/static/js/alerts.js";
import { loadLocations, mountedNozzle } from "../../filament_manager_beta/app/static/js/locations.js";
import { chosenSite, defaultPlace, groupBySite, placeWithSite, printerSite, severalSites, siteOf } from "../../filament_manager_beta/app/static/js/sites.js";

const PLACES = [{ code: "AMS1-1", label: "AMS 1 · 1", kind: "ams", printer_id: 1, nozzle_id: 7 }, { code: "EXT2", label: "X1C", kind: "external", printer_id: 2, nozzle_id: 8 },
  { code: "STOCK", label: "Stock", kind: "stock" }, { code: "STO-1", label: "Stock France", kind: "storage" },
  { code: "STO-2", label: "Cave", kind: "storage" }, { code: "COMMANDE", label: "Commandé", kind: "ordered" }];
const SITES = [{ id: 1, name: "Suisse", stock: "STOCK", main: true }, { id: 2, name: "France", stock: "STO-1", main: false }];
const IN = { "AMS1-1": 1, EXT2: 2, STOCK: 1, "STO-1": 2, "STO-2": 2, COMMANDE: null };

async function load(sites) {
  const places = sites.length ? PLACES.map((l) => ({ ...l, site_id: IN[l.code] })) : PLACES;
  globalThis.fetch = async (url) => new Response(JSON.stringify(String(url).includes("sites") ? sites : places), { headers: { "content-type": "application/json" } });
  await loadLocations(true);
}

test("sans sites : une seule liste, sans nom, et « Stock » par défaut", async () => {
  await load([]);
  assert.deepEqual([severalSites(), chosenSite(), defaultPlace(), siteOf("STOCK"), placeWithSite("STO-2")], [false, null, "STOCK", undefined, "Cave"]);
  assert.deepEqual(groupBySite(["STOCK", "COMMANDE"], siteOf), [{ name: null, items: ["STOCK", "COMMANDE"] }]);
  assert.deepEqual(groupBySite([], siteOf), []);
});

test("avec des sites : groupes, site demandé d'abord, « Commandé » à la fin sans nom", async () => {
  await load(SITES);
  const codes = PLACES.map((l) => l.code);
  assert.deepEqual(groupBySite(codes, siteOf, 2).map((g) => [g.name, g.items]),
    [["France", ["EXT2", "STO-1", "STO-2"]], ["Suisse", ["AMS1-1", "STOCK"]], [null, ["COMMANDE"]]]);
  assert.deepEqual([printerSite(2), printerSite(null)], [2, undefined]);
  assert.deepEqual([defaultPlace(2), defaultPlace(1), defaultPlace(null)], ["STO-1", "STOCK", "STOCK"]);
  assert.deepEqual([placeWithSite("STO-1"), placeWithSite("STO-2"), placeWithSite("COMMANDE")], ["Stock France", "Cave · France", "Commandé"]);
});

test("buse montée : celle de l'imprimante de la place, sinon celle de la page Buses", async () => {
  await load(SITES);
  const nozzles = [{ id: 7, mounted: 1 }, { id: 8, mounted: 0 }];
  assert.deepEqual([{ code: "EXT2" }, { code: "STOCK" }, { printer_id: 2 }, { printer_id: null }, {}].map((o) => mountedNozzle(nozzles, o).id), [8, 7, 8, 7, 7]);
});

test("alertes : une ligne par site sous le seuil, et l'aperçu compte comme le serveur", async () => {
  await load(SITES);
  const a = { unit: "neuves", threshold: 2, current: 0, sites: [{ id: 1, name: "Suisse", current: 3, triggered: false }, { id: 2, name: "France", current: 0, triggered: true }] };
  assert.deepEqual(restockLines(a), [{ name: "France", text: "il ne reste aucune bobine neuve (alerte sous 2 bobines neuves)" }]);
  assert.deepEqual(restockLines(a, 1), []);
  assert.equal(restockLines({ ...a, sites: [] })[0].name, null);
  const spools = [["STOCK", "neuve", 1000], ["STO-2", "entamee", 400], ["STO-1", "neuve", 1000], ["STO-1", "terminee", 0], ["COMMANDE", "commandee", 1000]]
    .map(([location, status, remaining_g]) => ({ location, status, remaining_g, material_id: 1, filament_id: 5, color_name: "Noir " }));
  const count = (rule) => previewSites(rule, SITES, spools, siteOf).map((s) => s.current);
  assert.deepEqual(count({ material_id: 1, color_name: "noir", unit: "g", threshold: 1 }), [1000, 1400]);
  assert.deepEqual(count({ filament_id: 5, unit: "neuves", threshold: 1 }), [1, 1]);
  assert.deepEqual(count({ material_id: 2, unit: "g", threshold: 1 }), [0, 0]);
});
