# Phase 3 — Retouche portrait : plan court

Principe : tout est local, réglable au curseur, synchronisable sur le lot, et identique dans l'aperçu et à l'export.
Peau : on ne lisse que les basses fréquences, la texture (pores, grain) est toujours gardée.

## Lots

1. **Visages et zones**
   - Détection et 478 points par visage avec MediaPipe Face Landmarker. Calcul fait une fois par photo, puis mis en cache.
   - Zones tracées depuis les points : peau du visage, front, cernes, yeux (blanc, iris), sourcils, lèvres, intérieur de la bouche (dents), zones de rides, zones de contouring.
   - Masques adoucis à l'échelle du visage.
   - Cheveux et peau du cou ou du corps : segmenteur multiclasse MediaPipe, affiné sur les contours (filtre guidé).
2. **Peau**
   - Imperfections : détection automatique des petits défauts sur la peau, puis réparation qui garde la texture. Option « garder les grains de beauté ».
   - Lissage par séparation de fréquences, avec un curseur « texture ».
   - Brillance, cernes, rides (front, lion, yeux, sillons, cou), éclat et uniformité du teint.
3. **Yeux et dents** : blanc des yeux (moins rouge, plus clair), éclat de l'iris, dents moins jaunes et plus claires.
4. **Maquillage**
   - Yeux (fard, eyeliner), lèvres (couleur, intensité, brillance), blush, contouring, hautes lumières.
   - Fusion lumière douce, couleur et intensité réglables.
5. **Cheveux**
   - Mèches rebelles hors de la silhouette : remplies avec le fond.
   - Lissage directionnel, brillance.
   - **Foncer les reflets gris d'une perruque** : les reflets clairs et gris sont ramenés vers la couleur des cheveux.
6. **Effacement au pinceau (LaMa)**
   - Pinceau dans le visualiseur pour effacer un sous-vêtement visible, des pinces ou des taches.
   - Les traits sont enregistrés dans les réglages : c'est non destructif et rejouable.
   - LaMa travaille sur la zone autour du trait, puis le grain d'origine est remis par-dessus.
7. **Personnes**
   - Par défaut, les **mêmes réglages pour tous les visages**, sans aucune déduction de genre.
   - Option « Réglages par personne », à activer vous-même : chaque visage de la photo a alors ses propres curseurs.
8. **Interface**
   - Panneaux Peau, Yeux et dents, Maquillage, Cheveux et Effacer.
   - Affichage des visages et des zones détectés, pour contrôle.
   - Réglages v3, avec migration automatique depuis v2.

## Fin de phase
- Suite de tests complète, lancée une seule fois.
- Démo sur IMG_0164, IMG_0960, IMG_0886, IMG_0831 et IMG_5649.
- Bilan court : ce qui marche, ce qui reste, 3 avant/après.

## Téléchargements à autoriser
Paquets Python :
- `mediapipe` (Apache 2.0) ;
- `onnxruntime` (MIT).

Fichiers de modèles :

| Fichier | Taille | Source | Licence |
| --- | --- | --- | --- |
| `face_landmarker.task` | env. 4 Mo | Google, stockage MediaPipe | Apache 2.0 |
| `selfie_multiclass_256x256.tflite` | env. 16 Mo | Google, stockage MediaPipe | Apache 2.0 ; je lis la fiche du modèle au téléchargement |
| LaMa au format ONNX (`lama_fp32.onnx`) | env. 200 Mo | Hugging Face | Apache 2.0 |

Les modèles sont rangés dans la bibliothèque (`modeles/`), hors git.

## Hors périmètre
- Remodelage du visage et du corps, fond par masque, recadrage qui suit le visage, tri : Phase 4.
- Raie des cheveux, défroissage, vernis : génératif, Phase 5.
