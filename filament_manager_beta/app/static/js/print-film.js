// Timelapse d'une impression de l'historique : à regarder et à télécharger.
import { fileSize } from "./format.js";
import { h } from "./ui.js";

/** `film` : { url, bytes }, `url` vide tant que la vidéo se prépare ; null s'il n'y en a pas. */
export function filmView(film, poster) {
  if (!film) return null;
  if (!film.url) return h("p", { class: "hint" }, "Timelapse en préparation : la vidéo sera là dans quelques minutes.");
  // rien n'est chargé avant qu'on touche « lecture »
  const video = h("video", { controls: true, playsinline: true, preload: "none", poster: poster || null, src: film.url, "aria-label": "Timelapse" });
  const failed = h("p", { class: "hint", role: "status", hidden: true }, "La vidéo ne se lit pas ici : téléchargez-la.");
  video.addEventListener("error", () => { failed.hidden = false; });
  const el = h("div", { class: "print-film" }, video, failed,
    h("a", { class: "btn small", href: `${film.url}&download=1`, download: "" }, `Télécharger le timelapse · ${fileSize(film.bytes)}`));
  // impression repliée : la vidéo s'arrête
  setTimeout(() => el.closest("details")?.addEventListener("toggle", (e) => { if (!e.target.open) video.pause(); }));
  return el;
}
