// Barre de recherche : loupe, croix pour effacer et, sur demande, lecture d'un code-barres.
import { icon } from "./icons.js";
import { h } from "./ui.js";

/** Habille un champ de recherche ; `extra` : bouton de plus au bout de la barre. Effacer prévient le champ comme une frappe. */
export function searchBar(input, extra = null) {
  const clear = h("button", { type: "button", class: "search-btn", "aria-label": "Effacer la recherche", title: "Effacer la recherche",
    onclick: () => {
      input.value = "";
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus();
    } }, icon("fermer"));
  const el = h("div", { class: "searchbar" }, icon("recherche", "icon search-icon"), input, clear, extra);
  const update = () => { clear.hidden = !input.value; };
  input.addEventListener("input", update);
  update();
  /** À appeler quand le texte change sans frappe (« Effacer les filtres »). */
  el.update = update;
  return el;
}
