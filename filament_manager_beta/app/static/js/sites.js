// Sites (un pays, une maison…) : choix affiché sur l'accueil et les bobines, et listes groupées par site. Sans site créé dans
// Paramètres > Mon installation, rien de tout cela ne se voit.
import { loadedLocations, loadedSites, loadLocations } from "./locations.js";
import { attempt, h } from "./ui.js";

const KEY = "filotheque-site";
let kept; // choix de cette visite, si l'appareil ne peut rien garder

export const severalSites = () => loadedSites().length > 1;

/** Site choisi sur cet appareil ; null : tous (aussi quand il n'existe plus). */
export function chosenSite() {
  let id = kept;
  try { id ??= Number(localStorage.getItem(KEY)); } catch { /* rien de gardé */ }
  return loadedSites().some((s) => s.id === id) ? id : null;
}

function choose(id) {
  kept = id ?? 0;
  try { localStorage.setItem(KEY, String(kept)); } catch { /* choix gardé pour cette visite seulement */ }
}

/** « Tous » et un bouton par site ; null sans sites. `onChange` redessine la page. */
export function siteBar(onChange) {
  if (!severalSites()) return null;
  const now = chosenSite();
  const chip = (id, name, own) => h("button", { type: "button", class: "facet-chip", "aria-pressed": String(id === now), "data-site": id ?? "",
    translate: own ? "no" : null, onclick: () => attempt(async () => {
      if (id === chosenSite()) return;
      await loadLocations(true); // sans réponse du module, la page reste comme elle est
      choose(id);
      await onChange();
      document.querySelector(`.site-bar [data-site="${id ?? ""}"]`)?.focus({ preventScroll: true }); // la page est redessinée
    }) }, name);
  return h("div", { class: "facet-chips site-bar", role: "group", "aria-label": "Site" },
    chip(null, "Tous les sites", false), loadedSites().map((s) => chip(s.id, s.name, true)));
}

export const siteName = (id) => loadedSites().find((s) => s.id === id)?.name ?? null;

/** Site d'un emplacement ; undefined sans sites. */
export const siteOf = (code) => loadedLocations().find((l) => l.code === code)?.site_id;

/** Site d'une imprimante ; undefined sans sites. */
export const printerSite = (id) => loadedLocations().find((l) => l.printer_id && l.printer_id === id)?.site_id;

/** Emplacement par défaut : celui du site, « Stock » sinon. */
export const defaultPlace = (site = chosenSite()) => loadedSites().find((s) => s.id === site)?.stock ?? "STOCK";

/** Nom d'un emplacement, avec son site s'il ne le dit pas déjà : « Cave · France », « Stock France ». */
export function placeWithSite(code) {
  const l = loadedLocations().find((x) => x.code === code), site = siteName(l?.site_id);
  return !l ? code : !site || l.label.toLowerCase().includes(site.toLowerCase()) ? l.label : `${l.label} · ${site}`;
}

/** [{ name, items }], `idOf(x)` donnant le site de chacun : le site `first`, puis les autres ; ce qui n'est dans aucun (« Commandé ») à la fin, sans nom. Un seul groupe
 *  sans nom quand il n'y a pas de sites. */
export function groupBySite(items, idOf, first = chosenSite()) {
  if (!severalSites()) return items.length ? [{ name: null, items }] : [];
  const ids = [...loadedSites().map((s) => s.id)].sort((a, b) => (b === first) - (a === first));
  return [...ids, null].map((id) => ({ name: siteName(id), items: items.filter((x) => (idOf(x) ?? null) === id) }))
    .filter((g) => g.items.length);
}

/** <option> d'une liste, sous le nom de leur site ; `toOption(x)` : [valeur, texte]. */
export function siteOptions(items, idOf, toOption, first) {
  const option = (x) => { const [value, text] = toOption(x); return h("option", { value: String(value) }, text); };
  return groupBySite(items, idOf, first).flatMap((g) => (g.name ? h("optgroup", { label: g.name }, g.items.map(option)) : g.items.map(option)));
}

/** Remplit une liste d'emplacements ([[code, nom]]) et choisit `value`. */
export function fillPlaces(select, places, value) {
  select.replaceChildren(...siteOptions(places, ([code]) => siteOf(code), (p) => p));
  select.value = value;
  return select;
}
