// Petits textes d'un filament et de ses réglages communs, sans répéter ce qui va de soi.
import { grams } from "./format.js";

const USUAL = { diameter_mm: 1.75, nominal_net_g: 1000 };

/** Ligne sous le nom d'un filament : diamètre et poids seulement s'ils sortent de l'ordinaire (1.75 mm, 1 kg), puis les codes-barres. */
export function filamentFacts(f) {
  const codes = f.barcodes?.length ?? 0;
  return [f.diameter_mm === USUAL.diameter_mm ? null : `${f.diameter_mm} mm`,
    f.nominal_net_g === USUAL.nominal_net_g ? null : grams(f.nominal_net_g),
    codes ? (codes === 1 ? "1 code-barres" : `${codes} codes-barres`) : null].filter(Boolean).join(" · ");
}

/** Matière à écrire après le modèle ; vide si le modèle la dit déjà (« PLA Basic », « PLA+ »), ou s'il n'y a pas de modèle. */
export function lineMaterial({ model, material }) {
  if (!model) return "";
  const word = material.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(?<![\\p{L}\\p{N}])${word}(?![\\p{L}\\p{N}])`, "iu").test(model) ? "" : material;
}

/** Ce qui est noté pour un filament, toutes couleurs confondues. */
export function lineSummary(l) {
  const own = l.colors.filter((c) => c.own_spec_count || c.own_settings_count).length;
  return [l.spec_count ? "Fiche fabricant" : null,
    l.settings_count ? (l.settings_count === 1 ? "1 buse réglée" : `${l.settings_count} buses réglées`) : null,
    own ? (own === 1 ? "1 couleur a ses propres réglages" : `${own} couleurs ont leurs propres réglages`) : null]
    .filter(Boolean).join(" · ") || "Rien de noté";
}
