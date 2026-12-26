// « retour » du téléphone ferme ce qui est ouvert par-dessus la page, sans la quitter : chaque fenêtre ajoute une étape à
// l'historique du navigateur, et la retire en se fermant autrement.
let seq = 0;
let leaving = false; // retour demandé ici, pas encore fait
const open = []; // de la plus ancienne à celle du dessus : { id, close, added }
const step = () => history.state?.step;
const known = () => open.some((o) => o.id === step());

/** Met l'historique d'accord avec ce qui est ouvert : une étape sans fenêtre est quittée, une fenêtre sans étape reçoit la sienne. */
function settle() {
  if (leaving) return;
  if (step() && !known()) {
    leaving = true;
    history.back();
    return;
  }
  for (const o of open) if (!o.added) { o.added = true; history.pushState({ step: o.id }, ""); }
}

function onBack() {
  if (leaving) leaving = false;
  else while (open.length && open.at(-1).id !== step()) open.pop().close(); // « retour », ou autre page
  settle();
}

/** À l'ouverture : `close` est appelée par « retour ». Renvoie la fonction à appeler à la fermeture, quelle qu'en soit la cause ;
 *  `wait` : le geste qui a fermé recule peut-être déjà de lui-même. */
export function backStep(close) {
  window.addEventListener("popstate", onBack); // la même fonction : ajoutée une seule fois
  const own = { id: `${Date.now()}-${++seq}`, close, added: false };
  const free = !leaving && step() && !known(); // étape d'une fenêtre qui vient de se fermer : reprise
  open.push(own);
  if (free) { own.added = true; history.replaceState({ step: own.id }, ""); } else settle();
  return (wait = false) => {
    const i = open.indexOf(own);
    if (i < 0) return;
    open.splice(i, 1);
    setTimeout(settle, wait ? 300 : 0);
  };
}
