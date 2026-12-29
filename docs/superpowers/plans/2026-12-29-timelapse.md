# Plan : timelapse par couche (bêta)

Spec : `../specs/2026-12-29-timelapse-design.md`. Chaque étape : tests d'abord (`tests/test_timelapse.py`, `tests/js/`, `tests/e2e/smoke.mjs`),
ignorés sur le module normal. Dépendance ajoutée : `av==19.1.0`.

1. `ha_printers` : `layer_from`, les deux capteurs de couche ; `prints._look` : marque `film` de l'impression suivie.
2. `services/print_films.py` : fichiers (`timelapses/en-cours-<marque>/`, `<impression>-<date>/`, `<impression>-<date>.mp4`), `ended`, limites, état, choix.
3. `services/film_shots.py` : `tick(data_dir)` prend les photos, `make(data_dir)` fabrique ; `services/film_maker.py` : le programme à part.
4. `main.py` : deux boucles. `routers/prints.py` : vidéo, état, choix, tout effacer. Copie du module normal, sauvegarde, historique effacé.
5. Interface : `print-film.js`, `views/film-settings.js`, historique, Paramètres, anglais.
6. Mode d'emploi, journal, version ; parcours dans Chrome ; essai avec une vraie boucle ; relecture ; vérification ; publication en bêta.

À surveiller : fin vue pendant une photo ; copie pendant la fabrication ; couche restée de l'impression d'avant ; caméra lente ; disque plein.
