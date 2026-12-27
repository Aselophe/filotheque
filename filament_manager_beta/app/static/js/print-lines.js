// Lignes « bobine + grammes » d'une impression : à valider sur l'accueil, ou notée à la main.
import { api } from "./api.js";
import { grams } from "./format.js";
import { parseGrams } from "./parse.js";
import { siteOptions } from "./sites.js";
import { h, numberInput, readNumber, setText, swatch } from "./ui.js";

/** Bobines en stock qu'on peut choisir, celles en place sur une imprimante d'abord. */
export async function usableSpools() {
  const onPrinter = (s) => /^(AMS|EXT)/.test(s.location);
  return (await api.get("api/spools")).filter((s) => s.status === "neuve" || s.status === "entamee")
    .sort((a, b) => onPrinter(b) - onPrinter(a) || a.label.localeCompare(b.label, "fr") || a.id - b.id);
}

/** Lignes à envoyer ; `rows` : [{ place, spool_id, grams }]. Erreur si un poids n'a pas de bobine, ou si tout est à 0. */
export function linesToApply(rows) {
  if (rows.some((r) => r.grams < 0)) throw new Error("Grammes : nombre invalide");
  const used = rows.filter((r) => r.grams > 0);
  const orphan = used.find((r) => !r.spool_id);
  if (orphan) throw new Error(orphan.place ? `Choisissez la bobine de ${orphan.place}, ou mettez 0 g` : "Choisissez une bobine, ou mettez 0 g");
  if (!used.length) throw new Error("Indiquez au moins un poids à retirer");
  return used.map((r) => ({ spool_id: r.spool_id, grams: r.grams }));
}

/** Ce qui arrivera à une bobine où il reste `left` grammes si on en retire `g`, ou null ; `ranOut` : l'AMS l'a vue se vider. */
export function lineWarning(g, left, ranOut) {
  if (!(g > 0) || left === undefined) return null;
  if (ranOut) return g >= left ? "L'AMS a vu cette bobine se vider : elle passera à « Terminée »."
    : `L'AMS a vu cette bobine se vider, mais il en resterait ${grams(left - g)} selon l'appli. Si elle est finie, touchez « Bobine finie » sur sa place.`;
  if (left === 0) return "Déjà à 0 g selon l'appli : notez d'abord son vrai restant.";
  return g >= left ? `Il n'en reste que ${grams(left)} selon l'appli : elle sera à vérifier.` : null;
}

/** Éditeur : { el, add(ligne), clear(), read(), showSite(site, suggest) }. Ligne : { place, spool_id, label, color_hex, grams, mm, changed, remaining_g, ran_out }.
 *  showSite : ses bobines d'abord ; `suggest(ligne)` : nouvelle proposition des lignes dont la bobine n'a pas été choisie à la main.
 *  Sans spool_id, la bobine se choisit dans `spools` ; `onTotal(grammes)` à chaque changement. */
export function linesEditor(spools, onTotal) {
  const list = h("ul", { class: "list" });
  let rows = [];
  let seq = 0;
  let first; // site dont les bobines sont proposées d'abord
  const fillSpools = (sel, value) => {
    sel.replaceChildren(h("option", { value: "" }, "Choisir la bobine…"), ...siteOptions(spools, (s) => s.site_id, (s) => [s.id, `${s.label} · n° ${s.id}`], first));
    sel.value = String(value ?? "");
    return sel;
  };

  function draw() {
    let total = 0;
    for (const r of rows) {
      const g = parseGrams(r.input.value) || 0;
      total += Math.max(0, g);
      const s = r.spool(), text = lineWarning(g, s?.remaining_g, Boolean(r.l.ran_out) && s?.id === r.l.spool_id);
      r.warning.hidden = !text;
      if (text) setText(r.warning, text);
    }
    onTotal(total);
  }

  function add(l) {
    const input = numberInput(l.grams ?? "", "0");
    const what = l.place || (l.spool_id ? l.label : `bobine ${++seq}`);
    input.setAttribute("aria-label", `Grammes, ${what}`);
    const choice = l.spool_id && !l.choose ? null : fillSpools(h("select", { "aria-label": `Bobine de ${what}` }), l.spool_id);
    const warning = h("span", { class: "print-warning", hidden: true });
    const row = { l, input, warning, choice, spool: () => (choice ? spools.find((s) => String(s.id) === choice.value) : { ...l, id: l.spool_id }) };
    // longueur seule (Cura) : le poids dépend de la bobine choisie
    const weigh = async () => {
      const s = row.spool();
      if (!l.mm || !s) return;
      input.value = (await api.get(`api/prints/weight?spool_id=${s.id}&mm=${l.mm}`)).grams;
      draw();
    };
    choice?.addEventListener("change", () => { row.mine = true; draw(); weigh(); });
    row.weigh = weigh;
    input.addEventListener("input", draw);
    const sub = l.sub ?? (choice ? l.place : `${l.place ? `${l.place} · ` : ""}n° ${l.spool_id}`);
    row.el = h("li", { class: "print-line" },
      l.color_hex ? swatch(l.color_hex, "dot", l.translucent) : null,
      h("span", { class: "row-main" },
        choice || h("a", { class: "row-title", href: `#/bobine/${l.spool_id}` }, l.label),
        sub ? h("span", { class: "row-sub" }, sub) : null,
        l.changed ? h("span", { class: "print-warning" }, "Restant déjà modifié depuis cette impression : vérifiez avant de retirer.") : null,
        warning),
      h("span", { class: "print-grams" }, input, h("span", { class: "hint" }, "g")));
    rows.push(row);
    list.append(row.el);
    weigh();
    draw();
  }

  return { el: list, add,
    showSite(site, suggest = null) {
      first = site;
      for (const r of rows.filter((x) => x.choice)) {
        const again = suggest && r.l.choose && !r.mine;
        fillSpools(r.choice, again ? suggest(r.l) : r.choice.value);
        if (again) r.weigh();
      }
      draw();
    },
    clear() { rows = []; list.replaceChildren(); draw(); },
    get length() { return rows.length; },
    read: () => linesToApply(rows.map((r) => ({ place: r.l.place, spool_id: r.spool()?.id,
      grams: readNumber(r.input, parseGrams, "Grammes") }))) };
}
