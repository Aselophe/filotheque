# Timelapse : une photo par couche

**Demande :** un timelapse par couche ; choisir dans les Paramètres si on en veut, et combien on en garde (nombre d'impressions ou place prise).
Imprimante de la personne : X2D. À essayer dans la bêta.

## Approches

- **Photos prises par Filothèque, vidéo faite dans le module (retenue).** Marche avec toute Bambu Lab dont la caméra est dans Home Assistant, sans
  rien demander à l'imprimante. La tête n'est pas au même endroit d'une photo à l'autre.
- Reprendre la vidéo faite par l'imprimante : plus fluide, mais il faut une clé USB, un réglage dans Bambu Studio, et un accès aux fichiers
  que Home Assistant ne donne pas.
- Assembler les photos dans le navigateur : pas de vidéo si la page n'est pas ouverte, et pas de MP4 sur tous les téléphones.

Vidéo : MP4 H.264, lu partout. Outil : PyAV (`av`), la bibliothèque dont se sert Home Assistant : 28 Mo à télécharger, contre 61 à 68 Mo
pour imageio-ffmpeg et bien plus pour le paquet ffmpeg de Debian. Lancé dans un programme à part, en priorité basse.

## Règles

- Éteint au départ. Allumé pendant une impression, il commence à la couche en cours.
- La couche est lue toutes les trois secondes pendant une impression suivie, par une petite demande à Home Assistant. Couche 0, inconnue ou
  déjà prise : rien. Un recul de la couche vu deux fois de suite (chiffre resté de l'impression d'avant) efface les photos au-dessus, s'il
  y en a trois au plus ; ensuite c'est le chiffre qui est faux.
- Photo trop sombre : pas gardée. Caméra muette ou lumière éteinte : nouvel essai après trente secondes. Moins de 500 Mo libres : plus de photo.
- Au-delà de 1 500 couches, une photo toutes les deux couches, puis trois…
- Pas d'image après la dernière couche : la pièce a pu être retirée.
- Chaque impression suivie a sa marque : ses photos ne vont jamais à une autre. Rien d'imprimé : photos effacées.
- Moins de cinq photos : pas de vidéo. Dix secondes environ, 30 images par seconde au plus ; la dernière image reste deux secondes.
- Un redémarrage ne perd rien : les photos sont sur le disque, la vidéo se fait au retour. Trois échecs : photos effacées.
- Garder : nombre (5, 10, 20, 50, toutes) **et** place (200 Mo, 500 Mo, 1 Go, 2 Go, 5 Go). Au départ 10 vidéos et 500 Mo. Le premier atteint
  efface les plus anciennes. Un choix qui efface tout de suite le dit d'abord.
- Une impression effacée de l'historique emporte sa vidéo. « Vider les images » n'y touche pas.
- Après une copie du module normal, les vidéos sont rendues à leur impression, comme les images ; les trois réglages restent ceux de la bêta.
- Ni dans les sauvegardes de l'application, ni dans celles de Home Assistant : trop lourd. Le mode d'emploi le dit.

## Écran

- Paramètres > **Timelapse** : interrupteur, vidéos gardées, place maximale, ce qui est pris, photos de l'impression en cours et ce qui
  empêche d'en prendre, « Effacer les vidéos ».
- Historique, impression dépliée : la vidéo avec les commandes du navigateur, et **Télécharger**. Pendant la fabrication : « Timelapse en préparation ».
