// Plein écran des images et de la caméra : une seule fenêtre, où l'on passe d'une vue à l'autre.
import { icon } from "./icons.js";
import { h } from "./ui.js";

const WIDE = 1.2; // largeur sur hauteur : au-delà, l'image est tournée sur un téléphone tenu droit
const SWIPE_PX = 50;
const BACK_MS = 300;

const shown = () => document.querySelector("dialog.viewer[open]");

/** Une image ou la caméra est-elle en plein écran ? La page derrière attend alors pour se redessiner. */
export const viewerOpen = () => Boolean(shown());

/** Résout à la fermeture du plein écran, ou tout de suite s'il n'y en a pas. */
export const viewerClosed = () => new Promise((done) => { if (viewerOpen()) shown().addEventListener("close", () => done(), { once: true }); else done(); });

// « retour » d'Android ferme le plein écran, pas la page : une étape de plus dans l'historique du navigateur tant qu'il est ouvert.
let seq = 0;
let leaving = false; // retour demandé, pas encore fait
const mine = (id) => history.state?.viewer === id;

function addStep(id, close) {
  const add = () => history.pushState({ viewer: id }, "");
  const onpop = () => {
    if (leaving) { leaving = false; add(); return; } // celui de la fenêtre d'avant
    if (!mine(id)) close();
  };
  window.addEventListener("popstate", onpop);
  if (!leaving) add();
  /** `wait` : le geste qui a fermé recule peut-être déjà de lui-même. */
  return (wait) => {
    window.removeEventListener("popstate", onpop);
    setTimeout(() => {
      if (!mine(id)) return; // déjà reculé, ou autre page
      leaving = true;
      window.addEventListener("popstate", () => { leaving = false; }, { once: true });
      history.back();
    }, wait ? BACK_MS : 0);
  };
}

/** Glisser à gauche ou à droite change de vue, vers le bas referme, comme dans une galerie de photos. */
function onSwipe(stage, { step, close }) {
  let from = null, swiped = false;
  stage.addEventListener("pointerdown", (e) => { swiped = false; from = e.isPrimary && !e.target.closest(".viewer-tabs, .viewer-close") ? [e.clientX, e.clientY] : null; });
  stage.addEventListener("pointercancel", () => { from = null; });
  stage.addEventListener("pointerup", (e) => {
    if (!from || !e.isPrimary) return;
    const x = e.clientX - from[0], y = e.clientY - from[1];
    from = null;
    if (Math.max(Math.abs(x), Math.abs(y)) < SWIPE_PX) return;
    swiped = true;
    if (Math.abs(x) > Math.abs(y)) step(x < 0 ? 1 : -1);
    else if (y > 0) close();
  });
  // glisser n'est pas toucher : la caméra ne démarre ni ne s'arrête
  stage.addEventListener("click", (e) => { if (swiped) { e.preventDefault(); e.stopPropagation(); swiped = false; } }, true);
  stage.addEventListener("dragstart", (e) => e.preventDefault());
}

/** Montre des vues sur tout l'écran, une à la fois ; là où le navigateur refuse (iPhone), sur toute la fenêtre de l'application.
 *  Une vue : { label, create } et, au besoin, `light` : fond clair, `wide` : plus large que haut, `key` : contenu partagé avec une
 *  autre vue, `enter(changed)` : elle est montrée, `changed` prévient que le contenu a changé de lui-même, `leave` : fermeture. */
export function fullViews(title, views, start = 0) {
  const id = `${Date.now()}-${++seq}`;
  const panels = new Map();
  let at = -1, done = false, entered = false;
  const tabs = views.length < 2 ? [] : views.map((v, i) => h("button", { type: "button", onclick: () => go(i) }, v.label));
  const stage = h("div", { class: "viewer-stage" },
    h("button", { type: "button", class: "viewer-close", "aria-label": "Fermer", autofocus: true, onclick: () => close() }, icon("fermer")),
    tabs.length ? h("div", { class: "viewer-tabs", role: "group", "aria-label": "Vues" }, tabs) : null);
  const dlg = h("dialog", { class: "viewer", "aria-label": title }, stage);
  const panelOf = (v) => {
    const key = v.key ?? v;
    if (!panels.has(key)) {
      const panel = h("div", { class: `viewer-media${v.wide ? " wide" : ""}` });
      panels.set(key, panel);
      stage.prepend(panel);
      panel.append(v.create(panel));
    }
    return panels.get(key);
  };
  const mark = (i) => {
    at = i;
    tabs.forEach((t, n) => (n === i ? t.setAttribute("aria-current", "true") : t.removeAttribute("aria-current")));
  };
  function go(i) {
    if (i === at || !views[i]) return;
    const panel = panelOf(views[i]);
    for (const p of panels.values()) p.hidden = p !== panel;
    stage.classList.toggle("light", Boolean(views[i].light));
    if (at >= 0 && !matchMedia("(prefers-reduced-motion: reduce)").matches) { // elle arrive du côté où l'on glisse
      panel.animate([{ translate: `${i > at ? 60 : -60}px`, opacity: 0 }, { translate: "0px", opacity: 1 }], { duration: 180, easing: "ease-out" });
    }
    mark(i);
    views[i].enter?.((other) => { // touchée, la caméra passe au direct ou s'arrête : l'onglet suit
      const n = views.indexOf(other);
      if (!done && n >= 0 && (views[at].key ?? views[at]) === other.key) mark(n);
    });
  }
  const close = (wait = false) => {
    if (done) return;
    done = true;
    document.removeEventListener("fullscreenchange", left);
    for (const v of views) if (panels.has(v.key ?? v)) v.leave?.();
    if (document.fullscreenElement === stage) document.exitFullscreen().catch(() => {});
    dlg.close();
    dlg.remove();
    removeStep(wait);
  };
  // sortir du plein écran du navigateur (« retour » d'Android, Échap) ferme la fenêtre en même temps
  const left = () => { if (document.fullscreenElement === stage) entered = true; else if (entered) close(true); };
  dlg.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
  dlg.addEventListener("keydown", (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (step) { e.preventDefault(); go(at + step); }
  });
  onSwipe(stage, { step: (n) => go(at + n), close });
  document.addEventListener("fullscreenchange", left);
  document.body.append(dlg);
  dlg.showModal();
  go(start);
  const removeStep = addStep(id, close);
  stage.requestFullscreen?.().then(() => {
    entered = true;
    if (document.fullscreenElement !== stage) close(true); // déjà ressorti
  }, () => {}); // refusé : la fenêtre suffit
}

/** Vue d'une image. */
export const imageView = (label, src, alt, light = false) => ({ label, light,
  create: (panel) => h("img", { src, alt, onload: (e) => panel.classList.toggle("wide", e.target.naturalWidth > e.target.naturalHeight * WIDE) }) });

/** Icône posée dans un coin d'une image qui s'agrandit. */
export const fullIcon = () => h("span", { class: "full-icon", "aria-hidden": "true" }, icon("plein-ecran"));
