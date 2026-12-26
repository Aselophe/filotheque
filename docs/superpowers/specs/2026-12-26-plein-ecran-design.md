# Plein écran pour les images et la caméra

**Pourquoi.** L'image du modèle fait 56 px, la photo de fin et la caméra s'arrêtent à la largeur d'une carte : on ne voit pas les détails
d'une pièce ni d'une impression en cours.

**Ce qu'on voit.** Une icône « plein écran » dans un coin de l'image du modèle, de la photo de fin, de la caméra et des photos d'une bobine.
L'image prend tout l'écran ; la croix, Échap ou « retour » referme. Sur un téléphone tenu droit, une image en largeur est tournée d'un quart
de tour pour remplir l'écran, et se remet droite si l'écran tourne. La caméra continue sans se reconnecter, avec son badge et son compteur ;
la toucher lance ou arrête le direct, comme dans la page. Dans l'historique, la petite image déplie toujours la ligne : l'image à agrandir
est dans la ligne dépliée.

**Limites.** Là où le navigateur refuse le vrai plein écran (iPhone), l'image remplit la fenêtre de l'application. Pas de zoom. Ni la base ni
l'API ne changent.

**Approches.** Retenue : une seule fenêtre pour tout, où la caméra est déplacée le temps du plein écran. Écartées : le plein écran du
lecteur vidéo (pas pour les images, ni le badge « En direct ») ; une deuxième caméra dans la fenêtre (une connexion de plus à l'imprimante).
Pendant que la caméra est en plein écran, la page derrière n'est pas redessinée : elle la reprendrait.

## Suite (0.8.6) : passer d'une vue à l'autre

**Pourquoi.** Glisser le doigt en plein écran faisait quitter la page. La personne veut défiler entre le dessin, l'image instantanée et le
direct, avec les gestes « standard ».

**Ce qu'on voit.** Comme dans une galerie de photos : gauche et droite changent de vue, vers le bas referme. La croix et « retour » referment
aussi, sans quitter la page. En bas, le nom de chaque vue, à toucher ; sur PC, les flèches. Impression en cours : Dessin, Image instantanée,
En direct. Impression finie : Dessin, Photo de fin. Une seule vue : pas de boutons. Les gestes suivent l'écran, même si l'image est tournée.

**Comment.** Une étape est ajoutée à l'historique du navigateur à l'ouverture, retirée à la fermeture. Les deux vues de la caméra partagent la
même caméra : « En direct » la lance, « Image instantanée » l'arrête. Depuis l'accueil, elle est créée en y arrivant et s'arrête à la fermeture.
