# Sites : du stock et des imprimantes dans plusieurs pays

**Demande :** gérer les stocks et les 3 imprimantes d'un proche, répartis dans 3 pays, imprimante connectée ou non. Accord donné sur le
principe des « Sites », en bêta. Une seule installation (un seul Home Assistant) pour tous les sites.

## Approches

- **Sites déduits de l'emplacement (retenue).** Un site regroupe des imprimantes et des emplacements de stock ; une bobine est dans le
  site de son emplacement. L'envoyer dans un autre pays, c'est changer son emplacement.
- Un site noté sur chaque bobine : écartée, il pourrait contredire l'emplacement.
- Une installation par pays, reliées entre elles : écartée, beaucoup plus gros, et sans Home Assistant dans chaque pays rien ne marche.

## Règles

- Sans site créé, rien ne change à l'écran. Créer le premier demande aussi le nom du site actuel, qui garde tout ce qui existe déjà.
- Rien ne dépend d'une imprimante connectée : impressions notées à la main ou suivies, site par site.
- Chaque nouveau site reçoit son emplacement par défaut (« Stock France »), qu'on peut renommer mais pas supprimer ni changer de site. Une
  bobine enlevée toute seule d'une imprimante y va, au lieu du « Stock » du premier site.
- Bobine terminée ou sortie : son site est retenu ; corrigée ou annulée, elle y revient.
- Accueil et Bobines : « Tous » ou un site, choix commun aux deux pages et gardé sur l'appareil. Places, valeur, stock par matière et
  alertes suivent ce choix. Ce qui attend une réponse (impressions à valider) et les commandes en cours restent toujours visibles.
- « Mettre une bobine » ne propose que le site de la place, avec un bouton pour montrer les autres. « Où ranger » : les emplacements du site.
- Listes d'emplacements groupées par site.
- Alerte « À racheter » : tout le stock ensemble (comme avant), ou les sites cochés, comptés chacun de leur côté avec le même seuil.
- Buse montée par imprimante, facultative ; sans choix, celle de la page Buses. Utile aussi sans sites, dès deux imprimantes.
- Supprimer un site ne supprime rien d'autre : imprimantes et emplacements reviennent au premier site. Le premier ne se supprime pas ; il
  disparaît quand il reste seul.

## Hors sujet

Comptabilité par site, devises différentes avec conversion, fuseau horaire par site, accès limité à un site.

## Données (version 20)

Tables à part, pour que le module normal ouvre encore une sauvegarde de la bêta : `sites`, `printer_sites`, `storage_sites`,
`alert_sites`, `left_sites`, `printer_nozzles`. Le premier site n'a pas d'emplacement propre (`storage_id` vide) : c'est « Stock » ; ce
qui n'est rattaché à rien lui appartient.
