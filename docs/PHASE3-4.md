# Phases 3 et 4 : bilan

Retouche portrait (Phase 3), puis corps, fond, cadrage et tri (Phase 4). Tout est réglable au curseur, se
synchronise sur un lot et ne modifie jamais les originaux. Les modèles tournent en local, sans coût cloud.

## Ce qui marche

**Visages.** La détection trouve tous les visages des 5 photos, y compris les petits visages en pied et les deux
personnes de IMG_0960. L'analyse prend environ 0,1 s par photo (1 s au premier appel) et elle est gardée en cache.
Les zones (peau, yeux, lèvres, paupières, cernes, rides, sillons…) sont tirées des 478 points.

**Peau.** Les réglages disponibles :
- imperfections (avec « garder les grains de beauté ») ;
- lissage par séparation de fréquences ;
- texture, brillance, cernes, rides, sillons, cou ;
- teint uniforme, éclat.

Le grain et les pores ne sont jamais lissés : seules les marbrures plus larges le sont, donc pas d'effet
plastique (vérifié par un test). Une peau qu'on éclaircit garde sa couleur (elle ne grisaille pas, vérifié par un
test). Le maquillage marqué (fard blanc), les narines et les reflets sont épargnés.

**Cou et corps.** La même retouche (imperfections, lissage, brillance, éclat, teint) s'applique au cou, au
décolleté, aux bras et aux mains, dosée par le curseur « Cou et corps » (100 % par défaut).

**Yeux, dents, maquillage.** Blanc des yeux, éclat de l'iris, dents. Maquillage : lèvres, fard, eyeliner, blush
(avec couleurs), contouring, hautes lumières.

**Réglages par visage.** Par défaut, tous les visages ont les mêmes réglages, jamais selon un genre deviné. Les
réglages « par personne » ne s'activent que si on coche l'option.

**Cheveux.** « Foncer les reflets gris » fonctionne bien sur la perruque noire (IMG_0831). Il y a aussi le retrait
des mèches rebelles fines (le reste de la chevelure est intact), un lissage directionnel et la brillance.

**Effacement au pinceau (LaMa, local).** On peint dans la visionneuse, le remplissage se fait au relâcher (environ
2 s), puis il est gardé en cache. Le bandeau noir visible sur IMG_0886 et IMG_5649 est effacé proprement.

**Visage et corps.** Yeux, nez, mâchoire, menton, largeur du visage. Pour le corps : épaules, taille, hanches,
bras, longueur des jambes, guidés par les 33 points du corps.

**Fond par masque.** Nettoyage des plis et taches, luminosité, saturation, et remplacement de couleur avec les
ombres gardées. Il n'y a pas de liseré autour des cheveux.

**Cadrage qui suit le visage.** Les yeux sont placés à la même hauteur et à la même taille sur chaque photo, ce
qui est synchronisable sur un lot. Avec plusieurs visages, tous restent dans le cadre.

**Tri automatique (bibliothèque › Trier…).** Il signale les photos floues, les yeux fermés et les doublons, et
désigne la meilleure de chaque rafale. Il propose seulement : rien n'est rejeté sans clic.
- 52 photos du studio : 6 floues, 6 yeux fermés, 0 doublon (c'est exact : aucune n'est une rafale).
- 80 photos du grand dossier : 12 groupes de rafales trouvés, vérifiés à l'œil.

**Temps de rendu.** 0,6 à 2,3 s par photo en 2048 px, tout activé. L'aperçu pendant un glissement est 2 à 4 fois
plus léger.

**Tests.** 94 tests Python (18 nouveaux), 23 tests d'interface (dont l'aller-retour des coordonnées du pinceau,
identique au moteur) et le parcours complet Playwright, étendu au pinceau et au tri : tout passe.

## Ce qui reste imparfait

- **Segmentation en 256 px.** Les bords de vêtements clairs proches du fond peuvent garder une légère teinte quand
  on remplace le fond (bas du pantalon de IMG_5649). Les mèches très fines ne sont pas toutes vues.
- **Reflets gris.** Ils restent sur les mèches basses de IMG_0831, là où le segmenteur ne voit plus de cheveux.
- **Fard blanc de IMG_0886.** Un petit liseré subsiste au coin intérieur de l'œil, du côté du nez.
- **Peau très ridée et ombrée** (sous l'œil de IMG_0831). Le relief est gardé : c'est voulu, mais le curseur
  « Rides » a peu d'effet dans les ombres profondes.
- **Bord cheveux/cou de IMG_0831.** Un petit cran sombre reste là où les mèches floues touchent le cou (réglage
  des reflets gris).
- **Look « saturation −12 » de IMG_0831 et IMG_5649.** Enregistré pendant les essais de la Phase 2, il grisait la
  peau : la démo de retouche s'en passe, mais il est toujours enregistré sur ces deux photos dans la bibliothèque.
- **Silhouettes en trop.** Le détecteur de corps trouve parfois une 2e « personne » inexistante (IMG_0831). C'est
  sans effet visible tant qu'on ne touche pas aux curseurs du corps.
- **Réglages par personne.** Ils sont numérotés de gauche à droite. Synchronisés sur une autre photo où les gens
  ont changé de place, ils suivent la position, pas la personne.
- **Seuil de flou relatif au lot.** Sur un lot entièrement flou, rien n'est signalé.
- **Effacement.** Il est fait pour de petites zones (bretelle, pince, tache). Un grand objet donne un remplissage
  flou.
- **Pas de calque de zones dans la visionneuse.** Le choix des personnes se fait par numéro (gauche → droite).

## 3 avant-après

Les planches sont dans `demo/phase3-4/`, avec les mêmes réglages de visage pour toutes les photos :

1. `IMG_0886.jpg` : peau, mèches rebelles et bandeau effacé. Zoom peau dans `IMG_0886-peau.jpg`.
2. `IMG_0831.jpg` : reflets gris de la perruque foncés, brillance et cernes. Zoom dans `IMG_0831-peau.jpg`.
3. `IMG_5649.jpg` : fond remplacé (beige, ombres gardées) et bandeau effacé.

En plus : `IMG_0960.jpg` (cadrage 4:5 qui suit les deux visages) et `IMG_0164.jpg`. Pour régénérer les planches :
`PHOTOAKAD_HOME=../demo/bibliotheque uv run python scripts/demo_phase34.py`.

## Modèles (téléchargés une fois, hors dépôt)

Ils sont dans `~/Library/Application Support/PhotoAKAD/modeles` :
- MediaPipe Face Landmarker, segmenteur multiclasse et Pose Landmarker (Apache 2.0) ;
- LaMa en ONNX (Apache 2.0).

Les quatre licences permettent la vente.
