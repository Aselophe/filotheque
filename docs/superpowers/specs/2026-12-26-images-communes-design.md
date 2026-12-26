# Images d'impression communes au module normal et à la bêta

**Demande :** les images prises par la bêta ou par le module normal doivent être réunies. Celle du module normal prime ; s'il n'y en a
d'aucun côté, on n'affiche rien, comme aujourd'hui.

## Approches

- **Chacun demande à l'autre (retenue).** Un module lit la liste des impressions de l'autre par le réseau de Home Assistant, comme
  « Données du module normal », et copie les images. Marche tout de suite avec le module normal 0.8.4, sans le modifier. Chacun a sa copie :
  l'effacement d'un côté ne retire rien de l'autre.
- Un dossier partagé : une seule copie, mais le module normal devrait changer d'abord, les numéros d'impression diffèrent, et le nettoyage
  de l'un effacerait les images de l'autre.
- Afficher à distance sans copier : plus rien dès que l'autre module est arrêté.

## Règles

- Même impression : pas notée à la main, même nom, même imprimante, fins à deux minutes près au plus. En cas de doute, aucune image.
- Dans la bêta, l'image du module normal remplace la sienne. Dans le module normal, seules les images qui manquent sont prises.
- Notes des impressions (texte et évaluation) : copiées seulement là où rien n'est écrit, jusqu'à sept jours après la fin,
  et seulement par la bêta : le module normal ne reçoit jamais de notes, sa base ne change pas.
- Pas partagés, car cela changerait les chiffres ou les données de la personne : grammes et restant, résultats, photos de bobine.
- Seulement des lectures chez l'autre. Le module normal n'est jamais modifié.
- La durée de conservation du module s'applique ; une image effacée par elle ou par « Vider » ne revient pas.
- Toutes les dix minutes, cinq minutes au moins après la fin d'une impression. Une impression déjà réglée n'est plus redemandée.
- Le sens bêta vers normal n'existe qu'une fois ce code publié dans le module normal.
