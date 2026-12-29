// Paramètres > Timelapse : l'activer, combien de vidéos garder, tout effacer.
import { api } from "../api.js";
import { fileSize } from "../format.js";
import { confirmBox, field, h, select, setText, toast, whileBusy } from "../ui.js";

const URL = "api/prints/timelapse";
const COUNTS = [["5", "Les 5 dernières"], ["10", "Les 10 dernières"], ["20", "Les 20 dernières"], ["50", "Les 50 dernières"], ["toutes", "Toutes"]];
const SPACES = [["200", "200 Mo"], ["500", "500 Mo"], ["1000", "1 Go"], ["2000", "2 Go"], ["5000", "5 Go"]];
const TROUBLE = {
  noir: "La dernière photo était trop sombre : allumez la lumière de l'imprimante.",
  camera: "La caméra n'a pas répondu : vérifiez qu'elle s'affiche dans Home Assistant.",
  sans_camera: "Home Assistant ne donne pas la caméra de cette imprimante : pas de timelapse.",
  sans_couche: "Home Assistant ne donne pas la couche en cours de cette imprimante : pas de timelapse.",
  plein: "Il reste trop peu de place sur le disque de Home Assistant pour prendre des photos.",
};

export const videoCount = (n) => (n === 1 ? "1 vidéo" : `${n} vidéos`);
export const shotCount = (n) => (n === 0 ? "Impression en cours : aucune photo pour l'instant." : n === 1 ? "Impression en cours : 1 photo prise."
  : `Impression en cours : ${n} photos prises.`);

export async function filmCard() {
  let state = await api.get(URL);
  const live = h("div", {}), used = h("p", { class: "strong" });
  let turn = 0; // une réponse demandée avant un choix ne le remplace pas

  const box = h("input", { type: "checkbox", onchange: () => save(() => api.put(URL, { on: box.checked })) });
  const countSel = select(COUNTS, state.count), mbSel = select(SPACES, state.mb);
  const clear = h("button", { type: "button", class: "btn danger", onclick: async () => {
    if (!(await reload())) return;
    const { count, bytes } = state.films;
    if (await confirmBox(`Effacer ${videoCount(count)} (${fileSize(bytes)}) ? Vos impressions et leurs images restent.`, "Effacer les vidéos", true)) {
      await save(() => api.del(`${URL}/videos?confirmed=${count}`), "Vidéos effacées");
    }
  } }, "Effacer les vidéos");
  const kept = h("div", {}, field("Vidéos gardées", countSel),
    field("Place maximale", mbSel, "Dès que l'une des deux limites est atteinte, les plus anciennes vidéos sont effacées."), used,
    h("div", { class: "actions" }, clear));

  const busy = (fn) => { turn++; return whileBusy([box, countSel, mbSel, clear], fn); };

  /** Chiffres du moment, avant d'annoncer ce qui part. */
  async function reload() {
    let ok = false;
    await busy(async () => { state = await api.get(URL); ok = true; });
    if (!ok) draw();
    return ok;
  }
  async function save(send, done = "Paramètres enregistrés") {
    await busy(async () => { state = await send(); toast(done, "ok"); });
    draw(); // en échec : l'ancien choix revient
  }
  const choose = (sel, key) => sel.addEventListener("change", async () => {
    const value = sel.value;
    if (!(await reload())) return;
    const { count, bytes } = state[`${key}_erases`][value];
    if (!count || await confirmBox(`Ce choix efface maintenant ${videoCount(count)} (${fileSize(bytes)}). Vos impressions et leurs images restent.`, "Effacer", true)) {
      await save(() => api.put(URL, { [key]: value, confirmed: count }));
    }
    draw();
    sel.focus();
  });
  choose(countSel, "count");
  choose(mbSel, "mb");

  function draw() {
    box.checked = state.on;
    countSel.value = state.count;
    mbSel.value = state.mb;
    kept.hidden = !state.on && !state.films.count;
    clear.disabled = !state.films.count;
    setText(used, state.films.count ? `${videoCount(state.films.count)} · ${fileSize(state.films.bytes)}` : "Aucune vidéo pour l'instant.");
    live.replaceChildren(...(state.on ? state.now : []).map((n) => h("p", { class: "hint" },
      state.now.length > 1 ? [h("span", { translate: "no" }, n.printer), " · "] : null, h("span", {}, shotCount(n.shots)),
      n.trouble ? [" ", h("strong", {}, TROUBLE[n.trouble])] : null)));
  }
  draw();
  // carte ouverte pendant une impression : le nombre de photos avance
  const timer = setInterval(() => {
    if (!live.isConnected) { clearInterval(timer); return; }
    if (state.on && live.offsetParent && !document.hidden && !box.disabled) {
      const mine = turn;
      api.get(URL).then((next) => { if (mine === turn) { state = next; draw(); } }).catch(() => {});
    }
  }, 10_000);
  return h("section", { class: "card timelapse" },
    h("h2", {}, "Timelapse"),
    h("label", { class: "check" }, box, "Faire un timelapse de chaque impression"),
    h("p", { class: "hint" }, "Une photo est prise à chaque couche. La vidéo arrive dans l'historique des impressions, quelques minutes après la fin. Laissez la lumière de l'imprimante allumée."),
    live, kept);
}
