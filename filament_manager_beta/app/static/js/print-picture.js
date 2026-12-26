// Images d'une impression, données par Home Assistant : celle du modèle, et la photo de la caméra à la fin.
import { fullIcon, fullViews, imageView } from "./fullscreen.js";
import { h } from "./ui.js";

/** Petite image de la pièce, ou null ; elle disparaît si elle ne se charge pas. Son nom est écrit à côté. */
export const picture = (url) => (url ? h("img", { class: "print-picture", loading: "lazy", src: url, alt: "", onerror: (e) => e.target.remove() }) : null);

export const modelView = (url) => imageView("Dessin", url, "Image de la pièce", true);
const photoView = (url) => imageView("Photo de fin", url, "Photo de la pièce à la fin de l'impression");

/** La même, à toucher pour la voir en plein écran ; `large` : dans une ligne dépliée de l'historique ; `more` : vues à côté. */
export function openPicture(url, name, { large = false, photo = null, more = () => [] } = {}) {
  if (!url) return null;
  const button = h("button", { type: "button", class: `picture-open${large ? " large" : ""}`, title: "Plein écran", "aria-label": "Voir l'image en plein écran",
    onclick: () => fullViews(name, [modelView(url), ...(photo ? [photoView(photo)] : []), ...more()]) },
  h("img", { class: "print-picture", loading: "lazy", src: url, alt: "", onerror: () => button.remove() }), fullIcon());
  return button;
}

/** Photo de la pièce à la fin, ou null ; la toucher la montre en plein écran. `small` : à côté d'un texte ;
 *  `model` : image du modèle, à côté en plein écran. */
export function endPhoto(url, name, { small = false, model = null } = {}) {
  if (!url) return null;
  const button = h("button", { type: "button", class: `end-photo${small ? " small" : ""}`, title: "Plein écran", "aria-label": "Agrandir la photo de la pièce",
    onclick: () => fullViews(name, [...(model ? [modelView(model)] : []), photoView(url)], model ? 1 : 0) },
  h("img", { loading: "lazy", src: url, alt: "", onerror: () => button.remove() }), small ? null : h("span", { class: "camera-badge" }, "Photo de fin"), fullIcon());
  return button;
}
