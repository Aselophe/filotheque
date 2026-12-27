// Paramètres > À propos : version installée, aide, nouveautés et contact.
import { currentLang } from "./i18n.js";
import { h } from "./ui.js";

const REPO = "https://github.com/Aselophe/filotheque";

/** `version` : null si le module n'a pas répondu ; `beta` : lien vers les textes de la bêta. */
export function aboutCard({ version, beta }) {
  const folder = `${REPO}/blob/main/${beta ? "filament_manager_beta" : "filament_manager"}`;
  const link = (href, title, text) => h("li", {}, h("a", { class: "row", href, target: "_blank", rel: "noopener" },
    h("span", { class: "row-main" }, h("span", { class: "row-title" }, title), h("span", { class: "row-sub" }, text)), h("span", { class: "muted", "aria-hidden": "true" }, "↗")));
  return h("section", { class: "card about" },
    h("h2", {}, "Aide et version"),
    version ? h("p", { class: "strong" }, `Version ${version}`) : null,
    h("ul", { class: "list" },
      link(currentLang() === "en" ? `${REPO}/blob/main/README.en.md` : `${folder}/DOCS.md`, "Mode d'emploi", "Premiers pas, impressions, sauvegardes : tout est expliqué."),
      link(`${folder}/CHANGELOG.md`, "Nouveautés", "Ce qui a changé à chaque version."),
      link(`${REPO}/issues/new/choose`, "Signaler un problème ou proposer une idée", "Sur GitHub, avec un compte gratuit.")),
    h("p", { class: "hint" }, "Ces liens ouvrent GitHub. Vos données restent chez vous."));
}
