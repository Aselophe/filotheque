# Des pages plus standard

**Pourquoi.** « Je veux une application le plus standard possible, facile à utiliser » : les gestes et les places que tout le monde connaît
déjà, les mêmes sur toutes les pages. Le plein écran (gestes de galerie) est traité à part.

**Ce qu'on voit.**
- **Fenêtres** : une croix en haut à droite au lieu de « Fermer ». Toucher à côté ferme aussi, sauf si on a déjà saisi quelque chose.
  « Retour » du téléphone ferme la fenêtre du dessus, sans quitter la page.
- **Fiches** (bobine, filament, commande, client) : « Modifier » est en haut. Il ouvre une fenêtre, au lieu d'une ligne à déplier tout en bas.
- **Recherche** : une loupe, une croix pour effacer, et sur Bobines et Filaments le scanner dans la barre.
- **Créer** (bobine, filament, commande) : lien de retour en haut ; « Annuler » ramène d'où l'on vient.
- **Toucher la rubrique déjà affichée** remonte en haut de la page.
- **Listes** : le nom d'abord (le fournisseur), la date dessous ; le même chevron partout ; des mots courants (« Marquer comme reçue »).

**Ne change pas.** La double confirmation des suppressions, les filtres toujours visibles et les raccourcis de l'accueil, choisis par la
personne. Ni la base ni l'API.

**Approches.** Retenue : corriger les briques communes (`modal`, barre de recherche, chevron), donc toutes les pages d'un coup. Écartées :
refaire chaque page (long, et des différences reviendraient) ; une bibliothèque de composants (le projet n'en charge aucune).

**« Retour ».** Ouvrir une fenêtre ajoute une entrée à l'historique du navigateur, numérotée par profondeur. À la fermeture par la croix,
l'entrée reste et sert à la fenêtre suivante ; « retour » la saute alors tout seul. La retirer tout de suite (`history.back()`) est différé
par le navigateur et pourrait annuler une navigation lancée juste après la fermeture.
