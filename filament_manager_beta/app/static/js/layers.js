// « Retour » du téléphone (ou du navigateur) : ferme la fenêtre du dessus au lieu de quitter la page.
// Ouvrir une fenêtre ajoute une entrée à l'historique, numérotée par profondeur (history.state.fenetre).
// À la fermeture par la croix, l'entrée reste : la fenêtre suivante la reprend, et « retour » la saute tout seul. La retirer
// tout de suite (history.back) serait différé par le navigateur, et pourrait annuler une navigation lancée juste après.

const open = []; // fermetures des fenêtres ouvertes, de la première à celle du dessus
const depthOf = (state) => state?.fenetre || 0;
let depth = depthOf(history.state);
let address = location.href;

/** Une fenêtre s'ouvre ; `close` la ferme comme sur « Annuler ». Renvoie de quoi la retirer, à appeler à sa fermeture. */
export function openLayer(close) {
  open.push(close);
  if (depth < open.length) {
    depth = open.length;
    history.pushState({ fenetre: depth }, "");
  }
  address = location.href;
  return () => {
    const i = open.indexOf(close);
    if (i >= 0) open.splice(i, 1);
  };
}

// navigation sans « popstate » (selon le navigateur) : la nouvelle page repart de sa propre profondeur
window.addEventListener("hashchange", () => { depth = depthOf(history.state); address = location.href; });

window.addEventListener("popstate", (e) => {
  const before = depth;
  depth = depthOf(e.state);
  const moved = location.href !== address;
  address = location.href;
  if (moved || depth >= before) return; // autre page : app.js s'en occupe
  if (open.length > depth) while (open.length > depth) open.pop()();
  else history.back(); // entrée d'une fenêtre déjà fermée : on continue jusqu'à la page d'avant
});
