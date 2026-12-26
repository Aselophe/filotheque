// « retour » du téléphone ferme ce qui est ouvert par-dessus la page, sans la quitter : ouvrir une fenêtre ajoute une étape à
// l'historique du navigateur, numérotée par profondeur (history.state.depth).
// Une fenêtre fermée autrement laisse son étape : la fenêtre suivante la reprend, et « retour » la saute tout seul. La retirer
// aussitôt (history.back) serait différé par le navigateur, et pourrait annuler une navigation lancée juste après la fermeture.

const open = []; // fermetures, de la plus ancienne fenêtre à celle du dessus
const depthOf = (state) => state?.depth || 0;
let depth = depthOf(globalThis.history?.state); // « ?. » : lu aussi par les tests, hors du navigateur
let address = globalThis.location?.href;
let ignoreUntil = 0; // le geste qui a fermé recule peut-être aussi de lui-même : ce recul-là est déjà fait

function onBack(e) {
  const before = depth;
  depth = depthOf(e.state);
  const moved = location.href !== address;
  address = location.href;
  if (moved || depth >= before) return; // autre page : app.js ferme ce qui est ouvert
  if (open.length > depth) while (open.length > depth) open.pop()();
  else if (Date.now() < ignoreUntil) ignoreUntil = 0;
  else history.back(); // étape d'une fenêtre déjà fermée : on continue jusqu'à la page d'avant
}

if (globalThis.window) {
  window.addEventListener("popstate", onBack);
  // navigation sans « popstate » (selon le navigateur) : la nouvelle page repart de sa propre profondeur
  window.addEventListener("hashchange", () => { depth = depthOf(history.state); address = location.href; });
}

/** À l'ouverture : `close` est appelée par « retour ». Renvoie la fonction à appeler à la fermeture, quelle qu'en soit la cause ;
 *  `wait` : le geste qui a fermé recule peut-être déjà de lui-même. */
export function backStep(close) {
  open.push(close);
  address = location.href; // a pu changer sans navigation (history.replaceState)
  if (depth < open.length) {
    depth = open.length;
    history.pushState({ depth }, "");
  }
  return (wait = false) => {
    const i = open.indexOf(close);
    if (i < 0) return;
    open.splice(i, 1);
    if (wait) ignoreUntil = Date.now() + 300;
  };
}
