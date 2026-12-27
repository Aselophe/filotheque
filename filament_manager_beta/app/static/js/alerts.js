// Alertes de stock (« À racheter ») : phrases affichées et aperçu en direct dans la fenêtre d'alerte.
// Même calcul que le serveur (routers/alerts.py), à partir de api/filaments/summary.
import { grams } from "./format.js";

const neuves = (n) => (n === 1 ? "1 bobine neuve" : `${n} bobines neuves`);

/** « moins de 2 bobines neuves », « moins de 2 000 g ». */
export function alertRule(a) {
  return `moins de ${a.unit === "g" ? grams(a.threshold) : neuves(a.threshold)}`;
}

/** Valeur actuelle : « 3 bobines neuves », « aucune bobine neuve », « 1 400 g ». */
export function currentText(unit, value) {
  if (unit === "g") return grams(value);
  return value === 0 ? "aucune bobine neuve" : neuves(value);
}

/** Tableau de bord : « il reste 1 bobine neuve (alerte sous 2 bobines neuves) », « il ne reste aucune… ». */
export function restockText(a) {
  const now = a.unit === "neuves" && a.current === 0 ? "il ne reste aucune bobine neuve"
    : `il reste ${currentText(a.unit, a.current)}`;
  return `${now} (alerte sous ${a.unit === "g" ? grams(a.threshold) : neuves(a.threshold)})`;
}

/** Début de phrase ; après « France : », la minuscule reste. */
const capital = (t) => t[0].toUpperCase() + t.slice(1);

/** Une ligne par site sous le seuil : [{ name, text }] ; sans sites, une seule, sans nom. `site` : ce site seulement. */
export function restockLines(a, site = null) {
  if (!a.sites?.length) return [{ name: null, text: capital(restockText(a)) }];
  return a.sites.filter((s) => s.triggered && (site === null || s.id === site))
    .map((s) => ({ name: s.name, text: restockText({ ...a, current: s.current }) }));
}

/** Compte de chaque site coché, comme le serveur : [{ name, current, triggered }]. `siteOf(emplacement)`. */
export function previewSites({ material_id, filament_id, color_name, unit, threshold }, watched, spools, siteOf) {
  const color = (color_name || "").trim().toLowerCase();
  const mine = spools.filter((s) => (s.status === "neuve" || s.status === "entamee") && (filament_id ? s.filament_id === filament_id
    : s.material_id === material_id && (!color || s.color_name.trim().toLowerCase() === color)));
  return watched.map(({ id, name }) => {
    const here = mine.filter((s) => siteOf(s.location) === id);
    const current = unit === "g" ? Math.round(here.reduce((sum, s) => sum + s.remaining_g, 0)) : here.filter((s) => s.status === "neuve").length;
    return { name, current, triggered: current < threshold };
  });
}

/** { target_label, current, triggered } ; null tant que la cible ou le seuil manquent. */
export function previewAlert({ material_id, filament_id, color_name, unit, threshold }, summaries, materials) {
  if ((!material_id && !filament_id) || !threshold) return null;
  let mine;
  let label;
  if (material_id) {
    const color = (color_name || "").trim();
    mine = summaries.filter((s) => s.material_id === Number(material_id)
      && (!color || s.color_name.trim().toLowerCase() === color.toLowerCase()));
    const m = materials.find((x) => x.id === Number(material_id));
    label = `${m ? m.name : "?"}${color ? ` ${color}` : ""} (toutes marques)`;
  } else {
    mine = summaries.filter((s) => s.filament_id === Number(filament_id));
    label = mine[0] ? mine[0].label : "?";
  }
  const current = unit === "g" ? Math.round(mine.reduce((sum, s) => sum + s.remaining_g, 0))
    : mine.reduce((sum, s) => sum + (s.counts.neuve || 0), 0);
  return { target_label: label, current, triggered: current < threshold };
}

/** Couleurs des références d'une matière (une fois chacune, sans tenir compte des majuscules), triées. */
export function materialColors(summaries, materialId) {
  const seen = new Map();
  for (const s of summaries) {
    if (s.material_id !== Number(materialId)) continue;
    const key = s.color_name.trim().toLowerCase();
    if (!seen.has(key)) seen.set(key, s.color_name.trim());
  }
  return [...seen.values()].sort((a, b) => a.localeCompare(b, "fr"));
}
