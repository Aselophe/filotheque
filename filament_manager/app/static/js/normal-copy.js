// Bêta : données du module normal recopiées chaque nuit. Question sur l'accueil quand ce n'est pas sûr, et interrupteur des Paramètres.
import { api } from "./api.js";
import { dateTimeFr, setCurrency } from "./format.js";
import { loadLocations } from "./locations.js";
import { confirmBox, h, setText, toast, whileBusy } from "./ui.js";

const URL = "api/backup/normal/auto";
const WHY = {
  premiere: "La bêta peut reprendre vos bobines du module normal, puis rester à jour chaque nuit.",
  saisies: "Vous avez saisi des choses dans la bêta depuis la dernière copie. Les remplacer par les données du module normal ?",
  impressions: "La bêta a suivi des impressions que le module normal n'a pas. Remplacer quand même les données de la bêta ?",
  moins: "Le module normal a beaucoup moins de bobines que la bêta. Vérifiez-le avant de remplacer les données de la bêta.",
};

export const confirmCopy = (label) => confirmBox("Toutes les données de la bêta seront remplacées par celles du module normal. "
  + "Une copie de sécurité est conservée.", label, true,
"Êtes-vous sûr ? Ce que vous avez saisi dans la bêta sera remplacé. Le module normal n'est pas modifié.");

/** Après une copie : va chercher les images des impressions, sans faire attendre. */
export async function fetchPictures() {
  const r = await api.post("api/backup/normal/pictures").catch(() => null); // la bêta réessaie toute seule
  if (!r?.count) return;
  toast(r.count === 1 ? "1 image d'impression reprise" : `${r.count} images d'impression reprises`, "ok");
}

/** Carte de l'accueil, ou null s'il n'y a rien à demander. */
export async function askCard(refresh) {
  const state = await api.get(URL).catch(() => null); // l'accueil s'affiche même sans la réponse
  if (!state?.ask || !WHY[state.ask]) return null;
  const replace = h("button", { type: "button", class: "btn primary", onclick: async () => {
    if (!await confirmCopy("Remplacer")) return;
    await whileBusy([replace, keep], async () => {
      await api.post("api/backup/normal");
      setCurrency((await api.get("api/settings")).currency);
      await loadLocations(true);
      toast("Données copiées", "ok");
      fetchPictures();
      await refresh();
    });
  } }, "Remplacer");
  const keep = h("button", { type: "button", class: "btn", onclick: () => whileBusy([replace, keep], async () => {
    await api.put(URL, { on: false });
    toast("La copie de chaque nuit est arrêtée. Pour la remettre : Paramètres > Données du module normal.", "ok");
    await refresh();
  }) }, "Garder la bêta");
  return h("section", { class: "card" },
    h("h2", {}, "Données du module normal"),
    h("p", {}, WHY[state.ask]),
    h("div", { class: "actions" }, keep, replace));
}

/** Interrupteur « chaque nuit » et date de la dernière copie. */
export function nightlySwitch() {
  const box = h("input", { type: "checkbox", disabled: true, onchange: () => whileBusy([box], async () => {
    try {
      show(await api.put(URL, { on: box.checked }));
      toast("Paramètres enregistrés", "ok");
    } catch (e) {
      box.checked = !box.checked;
      throw e;
    }
  }) });
  const last = h("p", { class: "hint" }), images = h("p", { class: "hint" });
  const show = (state) => {
    box.checked = state.on;
    setText(last, state.copied_at ? `Dernière copie : ${dateTimeFr(state.copied_at)}` : "Aucune copie pour l'instant.");
    const seen = state.pictures;
    setText(images, !seen ? "Images des impressions : pas encore demandées au module normal."
      : seen.problem === "injoignable" ? "Images des impressions : le module normal n'a pas répondu. Vérifiez qu'il est démarré ; nouvel essai dans dix minutes."
        : seen.problem ? "Images des impressions : la reprise a échoué. Le détail est dans le journal du module, dans Home Assistant."
          : `Images des impressions à jour : ${dateTimeFr(seen.at)}`);
  };
  api.get(URL).then((state) => {
    show(state);
    box.disabled = false;
  }).catch((e) => setText(last, e.message));
  return h("div", {},
    h("label", { class: "check" }, box, "Recopier chaque nuit"),
    h("p", { class: "hint" }, "Si vous avez saisi quelque chose dans la bêta, l'accueil vous demande avant de le remplacer."),
    last, images);
}
