// Paramètres, en cinq groupes, ce qui se règle d'abord en haut : Imprimantes (installation, suivi, historique et images), Listes et
// alertes (alertes de stock, marques, matières, fournisseurs, types de buse, avertissements), Affichage (apparence, accueil,
// commandes, devise), Sauvegardes (fichier, automatique, copie du module normal), À propos (version, aide).
import { aboutCard } from "../about.js";
import { openAlertDialog } from "../alert-dialog.js";
import { alertRule, currentText } from "../alerts.js";
import { severalSites, siteName } from "../sites.js";
import { appearanceCard } from "../theme.js";
import { icon } from "../icons.js";
import { api } from "../api.js";
import { foldCard } from "../fold-card.js";
import { dateFr, dateTimeFr, fileSize, grams } from "../format.js";
import { loadedSites, loadLocations } from "../locations.js";
import { confirmCopy, fetchPictures, nightlySwitch } from "../normal-copy.js";
import { parseGrams } from "../parse.js";
import {
  attempt, confirmBox, field, formModal, go, h, numberInput, readNumber, select, setText, toast, whileBusy,
} from "../ui.js";
import { CURRENCIES, setCurrency } from "../format.js";
import { contactLinks } from "../contact.js";
import { currentLang } from "../i18n.js";
import { printsSettingsCard } from "./prints-settings.js";
import { filmCard } from "./film-settings.js";
import { storageCard } from "./storage-settings.js";
import { SIMPLE_UP_TO } from "../orders-grouping.js";

// Chemin de la copie de sécurité de la dernière restauration (affiché après le rechargement de la page).
let lastSafetyCopy = null;

// Listes gérées : chemin d'API, titres et libellés ; `tare` = champ « poids de la bobine vide » (marques).
const LISTS = [
  { path: "api/materials", title: "Matières", what: "la matière", addLabel: "Nouvelle matière" },
  { path: "api/brands", title: "Marques", what: "la marque", addLabel: "Nouvelle marque", tare: true },
  { path: "api/suppliers", title: "Fournisseurs", what: "le fournisseur", addLabel: "Nouveau fournisseur", contact: true },
  { path: "api/nozzle-types", title: "Types de buse", what: "le type de buse", addLabel: "Nouveau type de buse" },
  { path: "api/warnings", title: "Avertissements", what: "l'avertissement", addLabel: "Nouvel avertissement" },
];

const TARE_LABEL = "Poids de la bobine vide (g)";

export async function render(root, _params, query = {}) {
  const [app, version] = await Promise.all([api.get("api/settings"), api.get("api/health").then((x) => x.version, () => null)]);
  const cards = await Promise.all(LISTS.map(listCard));
  const [safetyCopies, autoBackups] = await Promise.all([
    api.get("api/backup/safety-copies"), api.get("api/backup/auto")]);
  root.append(
    h("div", { class: "page-head" }, h("h1", {}, "Paramètres")),
    groupTitle("Imprimantes"),
    await installationCard(app),
    printsSettingsCard(app),
    await storageCard(),
    await filmCard(),
    groupTitle("Listes et alertes"),
    await alertsCard(app),
    ...cards,
    groupTitle("Affichage"),
    appearanceCard(),
    homeCard(app),
    ordersCard(app),
    currencyCard(app),
    groupTitle("Sauvegardes"),
    backupCard(safetyCopies),
    autoBackupCard(app, autoBackups),
    ...(app.beta ? [normalCard()] : []),
    groupTitle("À propos"),
    aboutCard({ version, beta: app.beta }));
  foldSections(root, query.ouvrir);
  root.querySelector(".page-head").after(groupIndex(root));
  compactRowActions(root);
}

const ROW_ICONS = { Modifier: "modifier", Renommer: "modifier", Supprimer: "supprimer", Retirer: "retirer" };

/** Boutons « Modifier », « Renommer », « Supprimer » et « Retirer » des lignes : une icône au lieu du mot. Le mot reste leur
 *  nom (lecteurs d'écran, info-bulle). Les listes se redessinent : les nouveaux boutons sont transformés aussi. */
function compactRowActions(root) {
  const convert = () => {
    for (const b of root.querySelectorAll(".row-actions button.btn.small:not(.icon-btn)")) {
      const name = b.textContent.trim();
      if (!ROW_ICONS[name]) continue;
      b.classList.add("icon-btn");
      b.setAttribute("aria-label", name);
      b.title = name;
      b.replaceChildren(icon(ROW_ICONS[name]));
    }
  };
  convert();
  new MutationObserver(convert).observe(root, { childList: true, subtree: true });
}

const OPEN_KEY = "filotheque-parametres-ouverts";
const slug = (t) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

function openSet() {
  try { return new Set(JSON.parse(sessionStorage.getItem(OPEN_KEY) || "[]")); } catch { return new Set(); }
}
function saveOpen(set) {
  try { sessionStorage.setItem(OPEN_KEY, JSON.stringify([...set])); } catch { /* gardé pour cette page seulement */ }
}

// À quoi sert chaque section, pour qui découvre l'application : clé du titre (slug) -> phrase, lue sans rien ouvrir.
const ABOUT = {
  "apparence": "La langue, les couleurs et le mode clair ou sombre de l'application.",
  "accueil": "Les réglages d'impression affichés sur l'accueil pour chaque bobine en place : tous, les températures seulement, ou aucun.",
  "commandes": "Comment la liste des commandes est rangée, et si celles dont il ne reste aucune bobine sont grisées, masquées ou affichées.",
  "devise-et-heure": "La monnaie affichée pour les prix, et le fuseau horaire des dates (celui de Home Assistant).",
  "mon-installation": "Vos imprimantes, avec ou sans AMS, et vos lieux de rangement : tous les endroits où mettre une bobine.",
  "alertes-de-stock": "Être prévenu quand il est temps de racheter un filament.",
  "suivi-des-impressions": "Compter le filament utilisé quand une impression finit, et prévenir s'il n'en reste pas assez. Facultatif, pour toute imprimante 3D connue de Home Assistant.",
  "historique-et-images": "Combien de temps garder vos impressions et les images des pièces, et la place qu'elles prennent.",
  "timelapse": "Une petite vidéo de chaque impression, avec une photo par couche. Pour les imprimantes Bambu Lab dont la caméra est dans Home Assistant.",
  "matieres": "Les types de filament (PLA, PETG, ASA…) à choisir quand vous créez un filament.",
  "marques": "Les fabricants de vos filaments, avec le poids de leur bobine vide pour calculer le restant à la balance.",
  "fournisseurs": "Les boutiques où vous achetez, à choisir dans une commande, avec leur site et leur contact.",
  "types-de-buse": "Les sortes de buses (laiton, acier trempé…) à choisir quand vous ajoutez une buse.",
  "avertissements": "Vos rappels, comme « Appliquer de la colle » : cochez-les sur un filament, ils s'affichent quand vous mettez une de ses bobines sur l'imprimante.",
  "sauvegarde": "Garder toutes vos données dans un fichier, ou les remettre à partir d'un fichier.",
  "sauvegarde-automatique": "Une copie de vos données chaque jour, sans rien faire. Choisissez où la garder, désactivez-la, ou revenez à un jour précédent.",
  "aide-et-version": "La version installée, le mode d'emploi, les nouveautés, et où signaler un problème.",
  "donnees-du-module-normal": "Essayer la bêta avec vos vraies bobines, copiées du module normal. Remplace les données de la bêta ; le module normal n'est pas modifié.",
};

/** Chaque carte devient repliable : seuls son titre et sa phrase d'explication se voient, un toucher
 *  l'ouvre ou la ferme. Les cartes ouvertes sont retenues le temps de la visite ; « ?ouvrir=<section> » (lien d'une autre page) en ouvre une d'office.
 */
function foldSections(root, openKey) {
  const opened = openSet();
  if (openKey) {
    opened.add(openKey);
    saveOpen(opened);
  }
  const cards = [...root.querySelectorAll(":scope > section.card")].filter((c) => c.querySelector("h2"));
  cards.forEach((card) => {
    const h2 = card.querySelector("h2");
    const key = slug(h2.textContent);
    card.dataset.key = key;
    card.classList.add("anchored");
    card.id ||= `section-${key}`;
    const button = foldCard(card, opened.has(key), (open) => {
      const now = openSet();
      if (open) now.add(key); else now.delete(key);
      saveOpen(now);
    });
    if (ABOUT[key]) {
      // la phrase s'ouvre au toucher comme le titre ; au clavier, le bouton du titre suffit
      const about = h("p", { class: "fold-about", id: `a-quoi-sert-${key}`, onclick: () => button.click() }, ABOUT[key]);
      button.setAttribute("aria-describedby", about.id);
      h2.after(about);
    }
  });
}

const groupTitle = (title) => h("h2", { class: "settings-group anchored" }, title);

/** Les groupes en pastilles, collées en haut : un toucher y amène. */
function groupIndex(root) {
  return h("nav", { class: "section-index", "aria-label": "Sections" },
    [...root.querySelectorAll(".settings-group")].map((title) => h("button", { type: "button", class: "index-chip",
      onclick: () => title.scrollIntoView({ behavior: "smooth", block: "start" }) }, title.textContent)));
}

// ---------- Alertes de stock ----------

/** Où annoncer les alertes : nulle part, dans Home Assistant, ou sur un appareil ; enregistré dès le choix. */
function notifyField(app) {
  const options = [["off", "Non, seulement sur l'accueil"], ["persistent", "Dans Home Assistant (la cloche)"]];
  // appareil enregistré : montré tout de suite, même si Home Assistant ne le propose pas ou plus
  if (!options.some(([v]) => v === app.notify_target)) {
    options.push([app.notify_target, app.notify_target.replace(/^(entity:)?notify\./, "")]);
  }
  const sel = select(options, app.notify_target);
  const hint = h("span", { class: "hint" }, "Recherche de vos appareils…");
  // demandé à part : Home Assistant peut être lent à répondre, la page ne l'attend pas
  api.get("api/notifications/targets").then(({ available, targets }) => {
    const known = new Set(options.map(([v]) => v));
    sel.append(...targets.filter((d) => !known.has(d.value)).map((d) => h("option", { value: d.value }, d.label)));
    setText(hint, available
      ? "Votre téléphone est dans la liste s'il utilise l'application Home Assistant. Un seul message par alerte, dans les 5 minutes."
      : "Home Assistant ne répond pas : vos appareils ne peuvent pas être proposés.");
  }).catch((e) => setText(hint, e.message));
  const trial = h("button", { type: "button", class: "btn small", hidden: app.notify_target === "off", onclick: () =>
    whileBusy([trial], async () => {
      await api.post("api/notifications/test", { target: sel.value, lang: currentLang() });
      toast("Essai envoyé", "ok");
    }) }, "Envoyer un essai");
  sel.addEventListener("change", () => attempt(async () => {
    await api.put("api/settings", { notify_target: sel.value, notify_lang: currentLang() });
    trial.hidden = sel.value === "off";
    toast("Paramètres enregistrés", "ok");
  }));
  return h("div", { class: "notify-field" },
    field("Me prévenir par un message", sel), hint, trial);
}

/** Alertes « À racheter » : liste en phrases, ajout, modification, suppression ; appareil à prévenir. */
async function alertsCard(app) {
  const list = h("ul", { class: "list" });

  async function refresh() {
    const alerts = await api.get("api/stock-alerts");
    list.replaceChildren(...(alerts.length ? alerts.map(alertRow)
      : [h("li", { class: "muted empty-list" }, "Aucune alerte.")]));
  }

  function alertRow(a) {
    return h("li", { class: "row item-row" },
      h("span", { class: "row-main" },
        h("span", { class: "row-title" }, a.target_label),
        a.sites.length ? [h("span", { class: "row-sub" }, alertRule(a)), a.sites.map((s) => h("span", { class: "row-sub" }, h("span", { translate: "no" }, s.name),
          " : ", currentText(a.unit, s.current), s.triggered ? h("strong", { class: "low-text" }, " · à racheter") : null))]
          : h("span", { class: "row-sub" }, alertRule(a), " · aujourd'hui : ", currentText(a.unit, a.current),
            a.triggered ? h("strong", { class: "low-text" }, " · à racheter") : null)),
      h("span", { class: "row-actions" },
        h("button", { type: "button", class: "btn small", onclick: async () => {
          if (await openAlertDialog({ alert: a })) {
            toast("Alerte enregistrée", "ok");
            await attempt(refresh);
          }
        } }, "Modifier"),
        h("button", { type: "button", class: "btn small danger", onclick: async () => {
          if (!(await confirmBox(`Supprimer l'alerte pour « ${a.target_label} » ?`, "Supprimer", true))) return;
          await attempt(async () => {
            await api.del(`api/stock-alerts/${a.id}`);
            toast("Alerte supprimée", "ok");
            await refresh();
          });
        } }, "Supprimer")));
  }

  await refresh();
  return h("section", { class: "card" },
    h("h2", {}, "Alertes de stock"),
    h("p", { class: "hint" }, "Par matière ou par filament, en grammes ou en bobines neuves. L'alerte s'affiche sur l'accueil."),
    list,
    h("div", { class: "actions" },
      h("button", { type: "button", class: "btn", onclick: async () => {
        if (await openAlertDialog()) {
          toast("Alerte ajoutée", "ok");
          await attempt(refresh);
        }
      } }, "Ajouter une alerte")),
    notifyField(app));
}

// ---------- Commandes ----------

const ORDER_GROUPINGS = [["annee-fournisseur-mois", "Année › Fournisseur › Mois"],
  ["annee-mois-fournisseur", "Année › Mois › Fournisseur"]];
const CONSUMED_ORDERS = [["gris", "En gris"], ["masquer", "Masquées"], ["normal", "Affichées normalement"]];

/** Devise des montants : enregistrée dans le module (la même sur tous les appareils), sans conversion. */
function currencyCard(app) {
  const sel = select(CURRENCIES.map(([code, name, sym]) => [code, `${name} (${sym})`]), app.currency || "CHF");
  sel.addEventListener("change", () => attempt(async () => {
    await api.put("api/settings", { currency: sel.value });
    setCurrency(sel.value);
    toast("Devise enregistrée", "ok");
  }));
  return h("section", { class: "card" },
    h("h2", {}, "Devise et heure"),
    field("Devise des montants", sel,
      "Les montants déjà saisis ne sont pas convertis : seul le symbole affiché change (écrans et exports CSV)."),
    h("div", { class: "field" },
      h("span", { class: "field-label" }, "Fuseau horaire"),
      h("p", { class: "strong", style: "margin: 0" }, app.timezone || "—"),
      h("span", { class: "hint" }, "Celui de Home Assistant, repris au démarrage du module. Pour le changer : Home Assistant, ",
        "Paramètres > Système > Général, puis redémarrer le module.")));
}

const PRINT_INFO = [["tout", "Tout"], ["temperatures", "Températures"], ["rien", "Rien"]];

/** Accueil : ce que chaque place d'AMS affiche des réglages d'impression ; enregistré dès le choix. */
function homeCard(app) {
  let value = app.home_print_info || "tout";
  const tabs = h("div", { class: "tabs", role: "radiogroup", "aria-label": "Réglages d'impression sur l'accueil" });
  const example = h("p", { class: "hint" });
  function draw() {
    tabs.replaceChildren(...PRINT_INFO.map(([key, label]) => h("button", {
      type: "button", class: "tab", role: "radio", "aria-checked": String(value === key), "aria-pressed": String(value === key),
      onclick: () => attempt(async () => {
        await api.put("api/settings", { home_print_info: key });
        value = key;
        draw();
        toast("Paramètres enregistrés", "ok");
      }) }, label)));
    example.textContent = {
      tout: "Températures buse, plateau et caisson, puis facteur K, ratio de débit, débit max et vitesse.",
      temperatures: "Températures buse, plateau et caisson seulement.",
      rien: "Ni températures ni réglages : la couleur, le restant et la réserve.",
    }[value];
  }
  draw();
  return h("section", { class: "card" },
    h("h2", {}, "Accueil"),
    h("p", { class: "field-label" }, "Réglages d'impression dans les places d'AMS"),
    tabs, example);
}

/** Affichage de la liste des commandes : ordre des regroupements, commandes entièrement consommées. */
function ordersCard(app) {
  const groupingSel = select(ORDER_GROUPINGS, app.orders_grouping);
  const consumedSel = select(CONSUMED_ORDERS, app.consumed_orders);
  return h("section", { class: "card" },
    h("h2", {}, "Commandes"),
    h("form", {
      onsubmit: (e) => {
        e.preventDefault();
        attempt(async () => {
          await api.put("api/settings", {
            orders_grouping: groupingSel.value, consumed_orders: consumedSel.value });
          toast("Paramètres enregistrés", "ok");
        });
      },
    },
    field("Classement", groupingSel,
      `Pour une année de plus de ${SIMPLE_UP_TO} commandes. En dessous : une simple liste, la plus récente en haut.`),
    field("Commandes consommées", consumedSel,
      "Commandes dont toutes les bobines sont terminées, vendues, données ou jetées."),
    h("div", { class: "actions" }, h("button", { type: "submit", class: "btn primary" }, "Enregistrer"))));
}

// ---------- Mon installation ----------

const AMS_TYPES = [[4, "4 places (AMS, AMS 2 Pro, AMS lite, CFS, ACE…)"], [1, "1 place (AMS HT)"]];
const upTo = (n) => Array.from({ length: n + 1 }, (_, i) => [i, i === 0 ? "Aucun" : String(i)]);

/** « 2 AMS · 1 bobine sur l'imprimante », « Sans AMS · 1 bobine » */
function printerText(p) {
  const n = p.ams4 + p.ams1;
  const spools = p.external === 1 ? "1 bobine" : `${p.external} bobines`;
  return n ? `${n} AMS · ${p.external ? `${spools} hors AMS` : "aucune bobine hors AMS"}` : `Sans AMS · ${spools}`;
}

/** Imprimantes, AMS, nom de « Stock » et emplacements de stock ; recharge les emplacements après chaque
 * modification (listes de choix, tableau de bord). */
async function installationCard(app) {
  const printerList = h("ul", { class: "list" });
  const amsList = h("ul", { class: "list" });
  const amsPart = h("div", {}, h("h3", {}, "AMS"), amsList);
  let printers = [];
  const storageList = h("ul", { class: "list" });
  const siteList = h("ul", { class: "list" });

  async function refresh() {
    await loadLocations(true); // les sites d'abord : les lignes les nomment
    const [units, storage, found] = await Promise.all([api.get("api/ams-units"), api.get("api/storage-locations"), api.get("api/printers")]);
    printers = found;
    printerList.replaceChildren(...printers.map(printerRow));
    amsList.replaceChildren(...units.map(unitRow));
    amsPart.hidden = !units.length; // sans AMS, rien à lire à ce sujet
    storageList.replaceChildren(...(storage.length ? storage.map(storageRow)
      : [h("li", { class: "muted empty-list" }, "Aucun emplacement en plus de l'emplacement par défaut.")]));
    siteList.replaceChildren(...loadedSites().map((s) => siteRow(s, storage)));
  }

  /** Choix du site d'une imprimante ou d'un emplacement ; { el, read() }, rien sans sites. */
  function sitePick(current) {
    if (!severalSites()) return { el: null, read: () => ({}) };
    const sel = select(loadedSites().map((s) => [s.id, s.name]), current ?? loadedSites()[0].id);
    return { el: field("Site", sel), read: () => ({ site_id: Number(sel.value) }) };
  }

  const row = (title, sub, ...buttons) => h("li", { class: "row item-row" },
    h("span", { class: "row-main" }, h("span", { class: "row-title" }, title),
      sub ? h("span", { class: "row-sub" }, sub) : null),
    h("span", { class: "row-actions" }, buttons));

  function printerForm(p) {
    const nameIn = h("input", { type: "text", value: p?.name ?? "", autocomplete: "off", placeholder: "X2D, Ender 3, MK4…" });
    const external = select(upTo(8).map(([v, t]) => [v, v ? t : "Aucune"]), p?.external ?? 1);
    const ams4 = select(upTo(4), p?.ams4 ?? 0), ams1 = select(upTo(4), p?.ams1 ?? 0);
    const site = sitePick(p?.site_id);
    return { fields: [field("Nom", nameIn), site.el,
      field("Bobines posées sur l'imprimante", external, "1 pour la plupart des imprimantes, 2 avec deux buses, 5 avec un MMU…"),
      field("Boîtiers à 4 bobines", ams4, "AMS, AMS 2 Pro, AMS lite, CFS, ACE… « Aucun » si vous n'en avez pas."),
      field("Boîtiers à 1 bobine", ams1, "AMS HT")],
    read: () => ({ name: nameIn.value.trim(), external: Number(external.value), ams4: Number(ams4.value), ams1: Number(ams1.value), ...site.read() }) };
  }

  function printerRow(p) {
    return row(p.name, [siteName(p.site_id) ? `${siteName(p.site_id)} · ` : null, printerText(p)],
      h("button", { type: "button", class: "btn small", onclick: async () => {
        const f = printerForm(p);
        if (await formModal(`Modifier « ${p.name} »`, f.fields, () => api.put(`api/printers/${p.id}`, f.read()))) {
          toast("Imprimante enregistrée", "ok");
          await attempt(refresh);
        }
      } }, "Modifier"),
      printers.length > 1 ? h("button", { type: "button", class: "btn small danger", onclick: async () => {
        if (!(await confirmBox(`Retirer « ${p.name} » et ses AMS de l'installation ?`, "Retirer", true))) return;
        await attempt(async () => {
          await api.del(`api/printers/${p.id}`);
          toast("Imprimante retirée", "ok");
          await refresh();
        });
      } }, "Retirer") : null);
  }

  function unitForm(unit) {
    const nameIn = h("input", { type: "text", value: unit?.name ?? "", autocomplete: "off" });
    const typeSel = select(AMS_TYPES, unit?.slots ?? 4);
    const printerSel = select(printers.map((p) => [p.id, p.name]), unit?.printer_id ?? printers[0].id);
    return { fields: [field("Nom", nameIn), field("Type", typeSel), printers.length > 1 ? field("Imprimante", printerSel) : null],
      read: () => ({ name: nameIn.value.trim(), slots: Number(typeSel.value), printer_id: Number(printerSel.value) }) };
  }

  function unitRow(u) {
    const owner = printers.length > 1 ? printers.find((p) => p.id === u.printer_id)?.name : null;
    return row(u.name, [u.slots === 4 ? "4 places" : "1 place (AMS HT)", owner].filter(Boolean).join(" · "),
      h("button", { type: "button", class: "btn small", onclick: async () => {
        const f = unitForm(u);
        if (await formModal(`Modifier « ${u.name} »`, f.fields, () => api.put(`api/ams-units/${u.id}`, f.read()))) {
          toast("AMS enregistré", "ok");
          await attempt(refresh);
        }
      } }, "Modifier"),
      h("button", { type: "button", class: "btn small danger", onclick: async () => {
        if (!(await confirmBox(`Retirer « ${u.name} » de l'installation ?`, "Retirer", true))) return;
        await attempt(async () => {
          await api.del(`api/ams-units/${u.id}`);
          toast("AMS retiré", "ok");
          await refresh();
        });
      } }, "Retirer"));
  }

  function storageRow(loc) {
    // emplacement par défaut d'un site : il se renomme seulement
    const own = loadedSites().some((s) => s.stock === `STO-${loc.id}`), pick = severalSites() && !own;
    return row(loc.name, siteName(loc.site_id) ? [`${siteName(loc.site_id)}`, own ? [" · ", h("span", {}, "emplacement par défaut")] : null] : null,
      h("button", { type: "button", class: "btn small", onclick: async () => {
        const nameIn = h("input", { type: "text", value: loc.name, autocomplete: "off" }), site = pick ? sitePick(loc.site_id) : null;
        if (await formModal(`${pick ? "Modifier" : "Renommer"} « ${loc.name} »`, [field("Nom", nameIn), site?.el],
          () => api.put(`api/storage-locations/${loc.id}`, { name: nameIn.value.trim(), ...site?.read() }))) {
          toast(pick ? "Emplacement enregistré" : "Emplacement renommé", "ok");
          await attempt(refresh);
        }
      } }, pick ? "Modifier" : "Renommer"),
      own ? null : h("button", { type: "button", class: "btn small danger", onclick: async () => {
        if (!(await confirmBox(`Supprimer l'emplacement « ${loc.name} » ?`, "Supprimer", true))) return;
        await attempt(async () => {
          await api.del(`api/storage-locations/${loc.id}`);
          toast("Emplacement supprimé", "ok");
          await refresh();
        });
      } }, "Supprimer"));
  }

  function siteRow(s, storage) {
    const count = [printers.filter((p) => p.site_id === s.id).length, storage.filter((l) => l.site_id === s.id).length + (s.main ? 1 : 0)];
    return row(s.name, [count[0] === 1 ? "1 imprimante" : `${count[0]} imprimantes`, " · ", count[1] === 1 ? "1 emplacement" : `${count[1]} emplacements`],
      h("button", { type: "button", class: "btn small", onclick: async () => {
        const nameIn = h("input", { type: "text", value: s.name, autocomplete: "off" });
        if (await formModal(`Renommer « ${s.name} »`, [field("Nom", nameIn)], () => api.put(`api/sites/${s.id}`, { name: nameIn.value.trim() }))) {
          toast("Site renommé", "ok");
          await attempt(refresh);
        }
      } }, "Renommer"),
      s.main ? null : h("button", { type: "button", class: "btn small danger", onclick: async () => {
        const first = loadedSites()[0].name;
        if (!(await confirmBox(`Supprimer le site « ${s.name} » ? Ses imprimantes, ses emplacements et leurs bobines passent dans « ${first} ». Une alerte de stock qui ne comptait que lui comptera tout le stock.`, "Supprimer", true))) return;
        await attempt(async () => {
          await api.del(`api/sites/${s.id}`);
          toast("Site supprimé", "ok");
          await refresh();
        });
      } }, "Supprimer"));
  }

  const addSite = h("button", { type: "button", class: "btn", onclick: async () => {
    const currentIn = severalSites() ? null : h("input", { type: "text", autocomplete: "off", placeholder: "Suisse" });
    const nameIn = h("input", { type: "text", autocomplete: "off", placeholder: "France" });
    if (await formModal("Ajouter un site", [
      currentIn ? field("Nom du site actuel", currentIn, "Il garde vos imprimantes, vos emplacements et vos bobines d'aujourd'hui.") : null,
      field("Nom du nouveau site", nameIn, "Il reçoit son propre emplacement de stock. Ajoutez-y ensuite ses imprimantes.")],
    () => api.post("api/sites", { name: nameIn.value.trim(), current_name: currentIn?.value.trim() || null }))) {
      toast("Site ajouté", "ok");
      await attempt(refresh);
    }
  } }, "Ajouter un site");

  const addPrinter = h("button", { type: "button", class: "btn", onclick: async () => {
    const f = printerForm(null);
    if (await formModal("Ajouter une imprimante", f.fields, () => api.post("api/printers", f.read()))) {
      toast("Imprimante ajoutée", "ok");
      await attempt(refresh);
    }
  } }, "Ajouter une imprimante");

  const addUnit = h("button", { type: "button", class: "btn", onclick: async () => {
    const f = unitForm(null);
    if (await formModal("Ajouter un AMS", f.fields, () => api.post("api/ams-units", f.read()))) {
      toast("AMS ajouté", "ok");
      await attempt(refresh);
    }
  } }, "Ajouter un AMS");

  const addStorage = h("button", { type: "button", class: "btn", onclick: async () => {
    const nameIn = h("input", { type: "text", autocomplete: "off", placeholder: "Bureau, Cave…" });
    const site = sitePick(null);
    if (await formModal("Ajouter un emplacement", [field("Nom", nameIn), site.el],
      () => api.post("api/storage-locations", { name: nameIn.value.trim(), ...site.read() }))) {
      toast("Emplacement ajouté", "ok");
      await attempt(refresh);
    }
  } }, "Ajouter un emplacement");

  const stockIn = h("input", { type: "text", value: app.stock_name, autocomplete: "off" });
  const generalForm = h("form", {
    onsubmit: (e) => {
      e.preventDefault();
      attempt(async () => {
        const saved = await api.put("api/settings", { stock_name: stockIn.value.trim() });
        stockIn.value = saved.stock_name;
        toast("Installation enregistrée", "ok");
        await refresh();
      });
    },
  },
  field("Emplacement par défaut", stockIn, "Reçoit les bobines terminées, sorties du stock ou enlevées de l'imprimante"),
  h("div", { class: "actions" }, h("button", { type: "submit", class: "btn primary" }, "Enregistrer")));

  await refresh();
  return h("section", { class: "card" },
    h("h2", {}, "Mon installation"),
    h("h3", {}, "Mes imprimantes"), printerList, h("div", { class: "actions wrap" }, addPrinter, addUnit), amsPart,
    h("h3", {}, "Emplacements de stock"),
    generalForm,
    h("p", { class: "hint" }, "Endroits où ranger des bobines (bureau, cave…), sans limite de nombre."),
    storageList, h("div", { class: "actions wrap" }, addStorage),
    h("h3", {}, "Sites"),
    h("p", { class: "hint" }, "Du stock ou des imprimantes à plusieurs endroits, par exemple dans plusieurs pays : créez un site pour chacun. L'accueil et les bobines se regardent alors ensemble ou site par site."),
    siteList, h("div", { class: "actions wrap" }, addSite));
}

// ---------- Listes ----------

async function listCard(def) {
  const list = h("ul", { class: "list" });

  async function refresh() {
    const items = await api.get(def.path);
    list.replaceChildren(...(items.length ? items.map(itemRow)
      : [h("li", { class: "muted empty-list" }, "Aucun élément.")]));
  }

  function itemRow(item) {
    const sub = def.tare
      ? (item.default_tare_g === null ? "Bobine vide : poids non renseigné"
        : `Bobine vide : ${grams(item.default_tare_g)}`)
      : null;
    return h("li", { class: "row item-row" },
      h("span", { class: "row-main" },
        h("span", { class: "row-title" }, item.name),
        sub ? h("span", { class: "row-sub" }, sub) : null,
        def.contact ? contactLinks(item) : null),
      h("span", { class: "row-actions" },
        h("button", { type: "button", class: "btn small", onclick: () => edit(item) }, "Modifier"),
        h("button", { type: "button", class: "btn small danger", onclick: () => remove(item) }, "Supprimer")));
  }

  async function edit(item) {
    const nameIn = h("input", { type: "text", value: item.name, required: true });
    const tareIn = def.tare ? numberInput(item.default_tare_g ?? "", "") : null;
    const contact = def.contact ? contactInputs(item) : null;
    const saved = await formModal(`Modifier ${def.what}`, [
      field("Nom", nameIn),
      tareIn ? field(TARE_LABEL, tareIn, "Vide = non renseigné") : null,
      contact ? contact.fields : null,
    ], () => api.put(`${def.path}/${item.id}`, { ...body(nameIn, tareIn), ...(contact ? contact.read() : {}) }));
    if (saved) {
      toast("Modification enregistrée", "ok");
      await attempt(refresh);
    }
  }

  async function remove(item) {
    if (!(await confirmBox(`Supprimer ${def.what} « ${item.name} » ?`, "Supprimer", true))) return;
    await attempt(async () => {
      await api.del(`${def.path}/${item.id}`);
      toast("Élément supprimé", "ok");
      await refresh();
    });
  }

  const nameIn = h("input", { type: "text", autocomplete: "off" });
  const tareIn = def.tare ? numberInput("", "") : null;
  const contact = def.contact ? contactInputs(null) : null;
  const addForm = h("form", {
    class: "add-form",
    onsubmit: (e) => {
      e.preventDefault();
      attempt(async () => {
        await api.post(def.path, { ...body(nameIn, tareIn), ...(contact ? contact.read() : {}) });
        nameIn.value = "";
        if (tareIn) tareIn.value = "";
        if (contact) contact.clear();
        toast("Élément ajouté", "ok");
        await refresh();
      });
    },
  },
  h("div", { class: "add-fields" },
    field(def.addLabel, nameIn),
    tareIn ? field(TARE_LABEL, tareIn) : null,
    contact ? contact.fields : null),
  h("button", { type: "submit", class: "btn" }, "Ajouter"));

  await refresh();
  return h("section", { class: "card" }, h("h2", {}, def.title), list, addForm);
}

/** Fournisseur : site internet, téléphone, e-mail (facultatifs). */
function contactInputs(item) {
  const site = h("input", { type: "text", inputmode: "url", spellcheck: false, value: item?.website ?? "", placeholder: "www.boutique.ch", autocomplete: "off" });
  const phone = h("input", { type: "tel", value: item?.phone ?? "", placeholder: "+41 21 000 00 00", autocomplete: "off" });
  const email = h("input", { type: "email", value: item?.email ?? "", placeholder: "info@boutique.ch", autocomplete: "off" });
  return {
    fields: [field("Site internet", site), field("Téléphone", phone), field("E-mail", email)],
    read: () => ({ website: site.value.trim() || null, phone: phone.value.trim() || null, email: email.value.trim() || null }),
    clear: () => { site.value = ""; phone.value = ""; email.value = ""; },
  };
}

/** Corps complet attendu par POST/PUT (les PUT remplacent tout). */
function body(nameIn, tareIn) {
  const name = nameIn.value.trim();
  if (!name) throw new Error("Le nom ne peut pas être vide");
  if (!tareIn) return { name };
  const tare = readNumber(tareIn, parseGrams, "Poids de la bobine vide");
  if (tare !== null && tare < 0) throw new Error("Poids de la bobine vide : nombre de grammes positif attendu");
  return { name, default_tare_g: tare };
}

// ---------- Sauvegarde ----------

/** Lance un remplacement complet des données, puis recharge la page avec les nouvelles. */
async function replaceData(run, done) {
  const r = await run();
  lastSafetyCopy = r.safety_copy;
  setCurrency((await api.get("api/settings")).currency); // celle des données restaurées
  await loadLocations(true);
  toast(done, "ok");
  go("#/parametres");
}

/** « Restaurer » d'une ligne : revient à cette sauvegarde, sans passer par un fichier. `what` : « la sauvegarde du… ». */
function restoreButton(what, path) {
  const button = h("button", { type: "button", class: "btn small", "aria-label": `Restaurer ${what}`, onclick: async () => {
    const ok = await confirmBox(`Revenir à ${what} ? Une copie de sécurité des données actuelles est conservée.`, "Restaurer", true,
      `Êtes-vous sûr ? Tout ce qui a été saisi depuis ${what} sera remplacé.`);
    if (ok) await whileBusy([button], () => replaceData(() => api.post(path), "Sauvegarde restaurée"));
  } }, "Restaurer");
  return button;
}

/** Copies de sécurité écrites avant les restaurations (les 5 plus récentes), à télécharger. */
function safetyCopiesBlock(copies) {
  return h("div", { class: "safety-copies" },
    h("h3", {}, "Copies de sécurité"),
    h("p", { class: "hint" },
      "Vos données sont copiées ici avant chaque restauration, et avant d'effacer d'anciennes impressions. Les 5 plus récentes sont conservées."),
    h("ul", { class: "list" }, copies.length
      ? copies.map((c) => h("li", { class: "row item-row" },
        h("span", { class: "row-main" },
          h("span", { class: "row-title" }, `Copie du ${dateTimeFr(c.date)}`),
          h("span", { class: "row-sub" }, fileSize(c.size))),
        h("span", { class: "row-actions" },
          h("a", { class: "btn small", href: `api/backup/safety-copies/${encodeURIComponent(c.name)}`, download: "" },
            "Télécharger"),
          restoreButton(`la copie du ${dateTimeFr(c.date)}`, `api/backup/safety-copies/${encodeURIComponent(c.name)}/restore`))))
      : [h("li", { class: "muted empty-list" }, "Aucune copie de sécurité.")]));
}

function backupCard(safetyCopies) {
  const restored = lastSafetyCopy;
  lastSafetyCopy = null;
  const fileIn = h("input", { type: "file", accept: ".zip,application/zip", class: "visually-hidden",
    onchange: async () => {
      const file = fileIn.files[0];
      fileIn.value = "";
      if (!file) return;
      const ok = await confirmBox(
        "Toutes les données actuelles seront remplacées. Une copie de sécurité est conservée.",
        "Restaurer", true, "Êtes-vous sûr ? Toutes les données actuelles seront remplacées par celles du fichier.");
      if (ok) await attempt(() => replaceData(() => api.upload("api/backup", file), "Sauvegarde restaurée"));
    } });
  return h("section", { class: "card" },
    h("h2", {}, "Sauvegarde"),
    h("p", {}, "Un seul fichier avec toutes vos données et vos photos. Les sauvegardes de Home Assistant les contiennent aussi."),
    restored ? h("p", { class: "ok-box" },
      "Restauration terminée. Copie de sécurité des données remplacées : ",
      h("strong", {}, restored), " (à télécharger ci-dessous).") : null,
    h("div", { class: "actions wrap" },
      h("a", { class: "btn primary", href: "api/backup", download: "" }, "Télécharger une sauvegarde"),
      h("label", { class: "btn" }, fileIn, "Restaurer une sauvegarde")),
    safetyCopiesBlock(safetyCopies));
}

// ---------- Sauvegarde automatique ----------

const AUTO_TARGETS = [["module", "Dans le module"], ["share", "Dans le dossier partagé de Home Assistant"],
  ["both", "Les deux"], ["off", "Désactivée"]];
const AUTO_MONTHLY = [["12", "Les 12 dernières"], ["all", "Toutes"]];
const PLACE_LABELS = { module: "Module", share: "Dossier partagé" };

/** Une sauvegarde par jour, gardée 31 jours, puis une par mois ; où, combien de mensuelles, liste à télécharger. */
function autoBackupCard(app, auto) {
  const targetSel = select(AUTO_TARGETS, app.auto_backup_target);
  const monthlySel = select(AUTO_MONTHLY, app.auto_backup_monthly);
  const shareNote = auto.share_available
    ? `Dossier partagé : ${auto.share_path} (visible avec Samba ou l'éditeur de fichiers).`
    : "Dossier partagé inaccessible : mettez à jour ou redémarrez le module.";
  const list = auto.backups.length
    ? h("details", { class: "fold" },
      h("summary", {}, `Voir les sauvegardes (${auto.backups.length} · ${fileSize(auto.total_size)} au total)`),
      h("ul", { class: "list" }, auto.backups.map((b) => h("li", { class: "row item-row" },
        h("span", { class: "row-main" },
          h("span", { class: "row-title" }, `Sauvegarde du ${dateFr(b.date)}`),
          h("span", { class: "row-sub" }, `${PLACE_LABELS[b.place]} · ${fileSize(b.size)}`)),
        h("span", { class: "row-actions" },
          h("a", { class: "btn small", download: "",
            href: `api/backup/auto/${b.place}/${encodeURIComponent(b.name)}` }, "Télécharger"),
          restoreButton(`la sauvegarde du ${dateFr(b.date)}`,
            `api/backup/auto/${b.place}/${encodeURIComponent(b.name)}/restore`))))))
    : h("p", { class: "muted" }, "Aucune sauvegarde automatique pour l'instant.");
  return h("section", { class: "card" },
    h("h2", {}, "Sauvegarde automatique"),
    h("p", {}, "Une sauvegarde par jour (faite dans l'heure), gardée un mois ; ensuite, une par mois (la dernière du mois). "
      + "Pour revenir en arrière : « Restaurer » dans la liste ci-dessous."),
    h("form", {
      onsubmit: (e) => {
        e.preventDefault();
        attempt(async () => {
          await api.put("api/settings", {
            auto_backup_target: targetSel.value, auto_backup_monthly: monthlySel.value });
          toast("Paramètres enregistrés", "ok");
        });
      },
    },
    field("Où", targetSel, shareNote),
    field("Sauvegardes mensuelles gardées", monthlySel),
    h("div", { class: "actions" }, h("button", { type: "submit", class: "btn primary" }, "Enregistrer"))),
    list);
}

// ---------- Bêta : données du module normal ----------

/** Remplace les données de la bêta par celles du module normal, qui n'est jamais modifié. */
function normalCard() {
  const from = h("p", { class: "hint", role: "status" }, "Recherche du module normal…");
  // demandé à part : la page n'attend pas la réponse de l'autre module
  api.get("api/backup/normal").then((normal) => {
    button.disabled = !normal.source;
    setText(from, normal.source === "module" ? "Le module normal fonctionne : ses données actuelles seront copiées."
      : normal.source === "share" ? `Le module normal est arrêté : sa sauvegarde du ${dateFr(normal.date)} sera copiée.`
        : "Module normal introuvable : démarrez-le dans Home Assistant, puis revenez sur cette page.");
  }).catch((e) => setText(from, e.message));
  const button = h("button", { type: "button", class: "btn", disabled: true, onclick: async () => {
    if (await confirmCopy("Copier")) await whileBusy([button], async () => {
      await replaceData(() => api.post("api/backup/normal"), "Données copiées");
      fetchPictures();
    });
  } }, "Copier les données dans la bêta");
  return h("section", { class: "card" },
    h("h2", {}, "Données du module normal"),
    from,
    h("div", { class: "actions" }, button),
    nightlySwitch());
}
