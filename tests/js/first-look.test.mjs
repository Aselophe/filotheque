// Textes revus pour qui découvre l'application (bêta).
import { test } from "node:test";
import assert from "node:assert/strict";
import { restockLines } from "../../filament_manager_beta/app/static/js/alerts.js";
import { receivedText } from "../../filament_manager_beta/app/static/js/order-receipt.js";
import { outcome } from "../../filament_manager_beta/app/static/js/print-results.js";
import { filamentFacts, lineMaterial, lineSummary } from "../../filament_manager_beta/app/static/js/filament-text.js";
import { commonSource } from "../../filament_manager_beta/app/static/js/specs.js";

test("À racheter : phrase avec une majuscule, sauf après le nom d'un site", () => {
  const a = { unit: "neuves", threshold: 2, current: 1 };
  assert.equal(restockLines(a)[0].text, "Il reste 1 bobine neuve (alerte sous 2 bobines neuves)");
  assert.equal(restockLines({ ...a, current: 0 })[0].text, "Il ne reste aucune bobine neuve (alerte sous 2 bobines neuves)");
  assert.deepEqual(restockLines({ ...a, sites: [{ id: 1, name: "France", current: 1, triggered: true }] }),
    [{ name: "France", text: "il reste 1 bobine neuve (alerte sous 2 bobines neuves)" }]);
});

test("receivedText : accordé avec le nombre reçu", () => {
  assert.equal(receivedText(0, 2), "0 bobine reçue sur 2");
  assert.equal(receivedText(1, 2), "1 bobine reçue sur 2");
  assert.equal(receivedText(2, 3), "2 bobines reçues sur 3");
});

test("outcome : un seul mot, jamais « Terminée · Ratée »", () => {
  const p = { status: "retiree", completed: true, manual: false, auto: true, result: "reussie" };
  assert.deepEqual(outcome(p), { text: "Réussie", kind: "reussie" });
  assert.deepEqual(outcome({ ...p, result: "ratee" }), { text: "Ratée", kind: "ratee" });
  assert.deepEqual(outcome({ ...p, result: "sans_reponse" }), { text: "Sans réponse", kind: "sans_reponse" });
  assert.deepEqual(outcome({ ...p, completed: false, result: "ratee" }), { text: "Arrêtée", kind: "ratee" });
  assert.deepEqual(outcome({ ...p, manual: true, result: "test" }), { text: "Test", kind: "test" });
  assert.deepEqual(outcome({ ...p, status: "ignoree" }), { text: "Ignorée", kind: null });
});

test("filamentFacts : seulement ce qui sort de l'ordinaire", () => {
  const f = { diameter_mm: 1.75, nominal_net_g: 1000, barcodes: [] };
  assert.equal(filamentFacts(f), "");
  assert.equal(filamentFacts({ ...f, nominal_net_g: 750 }), "750 g");
  assert.equal(filamentFacts({ ...f, diameter_mm: 2.85, barcodes: ["1"] }), "2.85 mm · 1 code-barres");
  assert.equal(filamentFacts({ ...f, barcodes: ["1", "2"] }), "2 codes-barres");
});

test("lineMaterial : la matière, sauf si le nom la dit déjà", () => {
  assert.equal(lineMaterial({ model: "PolyTerra", material: "PLA" }), "PLA");
  assert.equal(lineMaterial({ model: "PLA Basic", material: "PLA" }), "");
  assert.equal(lineMaterial({ model: "PLA+", material: "PLA" }), "");
  assert.equal(lineMaterial({ model: "Displate", material: "PLA" }), "PLA");
  assert.equal(lineMaterial({ model: "PETG HF", material: "PET" }), "PET"); // une autre matière
  assert.equal(lineMaterial({ model: "", material: "ASA" }), "");
  assert.equal(lineMaterial({ model: "PLA-CF Matte", material: "PLA-CF" }), ""); // matière en plusieurs mots
  assert.equal(lineMaterial({ model: "Silk PLA+", material: "PLA+" }), "");
  assert.equal(lineMaterial({ model: "PLA Basic", material: "PLA+" }), "PLA+");
});

test("lineSummary : ce qui est noté, en mots courants", () => {
  const l = { spec_count: 0, settings_count: 0, colors: [{ own_spec_count: 0, own_settings_count: 0 }] };
  assert.equal(lineSummary(l), "Rien de noté");
  assert.equal(lineSummary({ ...l, colors: [{ own_spec_count: 0, own_settings_count: 1 }] }), "1 couleur a ses propres réglages");
  assert.equal(lineSummary({ spec_count: 3, settings_count: 2, colors: [{ own_spec_count: 1 }, { own_settings_count: 1 }] }),
    "Fiche fabricant · 2 buses réglées · 2 couleurs ont leurs propres réglages");
  assert.equal(lineSummary({ ...l, settings_count: 1 }), "1 buse réglée");
});

test("commonSource : dite une seule fois quand toutes les valeurs l'ont", () => {
  const item = (source) => ({ text: "x", source });
  assert.equal(commonSource([item("couleur"), item("couleur")]), "couleur");
  assert.equal(commonSource([item("couleur"), item("gamme")]), null);
  assert.equal(commonSource([item("couleur")]), null); // une seule valeur : son étiquette suffit
  assert.equal(commonSource([]), null);
});
