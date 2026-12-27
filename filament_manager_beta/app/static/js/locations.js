// Emplacements de l'installation (AMS, supports externes, Stock, emplacements de stock, « Commandé »), lus une fois
// depuis api/locations puis gardés en mémoire ; à recharger après une modification dans Paramètres.
import { api } from "./api.js";

let cache = [];
let siteCache = []; // sites créés dans Paramètres (voir sites.js) ; vide sans sites

/** Charge (ou recharge avec force) la liste des emplacements ; renvoie la liste. */
export async function loadLocations(force = false) {
  if (force || !cache.length) [cache, siteCache] = await Promise.all([api.get("api/locations"), api.get("api/sites")]);
  return cache;
}

export const loadedLocations = () => cache;
export const loadedSites = () => siteCache;

/** Buse montée sur l'imprimante d'un emplacement (`code`) ou sur l'imprimante `printer_id` ; sinon celle de la page Buses. */
export function mountedNozzle(nozzles, { code = null, printer_id = null } = {}) {
  const place = cache.find((l) => (code ? l.code === code : printer_id && l.printer_id === printer_id));
  return nozzles.find((n) => n.id === place?.nozzle_id) ?? nozzles.find((n) => n.mounted);
}

/** Nom affiché d'un code d'emplacement (« AMS 1 · 2 », « Cave ») ; le code lui-même s'il est inconnu. */
export function locationLabel(code) {
  return cache.find((l) => l.code === code)?.label ?? code ?? "—";
}

/** Place d'imprimante (AMS ou support externe) : une bobine au plus. */
export function isPrinterLocation(code) {
  const kind = cache.find((l) => l.code === code)?.kind;
  return kind === "ams" || kind === "external";
}

/** Options [code, nom] pour une liste déroulante ; printer=false : seulement Stock et emplacements de stock. */
export function locationOptions({ printer = true } = {}) {
  return cache.filter((l) => printer || (l.kind !== "ams" && l.kind !== "external")).map((l) => [l.code, l.label]);
}

/** Options du menu « Lieu » de la liste des bobines : chaque AMS en entier (« @ams-<n> »), les supports
 *  externes, Stock et les emplacements de stock, puis « Commandé » (hors du stock). `list` : la liste des emplacements (le cache par défaut). */
export function placeFilterOptions(list = cache) {
  const printer = [];
  for (const l of list) {
    if (l.kind === "ams") {
      const value = `@ams-${l.code.slice(3, l.code.indexOf("-"))}`;
      if (!printer.some(([v]) => v === value)) printer.push([value, l.unit_name]);
    } else if (l.kind === "external") printer.push([l.code, l.label]);
  }
  const stock = list.filter((l) => l.kind === "stock" || l.kind === "storage").map((l) => [l.code, l.label]);
  return [["", "Tous"], ...(printer.length ? [["@printer", "Sur l'imprimante"], ...printer] : []),
    ["@stock", "Tout le stock"], ...stock,
    ...list.filter((l) => l.kind === "ordered").map((l) => [l.code, l.label])];
}
